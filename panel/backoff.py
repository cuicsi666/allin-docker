#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""采集自适应退避（Adaptive Backoff）

目的：某个上游接口返回 403/429 时，不再按固定间隔硬撞，
而是指数退避 + 抖动，并持久化状态跨重启保留；到期后自动小流量探活恢复。

设计要点：
- 按「接口键」独立退避（bills 被限不影响 balance）
- 按「账号」再细分（某号被限不拖累其他号）
- 指数增长：base → base*2 → base*4 …… 上限 cap
- 加 ±20% 抖动，避免多账号同时到点齐撞
- 状态落盘 backoff.json，容器重启不丢
- 成功后立即清零，恢复正常频率
"""
import json, os, random, threading, time

DATA_DIR = os.environ.get('RCP_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data'))
FILE = os.path.join(DATA_DIR, 'backoff.json')

# 各接口的退避参数（秒）：base 首次退避，cap 最长退避
POLICY = {
    'bills':   {'base': 300,  'cap': 3600, 'label': '积分账单'},
    'balance': {'base': 120,  'cap': 1800, 'label': '积分余额'},
    'user':    {'base': 300,  'cap': 3600, 'label': '用户信息'},
    'quota':   {'base': 300,  'cap': 3600, 'label': '配额信息'},
    'models':  {'base': 600,  'cap': 7200, 'label': '模型目录'},
    'checkin': {'base': 600,  'cap': 7200, 'label': '签到领取'},
    'usage':   {'base': 60,   'cap': 600,  'label': '网关用量'},
}
DEFAULT = {'base': 300, 'cap': 3600, 'label': '接口'}

_lock = threading.Lock()
_state = None


def _load():
    global _state
    if _state is None:
        try:
            with open(FILE, encoding='utf-8') as f:
                _state = json.load(f)
        except Exception:
            _state = {}
    return _state


def _save():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(_state, f, ensure_ascii=False, separators=(',', ':'))
        os.replace(tmp, FILE)
    except Exception:
        pass


def key(endpoint, acct=None):
    return f'{endpoint}:{acct}' if acct else endpoint


def should_skip(endpoint, acct=None):
    """返回 (是否跳过, 还需等待秒数)。跳过期间不发请求。"""
    with _lock:
        st = _load()
        e = st.get(key(endpoint, acct))
        if not e:
            return False, 0
        until = e.get('until') or 0
        left = until - time.time()
        if left > 0:
            return True, int(left)
        return False, 0


def on_success(endpoint, acct=None):
    """成功 → 清零退避，恢复正常频率。"""
    with _lock:
        st = _load()
        k = key(endpoint, acct)
        if k in st:
            st.pop(k, None)
            _save()


def on_failure(endpoint, acct=None, err=''):
    """失败 → 判断是否值得退避，是则指数增长。

    只对「限流类」错误退避（403/429/503），
    普通网络抖动/超时不退避（下一轮正常重试即可）。
    """
    s = str(err or '')
    rate_limited = ('403' in s) or ('429' in s) or ('503' in s) or ('Too Many' in s)
    if not rate_limited:
        return None
    pol = POLICY.get(endpoint, DEFAULT)
    with _lock:
        st = _load()
        k = key(endpoint, acct)
        e = st.get(k) or {'fails': 0}
        n = int(e.get('fails') or 0) + 1
        wait = min(pol['cap'], pol['base'] * (2 ** (n - 1)))
        wait = int(wait * random.uniform(0.8, 1.2))     # ±20% 抖动
        st[k] = {
            'fails': n,
            'wait': wait,
            'until': time.time() + wait,
            'since': e.get('since') or time.time(),
            'err': s[:120],
            'endpoint': endpoint,
            'acct': acct,
            'label': pol['label'],
        }
        _save()
        return st[k]


def snapshot():
    """给面板展示：当前处于退避中的接口列表。"""
    with _lock:
        st = _load()
        now = time.time()
        out = []
        for k, e in st.items():
            left = (e.get('until') or 0) - now
            if left <= 0:
                continue
            out.append({
                'key': k,
                'endpoint': e.get('endpoint'),
                'label': e.get('label') or e.get('endpoint'),
                'acct': e.get('acct'),
                'fails': e.get('fails'),
                'left_s': int(left),
                'wait_s': e.get('wait'),
                'err': e.get('err'),
            })
        out.sort(key=lambda x: -x['left_s'])
        return out


def clear_all():
    """手动重置（面板按钮用）。"""
    global _state
    with _lock:
        _state = {}
        _save()