#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""小浣熊账号推送通知（Bark）

两个独立触发点：
1. 【预警】某账号「上次封禁后累计成功调用」达到阈值（默认 45 次）→ 提示换号
2. 【恢复】某账号从「不可用」变为「可用」→ 推送「恢复 + 卡名称」

关键修复（2026-11-29）：恢复推送原先依赖「必须先预警过」，
但账号往往在没到 45 次时就被上游封了，导致预警从未触发 → 恢复永远不推。
现在改为独立状态机，用 usable 字段记录上一轮可用性，状态翻转即推送。
"""
import json, os, time, urllib.parse, urllib.request

DATA_DIR = os.environ.get('RCP_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data'))
FILE = os.path.join(DATA_DIR, 'push_state.json')

BARK_KEY = os.environ.get('RCP_BARK_KEY', '')
BARK_BASE = os.environ.get('RCP_BARK_BASE', 'https://api.day.app')
GROUP = os.environ.get('RCP_BARK_GROUP', 'raccoon')

WARN_CALLS = int(os.environ.get('RCP_WARN_CALLS', '45'))
REST_SECONDS = int(os.environ.get('RCP_REST_SECONDS', '10800'))


def _load():
    try:
        with open(FILE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def _save(st):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(st, f, ensure_ascii=False, separators=(',', ':'))
        os.replace(tmp, FILE)
    except Exception:
        pass


def send(title, body, sound='paymentsuccess', level='timeSensitive'):
    """发 Bark 推送。返回 True/False，绝不抛异常。"""
    if not BARK_KEY:
        return False
    try:
        t = urllib.parse.quote(title, safe='')
        b = urllib.parse.quote(body, safe='')
        u = f'{BARK_BASE}/{BARK_KEY}/{t}/{b}?group={urllib.parse.quote(GROUP)}&sound={sound}&level={level}'
        req = urllib.request.Request(u, headers={'User-Agent': 'raccoon-panel/1.0'})
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read().decode('utf-8', 'replace')
        try:
            return json.loads(raw).get('code') == 200
        except Exception:
            return False
    except Exception:
        return False


def fmt_dur(sec):
    sec = int(sec or 0)
    if sec < 60:
        return f'{sec}秒'
    if sec < 3600:
        return f'{sec // 60}分'
    h, rem = divmod(sec, 3600)
    m = rem // 60
    return f'{h}小时{m}分' if m else f'{h}小时'


def _hm(ms):
    try:
        return time.strftime('%H:%M', time.localtime(ms / 1000))
    except Exception:
        return '--:--'


def check_and_notify(accts_out, now_ms=None, force_recover=None):
    """检查各账号，按需推送。

    force_recover: 传入账号 id 时强制为它推一条恢复通知（用于手动触发/测试）。
    """
    now_ms = now_ms or int(time.time() * 1000)
    st = _load()
    accts = st.setdefault('accts', {})
    log = []
    changed = False

    for a in accts_out:
        aid = a.get('id')
        name = a.get('name') or aid
        if not aid:
            continue
        g = a.get('gw') or {}
        bal = (a.get('balance') or {}).get('total')
        n_ok = a.get('calls_since_ban') or 0
        cooling = bool(g.get('cooling'))
        usable = not cooling
        rec = accts.setdefault(aid, {})

        # ── 首次见到该账号：只记录状态，不推送（避免误报）──
        if 'usable' not in rec:
            rec['usable'] = usable
            rec['seen_at'] = now_ms
            rec['name'] = name
            changed = True
            continue

        prev_usable = rec.get('usable')
        rec['name'] = name

        # ── 1. 达到阈值 → 预警（每周期只推一次）──
        if n_ok >= WARN_CALLS and not rec.get('warned'):
            ok = send(
                f'🦝 {name} 已达 {n_ok} 次调用',
                f'实测约 48~50 次会被上游风控封禁，建议立即换号。\n'
                f'建议冷静 {fmt_dur(REST_SECONDS)}（预计 {_hm(now_ms + REST_SECONDS * 1000)} 恢复）',
                sound='alarm', level='timeSensitive')
            rec['warned'] = True
            rec['warn_at'] = now_ms
            rec['warn_calls'] = n_ok
            changed = True
            log.append({'type': 'warn', 'acct': name, 'calls': n_ok, 'sent': ok})

        # ── 2. 不可用 → 可用：推送恢复（不依赖预警）──
        trigger = (prev_usable is False and usable) or (force_recover == aid)
        if trigger:
            # 算一下停了多久
            down_at = rec.get('down_at') or rec.get('blocked_at')
            stopped = fmt_dur((now_ms - down_at) / 1000) if down_at else '一段时间'
            ok = send(
                f'✅ {name} 已恢复',
                f'停止调用 {stopped} 后重新可用，可以继续使用了。\n'
                + (f'当前余额 {bal} 分' if bal is not None else ''),
                sound='minuet', level='active')
            rec['recovered_at'] = now_ms
            rec['recover_sent'] = bool(ok)
            rec['warned'] = False          # 新周期，重置预警标记
            changed = True
            log.append({'type': 'recover', 'acct': name, 'sent': ok})

        # ── 3. 可用 → 不可用：记录停用起点，为恢复通知做准备 ──
        if prev_usable is True and not usable and not rec.get('down_at'):
            rec['down_at'] = now_ms
            rec['warned'] = False          # 新周期
            changed = True

        # 真正恢复可用后清掉 down_at，避免下次误算
        if usable and rec.get('down_at') and prev_usable is False:
            rec.pop('down_at', None)

        rec['usable'] = usable
        rec['state_at'] = now_ms

    if changed:
        _save(st)
    return log


def force_push_recover(aid, name, balance=None):
    """手动触发一条恢复推送（老板要求可直接触发）。同时写入状态，便于面板留痕。"""
    ok = send(
        f'✅ {name} 已恢复',
        '账号已恢复正常可用，可以继续使用了。'
        + (f'\n当前余额 {balance} 分' if balance is not None else ''),
        sound='minuet', level='active')
    try:
        st = _load()
        rec = st.setdefault('accts', {}).setdefault(aid, {})
        rec['name'] = name
        rec['recovered_at'] = int(time.time() * 1000)
        rec['recover_sent'] = bool(ok)
        rec['manual'] = True
        rec['warned'] = False
        rec.setdefault('usable', True)
        _save(st)
    except Exception:
        pass
    return ok


def history(limit=20):
    """最近推送记录，供面板展示。"""
    st = _load()
    out = []
    for aid, rec in (st.get('accts') or {}).items():
        nm = rec.get('name') or aid
        if rec.get('warn_at'):
            out.append({'acct': nm, 'type': 'warn', 'at': rec['warn_at'],
                        'calls': rec.get('warn_calls'), 'sent': True})
        if rec.get('recovered_at'):
            out.append({'acct': nm, 'type': 'recover', 'at': rec['recovered_at'],
                        'sent': rec.get('recover_sent')})
    out.sort(key=lambda x: -(x.get('at') or 0))
    return out[:limit]