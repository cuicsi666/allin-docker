#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小浣熊(Raccoon)积分面板 · 数据采集器
数据源：
  1. 小浣熊官方 API  → 积分余额、签到状态、模型目录、配额
  2. All In 网关 API → 调用次数、模型分组、7天趋势、24h分布、最近调用、错误
输出：state.json（供面板 HTTP 服务读取）
用法：python3 collect.py [--once]
"""
import json, os, sys, time, datetime, urllib.request, urllib.error, traceback, threading
import accounts as A
import backoff as BO
import notify as NT

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get('RCP_DATA', os.path.join(BASE_DIR, 'data'))
STATE = os.path.join(DATA_DIR, 'state.json')
HIST = os.path.join(DATA_DIR, 'history.json')

RC_BASE = os.environ.get('RCP_RC_BASE', 'https://www.xiaohuanxiong.com')
RC_TOKEN = os.environ.get('RCP_TOKEN', '')
GW_BASE = os.environ.get('RCP_GW_BASE', 'http://127.0.0.1:3425')


def _load_gw_mgmt():
    """管理凭据：优先环境变量，否则从网关数据目录的凭据文件读取（避免硬编码）。"""
    m = os.environ.get('RCP_MGMT', '').strip()
    if m:
        return m
    f = os.environ.get('RCP_GW_MGMT_FILE', '')
    if f and os.path.isfile(f):
        try:
            with open(f, encoding='utf-8') as fh:
                v = fh.read().strip()
            if v:
                return v
        except Exception:
            pass
    return ''


GW_MGMT = _load_gw_mgmt()

TZ = datetime.timezone(datetime.timedelta(hours=8))


def now():
    return datetime.datetime.now(TZ)


def today():
    return now().strftime('%Y-%m-%d')


def http(url, headers=None, method='GET', body=None, timeout=25):
    """返回 (ok, data_or_err)。绝不抛异常。"""
    try:
        req = urllib.request.Request(url, method=method)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            req.add_header('Content-Type', 'application/json')
        with urllib.request.urlopen(req, data, timeout=timeout) as r:
            raw = r.read().decode('utf-8', 'replace')
        try:
            return True, json.loads(raw)
        except Exception:
            return False, raw[:300]
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode('utf-8', 'replace')[:300]
        except Exception:
            detail = ''
        return False, f'HTTP {e.code} {detail}'
    except Exception as e:
        return False, f'{type(e).__name__}: {e}'


def rc(path, method='GET', body=None, token=None):
    return http(RC_BASE + path, {'Authorization': 'Bearer ' + (token or RC_TOKEN)}, method, body)


def gw(path):
    return http(GW_BASE + path, {'X-All-In-Management': GW_MGMT})


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, path)


# ---------- 采集各块 ----------

def _guarded(endpoint, acct_id, path, token=None, method='GET', body=None):
    """带自适应退避的请求包装。返回 (skip_info, ok, data)。
    skip_info 非 None 表示本轮跳过，调用方直接返回它。"""
    skip, left = BO.should_skip(endpoint, acct_id)
    if skip:
        return {'ok': False, 'err': f'退避中（还需 {left} 秒）',
                'backoff': True, 'backoff_left_s': left}, False, None
    ok, d = rc(path, method, body, token=token)
    if not ok or not isinstance(d, dict) or d.get('code') != 0:
        BO.on_failure(endpoint, acct_id, str(d)[:200])
        return None, False, d
    BO.on_success(endpoint, acct_id)
    return None, True, d


def fetch_balance(token=None, acct_id=None):
    sk, ok, d = _guarded('balance', acct_id, '/api/web/points/v1/balance', token)
    if sk:
        return sk
    if not ok:
        return {'ok': False, 'err': str(d)[:200]}
    b = d.get('data', {})
    return {
        'ok': True,
        'total': b.get('available_points', 0),
        'daily': b.get('daily_points', 0),
        'monthly': b.get('monthly_points', 0),
        'reward': b.get('reward_points', 0),
        'topup': b.get('topup_points', 0),
        'ent_topup': b.get('enterprise_topup_points', 0),
        'chargeable': b.get('total_chargeable_points', 0),
        'uid': b.get('owner_id'),
    }


def fetch_checkin(do_grant=False, token=None, acct_id=None):
    """桌面端每日登录送分 = 小浣熊的『签到』。
    do_grant=False 时只读探测（granted=false 表示今日已领）。"""
    sk, ok, d = _guarded('checkin', acct_id, '/api/web/desktop/v1/login/points/grant',
                         token, 'POST', {})
    if sk:
        return sk
    if not ok:
        return {'ok': False, 'err': str(d)[:200]}
    g = d.get('data', {})
    return {'ok': True, 'granted': bool(g.get('granted')), 'popup': g.get('popup')}


def fetch_user(token=None, acct_id=None):
    sk, ok, d = _guarded('user', acct_id, '/api/web/auth/v1/user_info', token)
    if sk:
        return sk
    if not ok:
        return {'ok': False, 'err': str(d)[:200]}
    u = d.get('data', {})
    ph = u.get('phone', '')
    return {
        'ok': True,
        'name': u.get('name'),
        'uid': u.get('id'),
        'phone': (ph[:3] + '****' + ph[-4:]) if len(ph) >= 7 else ph,
        'created_at': u.get('created_at'),
        'pro_code': u.get('pro_code_enabled'),
        'pro_office': u.get('pro_office_enabled'),
        'trusted': (u.get('trusted_device') or {}).get('trusted'),
    }


def fetch_quota(token=None, acct_id=None):
    sk, ok, d = _guarded('quota', acct_id, '/api/web/office/v3/setting_info', token)
    if sk:
        return sk
    if not ok:
        return {'ok': False, 'err': str(d)[:200]}
    q = d.get('data', {})
    return {
        'ok': True,
        'q_used': q.get('daily_question_count', 0),
        'q_limit': q.get('daily_question_limit', 0),
        'ws_used': q.get('daily_web_search_count', 0),
        'ws_limit': q.get('daily_web_search_limit', 0),
        'space_used': q.get('used_space_mb', 0),
        'space_total': q.get('total_space_mb', 0),
        'user_type': q.get('office_user_type'),
        'daily_claim': q.get('daily_point_claim') or {},
    }


def fetch_models(token=None, acct_id=None):
    sk, ok, d = _guarded('models', acct_id, '/api/web/llm/v2/model_catalog', token)
    if sk:
        return {**sk, 'list': []}
    if not ok:
        return {'ok': False, 'err': str(d)[:200], 'list': []}
    out = []
    for c in (d.get('data', {}).get('categories') or []):
        for m in (c.get('models') or []):
            p = m.get('params') or {}
            out.append({
                'name': m.get('name'),
                'cat': c.get('type'),
                'desc': m.get('display_description', ''),
                'mul': m.get('billing_effective_multiplier'),
                'orig': m.get('billing_multiplier'),
                'level': m.get('ability_level'),
                'ctx': p.get('context_window'),
                'max_out': p.get('max_tokens'),
                'visible': m.get('visible'),
                'tags': (m.get('tags') or [])[:8],
                'think': bool((p.get('raccoon_thinking') or {}).get('supported')),
                'default': m.get('name') == c.get('default_model'),
            })
    return {'ok': True, 'list': out}


def fetch_bills(pages=6, token=None, acct_id=None):
    # 自适应退避：上次被 403/429 就跳过本轮，避免继续撞墙加重风控
    skip, left = BO.should_skip('bills', acct_id)
    if skip:
        return {'ok': False, 'err': f'退避中（还需 {left} 秒）', 'backoff': True,
                'backoff_left_s': left, 'today_spend': None, 'today_gain': None,
                'today_bills': None, 'events': [], 'recent': [], 'fetched': 0}
    items = []
    err = None
    for pg in range(1, pages + 1):
        ok, d = rc(f'/api/web/points/v1/bills?page={pg}&page_size=100', token=token)
        if not ok or not isinstance(d, dict) or d.get('code') != 0:
            # 首页就失败 → 整个账单不可用，必须标 ok=False，
            # 否则前端会把「读不到」显示成「今日消耗 0」，严重误导。
            if pg == 1:
                err = str(d)[:200]
                BO.on_failure('bills', acct_id, err)
            break
        it = (d.get('data') or {}).get('items') or []
        if not it:
            break
        items += it
        if len(it) < 20:
            break
    if err is not None and not items:
        return {'ok': False, 'err': err, 'today_spend': None, 'today_gain': None,
                'today_bills': None, 'events': [], 'recent': [], 'fetched': 0}
    BO.on_success('bills', acct_id)
    td = today()
    tdy = [x for x in items if str(x.get('created_at', '')).startswith(td)]
    spend = sum(-x.get('points', 0) for x in tdy if x.get('points', 0) < 0)
    gain = sum(x.get('points', 0) for x in tdy if x.get('points', 0) > 0)
    byevent = {}
    for x in tdy:
        e = x.get('event_name', '?')
        s = byevent.setdefault(e, {'points': 0, 'count': 0})
        s['points'] += x.get('points', 0)
        s['count'] += 1
    return {
        'ok': True,
        'today_spend': spend,
        'today_gain': gain,
        'today_bills': len(tdy),
        'events': [{'name': k, **v} for k, v in sorted(byevent.items(), key=lambda kv: kv[1]['points'])],
        'recent': [{
            't': x.get('created_at'),
            'p': x.get('points'),
            'e': x.get('event_name'),
            'client': x.get('client_type'),
        } for x in items[:40]],
        'fetched': len(items),
    }


REASON_MAP = {
    'upstream_explicit_error': '上游拒绝',
    'downstream_cancelled': '客户端取消',
    'read_timeout': '读超时',
    'connect_timeout': '连接超时',
    'premature_eof': '连接中断',
    'tls_error': 'TLS 错误',
}


def short_reason(r):
    """把失败原因翻译成人话，429 单独标注限流。"""
    st = r.get('status')
    if st == 200:
        return ''
    raw = r.get('failureReason') or ''
    code = r.get('upstreamErrorCode') or ''
    if st == 429 or str(code) == '200108':
        return '⚠️ 账号限流'
    if st == 400 and 'unsupport' in str(r.get('diagnostics') or ''):
        return '模型不支持'
    zh = REASON_MAP.get(raw, raw)
    if st == 400:
        return '模型不支持' if not zh else zh
    return zh or (f'HTTP {st}' if st else '')


def fetch_usage():
    ok, d = gw('/api/usage')
    if not ok or not isinstance(d, dict) or not d.get('ok'):
        return {'ok': False, 'err': str(d)[:200]}
    t = d.get('totals') or {}

    def slim(g):
        # 网关对「未走到选模型/选账号就失败」的请求归到空名分组，
        # 典型是所有凭证冷却时的保护性拒绝，这里给它一个可读名字
        nm = g.get('name') or '(未分配·网关拒绝)'
        if nm in ('未知', '(未识别)', '?'):
            nm = '(未分配·网关拒绝)'
        return {
            'name': nm,
            'req': g.get('requests', 0),
            'fail': g.get('failed', 0),
            'in': g.get('input', 0),
            'out': g.get('output', 0),
            'tok': g.get('tokens', 0),
            'ms': g.get('avgMs', 0),
            'ttft': g.get('meanTtft', 0),
            'cache': g.get('cacheRead', 0),
            'hit': round(g.get('hitRateExact', 0) or 0, 1),
            'speed': g.get('speed', 0),
        }

    return {
        'ok': True,
        'totals': slim(t),
        'models': sorted([slim(g) for g in (d.get('groups') or [])], key=lambda x: -x['req']),
        'providers': [slim(p) for p in (d.get('providers') or [])],
        'daily': [{'day': x.get('day'), 'req': x.get('requests', 0), 'fail': x.get('failed', 0),
                   'in': x.get('input', 0), 'out': x.get('output', 0), 'tok': x.get('tokens', 0)}
                  for x in (d.get('daily') or [])],
        'hourly': [{'h': x.get('hour'), 'req': x.get('requests', 0), 'tok': x.get('tokens', 0)}
                   for x in (d.get('hourly') or [])],
        'errors': d.get('errors') or [],
        'recent': [{
            't': r.get('t'), 'model': r.get('model') or (r.get('requestedModel') or '').split('/')[-1],
            'req_model': r.get('requestedModel'),
            'acct_id': r.get('accountId') or '',
            'retry_after_ms': r.get('upstreamRetryAfter') or 0,
            'prov': r.get('prov') or (r.get('requestedModel') or '/').split('/')[0],
            'status': r.get('status'), 'ms': r.get('ms'),
            'in': r.get('in'), 'out': r.get('out'), 'ttft': r.get('ttft'),
            'reason': short_reason(r),
        } for r in (d.get('recent') or [])[:50]],
    }


def fetch_gw_providers():
    ok, d = gw('/api/providers')
    if not ok or not isinstance(d, dict):
        return {'ok': False, 'list': []}
    out = []
    for p in (d.get('providers') or []):
        if p.get('hasCredential') or p.get('accounts'):
            out.append({'id': p.get('id'), 'models': p.get('models'), 'accounts': p.get('accounts'),
                        'callable': p.get('callable'), 'status': p.get('status'), 'enabled': p.get('enabled')})
    return {'ok': True, 'list': out}


def fetch_account_guard():
    """网关侧的账号主动保护状态（V9 新增 /api/account-guard）"""
    ok, d = gw('/api/account-guard')
    if not ok or not isinstance(d, dict) or not d.get('ok'):
        return {'ok': False, 'err': str(d)[:150], 'accounts': {}}
    return {
        'ok': True,
        'limit': d.get('limit'),
        'rest_ms': d.get('restMs'),
        'window_ms': d.get('windowMs'),
        'anchor_hour': d.get('anchorHour'),
        'providers': d.get('providers') or [],
        'accounts': d.get('accounts') or {},
    }


# ---------- 历史留痕（每日快照，用于画趋势 & 记签到） ----------

def update_history(hist, accts_out, usage):
    """按账号分别留痕 + 全局汇总"""
    td = today()
    days = hist.setdefault('days', {})
    rec = days.setdefault(td, {})
    per = rec.setdefault('accounts', {})

    tot_bal = tot_spend = tot_gain = 0
    for a in accts_out:
        aid = a['id']
        b, bi, ck = a.get('balance', {}), a.get('bills', {}), a.get('checkin', {})
        r = per.setdefault(aid, {'name': a['name']})
        r['name'] = a['name']
        r['enabled'] = a['enabled']
        if b.get('ok'):
            r['balance'] = b['total']
            r['daily_pts'] = b['daily']
            r['reward_pts'] = b['reward']
            tot_bal += b['total']
        if bi.get('ok'):
            r['spend'] = bi['today_spend']
            r['gain'] = bi['today_gain']
            r['bills'] = bi['today_bills']
            tot_spend += bi['today_spend']
            tot_gain += bi['today_gain']
        if ck.get('ok'):
            got = ck.get('granted') or (b.get('daily', 0) > 0)
            r['checkin'] = bool(got)
            if ck.get('granted'):
                r['checkin_at'] = now().strftime('%H:%M:%S')
        gu = a.get('gw') or {}
        if gu:
            r['gw_req'] = gu.get('req', 0)
            r['gw_fail'] = gu.get('fail', 0)
            r['gw_tok'] = gu.get('tok', 0)

    rec['balance'] = tot_bal
    rec['spend'] = tot_spend
    rec['gain'] = tot_gain
    rec['acct_count'] = len(accts_out)
    if usage.get('ok'):
        tt = usage['totals']
        rec['gw_req'] = tt['req']
        rec['gw_fail'] = tt['fail']
        rec['gw_tok'] = tt['tok']
    rec['checkin'] = sum(1 for a in accts_out if (per.get(a['id']) or {}).get('checkin'))
    rec['updated'] = now().strftime('%H:%M:%S')
    ks = sorted(days.keys())
    for k in ks[:-90]:
        days.pop(k, None)
    return hist


# ---------- 新增分析指标（供前端重设计使用，纯标准库） ----------

def _fmt_dur(sec):
    """秒数 → 「X小时Y分」（不足1分钟显示秒）。"""
    try:
        sec = int(sec or 0)
    except (TypeError, ValueError):
        sec = 0
    if sec < 60:
        return f'{sec}秒'
    if sec < 3600:
        return f'{sec // 60}分'
    h, rem = divmod(sec, 3600)
    m = rem // 60
    return f'{h}小时{m}分' if m else f'{h}小时'


def compute_health(tot, accts_out, usage):
    """整体健康度评分 0-100，逐项扣分，可解释。"""
    score = 100
    reasons = []
    for a in accts_out:
        g = a.get('gw') or {}
        st = g.get('limit_state')
        if st == 'cooling':
            score -= 25
            reasons.append(f"{a['name']} 上游冷却中")
        elif st == 'blocked':
            score -= 20
            reasons.append(f"{a['name']} 被阻断")
        elif st == 'mild':
            score -= 8
            reasons.append(f"{a['name']} 偶发限流")
        dl = a.get('days_left')
        if dl is not None and dl < 7:
            score -= 5
            reasons.append(f"{a['name']} 凭证剩 {max(0, int(dl))} 天")
    # 成功率只看「最近调用窗口」，不用网关历史累计——
    # 否则一次凌晨的风控会永久拉低分数，账号恢复了也显示异常。
    recent = usage.get('recent') or []
    if recent:
        req = len(recent)
        fail = sum(1 for r in recent if r.get('status') != 200)
        succ = (req - fail) / req * 100.0
        if succ < 90:
            score -= min(20, max(1, int(round((90.0 - succ) * 2))))
            reasons.append(f"近 {req} 次调用成功率 {succ:.0f}%")
    elif usage.get('ok') and usage.get('totals'):
        tt = usage['totals']
        req = tt.get('req') or 0
        fail = tt.get('fail') or 0
        if req > 0:
            succ = (req - fail) / req * 100.0
            if succ < 90:
                score -= min(20, max(1, int(round((90.0 - succ) * 2))))
                reasons.append(f"网关累计成功率 {succ:.0f}%")
    score = max(0, score)
    if score >= 85:
        level, label = 'good', '健康'
    elif score >= 60:
        level, label = 'warn', '注意'
    else:
        level, label = 'bad', '异常'
    return {'score': score, 'level': level, 'label': label, 'reasons': reasons}


def compute_burn(tot, usage, hist):
    """消耗速率：每时消耗、7日均值、趋势、可用天数、单次成本。"""
    td = today()
    spend = tot.get('spend') or 0
    out = {'today_spend': spend, 'today_bills': tot.get('bills') or 0}
    n = now()
    hours = max(0.5, n.hour + n.minute / 60.0)
    out['per_hour'] = round(spend / hours, 2)
    # 近7天（不含今天）spend 均值
    spends = []
    for i in range(1, 8):
        rec = (hist.get('days') or {}).get((n - datetime.timedelta(days=i)).strftime('%Y-%m-%d')) or {}
        if rec.get('spend') is not None:
            spends.append(rec.get('spend') or 0)
    avg_7d = round(sum(spends) / len(spends), 2) if spends else None
    out['avg_7d'] = avg_7d
    proj = out['per_hour'] * 24
    if avg_7d is None:
        out['trend'] = 'new'
    elif avg_7d <= 0:
        out['trend'] = 'up' if proj > 0 else 'flat'
    else:
        ratio = proj / avg_7d
        out['trend'] = 'up' if ratio > 1.2 else ('down' if ratio < 0.8 else 'flat')
    denom = max(spend, avg_7d or 0, 1)
    out['days_left'] = int((tot.get('balance') or 0) / denom)
    # 单次成本：分母用「今日计费笔数」而不是网关调用数。
    # 一次对话会产生多笔账单（主任务 + 标题生成等子任务），
    # 用网关调用数当分母会把单价放大好几倍。
    bills_n = out['today_bills'] or 0
    out['cost_per_bill'] = round(spend / bills_n, 2) if bills_n > 0 else None
    # 另给「每次网关调用的平均积分」，供对比参考
    succ = None
    if usage.get('ok'):
        for d in (usage.get('daily') or []):
            if d.get('day') == td:
                succ = (d.get('req') or 0) - (d.get('fail') or 0)
                break
    out['cost_per_call'] = round(spend / succ, 2) if (succ and succ > 0) else None
    out['today_calls'] = succ
    return out


def persist_cooldowns(accts_out, hist):
    """把冷却到期时刻持久化，避免 recent 窗口滑走后漏判。

    问题：网关 /api/usage 的 recent 只有 50 条。某账号被封后若不再被选中，
    它的 429 记录会被其他账号的新调用挤出窗口 → 面板误判为「正常」。
    解决：一旦观测到 cooldown_until，就写进 history.cooldowns 独立保存，
    每轮采集用它兜底，直到真正到期。
    """
    now_ms = int(time.time() * 1000)
    cds = hist.setdefault('cooldowns', {})
    for a in accts_out:
        g = a.get('gw') or {}
        aid = a['id']
        cu = g.get('cooldown_until')
        # 观测到新的到期时刻 → 取更晚的那个存下来
        if cu and cu > now_ms:
            old = (cds.get(aid) or {}).get('until') or 0
            if cu > old:
                cds[aid] = {'until': cu, 'name': a['name'],
                            'seen_at': now().strftime('%m-%d %H:%M:%S')}
        # 用持久化值兜底（recent 里已看不到该账号时）
        rec = cds.get(aid)
        if rec and (rec.get('until') or 0) > now_ms:
            if not g.get('cooling'):
                g['cooldown_until'] = rec['until']
                g['cooldown_left_s'] = int((rec['until'] - now_ms) / 1000)
                g['cooling'] = True
                g['limit_state'] = 'cooling'
                g['from_cache'] = True      # 标记来源，便于排查
            a['gw'] = g
        elif rec:
            cds.pop(aid, None)              # 已到期，清理
    return cds


def estimate_spend_from_balance(accts_out, hist):
    """账单接口不可用时的兜底：用余额差分推算今日消耗。

    原理：hist 里存了每次采集的余额快照。今日起始余额 - 当前余额 + 今日入账 = 今日消耗。
    没有起始快照时，用「上次快照余额 - 当前余额」给出增量（保守，只累加正增量）。
    """
    td = today()
    days = hist.setdefault('days', {})
    rec = days.setdefault(td, {})
    snaps = rec.setdefault('bal_snap', {})      # 账号id → {first, last, at}
    est_total = 0
    got_any = False
    for a in accts_out:
        b = a.get('balance') or {}
        if not b.get('ok'):
            continue
        cur = b.get('total') or 0
        aid = a['id']
        s = snaps.setdefault(aid, {'first': cur, 'last': cur})
        if s.get('first') is None:
            s['first'] = cur
        # 余额下降 → 记为消耗；上升（签到/奖励）不计入消耗
        prev = s.get('last')
        if prev is not None and cur < prev:
            s['drop'] = (s.get('drop') or 0) + (prev - cur)
        s['last'] = cur
        s['at'] = now().strftime('%H:%M:%S')
        drop = s.get('drop') or 0
        a['est_spend'] = drop
        est_total += drop
        got_any = True
    return {'ok': got_any, 'total': est_total,
            'note': '账单接口不可用，按余额下降累计估算（不含期间入账抵消）'}


def compute_balance_monitor(tot, accts_out, usage):
    """消耗均衡监控（P1）：各账号消耗占比、调用频率、风控水位预警。

    只做观测，不改网关任何配置。目的是让老板在「某个号被烧太快」时能提前看到。
    """
    now_ms = int(time.time() * 1000)
    recent = usage.get('recent') or []
    names = {a['id']: a['name'] for a in accts_out}

    # ── 1. 今日积分消耗占比 ──
    spends = []
    for a in accts_out:
        sp = (a.get('bills') or {}).get('today_spend') or 0
        spends.append({'id': a['id'], 'name': a['name'], 'spend': sp})
    total_spend = sum(x['spend'] for x in spends) or 0
    for x in spends:
        x['pct'] = round(x['spend'] / total_spend * 100, 1) if total_spend else 0
    spends.sort(key=lambda x: -x['spend'])

    # ── 2. 调用次数占比（最近窗口）──
    calls = {}
    for r in recent:
        aid = r.get('acct_id') or ''
        if not aid:
            continue
        calls[aid] = calls.get(aid, 0) + 1
    total_calls = sum(calls.values()) or 0
    call_share = [{'id': k, 'name': names.get(k, k[-6:]), 'req': v,
                   'pct': round(v / total_calls * 100, 1) if total_calls else 0}
                  for k, v in sorted(calls.items(), key=lambda kv: -kv[1])]

    # ── 3. 每账号近 1 小时调用频率 + 最小请求间隔 ──
    HOUR = 3600 * 1000
    freq = []
    for a in accts_out:
        ts = sorted([r['t'] for r in recent
                     if r.get('acct_id') == a['id'] and r.get('t')
                     and now_ms - r['t'] <= HOUR])
        gaps = [(ts[i] - ts[i - 1]) / 1000.0 for i in range(1, len(ts))]
        min_gap = round(min(gaps), 1) if gaps else None
        # 突发检测：任意 60 秒滑动窗口内的最大请求数
        burst = 0
        for i, t in enumerate(ts):
            c = sum(1 for u in ts[i:] if u - t <= 60000)
            burst = max(burst, c)
        freq.append({
            'id': a['id'], 'name': a['name'],
            'per_hour': len(ts),
            'min_gap_s': min_gap,
            'burst_60s': burst,
            'cooling': bool((a.get('gw') or {}).get('cooling')),
        })
    freq.sort(key=lambda x: -x['per_hour'])

    # ── 3b. 累计成功调用数 vs 实测封禁阈值（关键指标）──
    # 实测（2026-11-28 账本复核）：三账号分别在连续成功 50/49/48 次后被封，
    # 首次封禁 Retry-After 精确为 10800000ms = 180 分钟。
    # 这里统计「上次封禁之后」的累计成功数，逼近 45 就该预警。
    BAN_THRESHOLD = 48          # 实测最低触发值，取保守侧
    BAN_WARN = 35               # 预警线（约 73%）
    for a in accts_out:
        rs = sorted([r for r in recent if r.get('acct_id') == a['id'] and r.get('t')],
                    key=lambda r: r['t'])
        last_ban = max([r['t'] for r in rs if r.get('status') == 429] or [0])
        since = [r for r in rs if r['t'] > last_ban]
        ok_n = sum(1 for r in since if r.get('status') == 200)
        a['calls_since_ban'] = ok_n
        a['ban_threshold'] = BAN_THRESHOLD
        a['ban_pct'] = round(ok_n / BAN_THRESHOLD * 100, 1)
        a['ban_risk'] = 'high' if ok_n >= BAN_WARN else ('mid' if ok_n >= BAN_WARN * 0.6 else 'low')

    # ── 4. 水位判定（保守阈值，依据见报告）──
    # 单号 >20 次/小时 或 60 秒内 >=5 次 或 最小间隔 <5 秒 → 预警
    WARN_PER_HOUR = 20
    WARN_BURST = 5
    WARN_GAP_S = 5.0
    SHARE_WARN = 60.0
    risks = []
    for f in freq:
        why = []
        if f['per_hour'] > WARN_PER_HOUR:
            why.append(f"近1小时 {f['per_hour']} 次（阈值 {WARN_PER_HOUR}）")
        if f['burst_60s'] >= WARN_BURST:
            why.append(f"60秒内峰值 {f['burst_60s']} 次")
        if f['min_gap_s'] is not None and f['min_gap_s'] < WARN_GAP_S:
            why.append(f"最小间隔 {f['min_gap_s']} 秒")
        if why:
            risks.append({'level': 'warn', 'name': f['name'], 'why': why})
    top_share = spends[0] if spends else None
    if top_share and top_share['pct'] >= SHARE_WARN and total_spend > 0:
        risks.append({'level': 'info', 'name': top_share['name'],
                      'why': [f"今日消耗占比 {top_share['pct']}%（{top_share['spend']} 分），消耗集中"]})
    # 逼近实测封禁阈值（最高优先级预警）
    for a in accts_out:
        n_ok = a.get('calls_since_ban') or 0
        if n_ok >= BAN_WARN:
            risks.append({'level': 'warn', 'name': a['name'],
                          'why': [f"上次封禁后已成功 {n_ok} 次，实测约 {BAN_THRESHOLD} 次触发风控"
                                  f"（{a.get('ban_pct')}%），建议降频或换号"]})

    return {
        'spend_share': spends,
        'call_share': call_share,
        'freq': freq,
        'risks': risks,
        'thresholds': {'per_hour': WARN_PER_HOUR, 'burst_60s': WARN_BURST,
                       'gap_s': WARN_GAP_S, 'share_pct': SHARE_WARN,
                       'ban_calls': BAN_THRESHOLD, 'ban_warn': BAN_WARN},
        'window_calls': len(recent),
        'total_spend': total_spend,
        'ban_evidence': '实测三账号分别在连续成功 50/49/48 次后被封；首次封禁固定冷却 180 分钟',
    }


def compute_peak(usage):
    """用量高峰：请求最多的 3 个小时。返回 (列表, 最忙小时)。"""
    hourly = [h for h in (usage.get('hourly') or []) if (h.get('req') or 0) > 0] if usage.get('ok') else []
    ranked = sorted(hourly, key=lambda x: -(x.get('req') or 0))
    peak = [{'h': int(h.get('h') or 0), 'req': int(h.get('req') or 0)} for h in ranked[:3]]
    busiest = peak[0]['h'] if peak else None
    return peak, busiest


def compute_spark(accts_out, hist):
    """每账号近7天（含今天）spend 迷你趋势 + 周合计。"""
    days = hist.get('days') or {}
    n = now()
    dates = [(n - datetime.timedelta(days=i)).strftime('%Y-%m-%d') for i in range(6, -1, -1)]
    for a in accts_out:
        aid = a['id']
        spark = []
        for d in dates:
            rec = ((days.get(d) or {}).get('accounts') or {}).get(aid) or {}
            spark.append(int(rec.get('spend') or 0))
        a['spark'] = spark
        a['week_spend'] = sum(spark)


def compute_alerts(tot, accts_out, usage, hist):
    """结构化告警列表，替代前端硬编码判断。"""
    alerts = []
    cooling = [a for a in accts_out if (a.get('gw') or {}).get('cooling')]
    if cooling:
        parts = []
        for a in cooling:
            left = (a.get('gw') or {}).get('cooldown_left_s') or 0
            parts.append(f"{a['name']}(剩{_fmt_dur(left)})")
        alerts.append({'level': 'error', 'title': f"{len(cooling)} 个账号上游冷却中",
                       'detail': '、'.join(parts), 'acct': None})
    blocked = [a for a in accts_out if (a.get('gw') or {}).get('limit_state') == 'blocked']
    if blocked:
        alerts.append({'level': 'error', 'title': f"{len(blocked)} 个账号被阻断",
                       'detail': '、'.join(a['name'] for a in blocked), 'acct': None})
    mild = [a for a in accts_out if (a.get('gw') or {}).get('limit_state') == 'mild']
    if mild:
        alerts.append({'level': 'warn', 'title': f"{len(mild)} 个账号偶发限流",
                       'detail': '、'.join(a['name'] for a in mild), 'acct': None})
    orphan = (tot.get('limits') or {}).get('orphan') or {}
    if (orphan.get('limited') or 0) > 0 and cooling:
        alerts.append({'level': 'info', 'title': f"网关保护性拒绝 {orphan['limited']} 次",
                       'detail': '全部账号冷却期内网关快速拒绝，属正常保护而非故障', 'acct': None})
    expiring = [a for a in accts_out if a.get('days_left') is not None and a.get('days_left') < 7]
    if expiring:
        alerts.append({'level': 'warn', 'title': f"{len(expiring)} 个账号凭证即将过期",
                       'detail': '、'.join(f"{a['name']}(剩{max(0, int(a.get('days_left')))}天)" for a in expiring),
                       'acct': None})
    if (tot.get('balance') or 0) < 500:
        alerts.append({'level': 'warn', 'title': '积分即将耗尽',
                       'detail': f"余额合计 {tot.get('balance')} 不足 500", 'acct': None})
    yrec = (hist.get('days') or {}).get((now() - datetime.timedelta(days=1)).strftime('%Y-%m-%d')) or {}
    y_spend = yrec.get('spend') or 0
    t_spend = tot.get('spend') or 0
    if t_spend > y_spend * 2 and y_spend > 0:
        alerts.append({'level': 'info', 'title': '消耗显著上升',
                       'detail': f"今日消耗 {t_spend} 超过昨日 {y_spend} 的两倍", 'acct': None})
    if not any(x['level'] in ('error', 'warn') for x in alerts):
        alerts.append({'level': 'info', 'title': '所有账号运行正常', 'detail': '', 'acct': None})
    return alerts


def compute_latency(usage):
    """延迟分布：status==200 记录的 p50/p90/p99/min/max/avg。"""
    recs = (usage.get('recent') or []) if usage.get('ok') else []
    samples = sorted(r.get('ms') for r in recs
                     if r.get('status') == 200 and r.get('ms') is not None)
    n = len(samples)
    out = {'p50': None, 'p90': None, 'p99': None, 'min': None, 'max': None,
           'avg': None, 'samples': n}

    def pct(p):
        idx = min(n - 1, max(0, int(round((p / 100.0) * (n - 1)))))
        return round(samples[idx], 1)

    if n >= 3:
        out['p50'] = pct(50)
        out['p90'] = pct(90)
        out['p99'] = pct(99)
    if n >= 1:
        out['min'] = round(samples[0], 1)
        out['max'] = round(samples[-1], 1)
        out['avg'] = round(sum(samples) / n, 1)
    return out


def compute_metrics(tot, accts_out, usage, hist):
    """计算全部新增指标并挂到 tot / usage / 各账号上。
    每个指标块独立 try/except，失败给默认值并记入 tot['_metric_errors']，不影响主流程。"""
    errs = tot.setdefault('_metric_errors', [])
    try:
        tot['health'] = compute_health(tot, accts_out, usage)
    except Exception as e:
        tot['health'] = {'score': 100, 'level': 'good', 'label': '健康', 'reasons': []}
        errs.append(f'health: {type(e).__name__}: {e}')
    try:
        tot['burn'] = compute_burn(tot, usage, hist)
    except Exception as e:
        tot['burn'] = {}
        errs.append(f'burn: {type(e).__name__}: {e}')
    try:
        peak, busiest = compute_peak(usage)
        tot['peak'] = peak
        tot['busiest_hour'] = busiest
    except Exception as e:
        tot['peak'] = []
        tot['busiest_hour'] = None
        errs.append(f'peak: {type(e).__name__}: {e}')
    try:
        compute_spark(accts_out, hist)
    except Exception as e:
        errs.append(f'spark: {type(e).__name__}: {e}')
        for a in accts_out:
            a.setdefault('spark', [0] * 7)
            a.setdefault('week_spend', 0)
    try:
        tot['balance_monitor'] = compute_balance_monitor(tot, accts_out, usage)
        # 把风控水位预警并入告警列表（放在 alerts 计算之后会覆盖，所以这里先算）
    except Exception as e:
        tot['balance_monitor'] = {'spend_share': [], 'call_share': [], 'freq': [], 'risks': []}
        errs.append(f'balance_monitor: {type(e).__name__}: {e}')
    # 账单接口不可用 → 用余额差分兜底，避免面板显示误导性的「消耗 0」
    try:
        bad_bills = [a for a in accts_out if (a.get('bills') or {}).get('ok') is False]
        if bad_bills:
            est = estimate_spend_from_balance(accts_out, hist)
            tot['spend_estimated'] = True
            tot['spend_est'] = est
            if est.get('ok'):
                tot['spend'] = est['total']
                for a in accts_out:
                    bi = a.setdefault('bills', {})
                    if bi.get('ok') is False:
                        bi['est_spend'] = a.get('est_spend') or 0
        else:
            tot['spend_estimated'] = False
    except Exception as e:
        errs.append(f'est_spend: {type(e).__name__}: {e}')
    try:
        tot['alerts'] = compute_alerts(tot, accts_out, usage, hist)
        # 账单接口不可用告警（数据降级提示）
        bad = [a['name'] for a in accts_out if (a.get('bills') or {}).get('ok') is False]
        if bad:
            est = tot.get('spend_est') or {}
            tot['alerts'].insert(0, {
                'level': 'warn',
                'title': '账单接口暂不可用（上游 403）',
                'detail': f"{'、'.join(bad)} 的账单读取被拒；消耗已改用余额下降估算"
                          f"{'（当前 ' + str(est.get('total')) + ' 分）' if est.get('ok') else ''}"
                          f"。余额与调用数据不受影响。",
                'acct': None,
            })
        # 追加均衡监控的风险提示
        for r in (tot.get('balance_monitor') or {}).get('risks', []):
            tot['alerts'].append({
                'level': r['level'],
                'title': f"{r['name']} 调用频率偏高" if r['level'] == 'warn' else f"{r['name']} 消耗集中",
                'detail': '；'.join(r['why']),
                'acct': r['name'],
            })
    except Exception as e:
        tot['alerts'] = [{'level': 'info', 'title': '所有账号运行正常', 'detail': '', 'acct': None}]
        errs.append(f'alerts: {type(e).__name__}: {e}')
    try:
        usage['latency'] = compute_latency(usage)
    except Exception as e:
        usage['latency'] = {'p50': None, 'p90': None, 'p99': None, 'min': None, 'max': None,
                            'avg': None, 'samples': 0}
        errs.append(f'latency: {type(e).__name__}: {e}')


def collect_one(a):
    """采集单个账号的全部维度"""
    tok = a['token']
    aid = a.get('id')
    out = {k: v for k, v in a.items() if k != 'token'}
    out['balance'] = fetch_balance(tok, aid)
    out['user'] = fetch_user(tok, aid)
    out['quota'] = fetch_quota(tok, aid)
    _dc = (out['quota'].get('daily_claim') or {})
    out['checkin'] = {'ok': bool(out['quota'].get('ok')), 'granted': _dc.get('status') == 'claimed', 'status': _dc.get('status'), 'points': _dc.get('points')}
    out['bills'] = fetch_bills(token=tok, acct_id=aid)
    return out


def collect():
    t0 = time.time()
    st = load(STATE, {})
    hist = load(HIST, {'days': {}})

    accts = A.load_accounts()
    usage = fetch_usage()
    gwprov = fetch_gw_providers()
    guard = fetch_account_guard()

    # 并发采集各账号
    results = [None] * len(accts)

    def work(i, a):
        try:
            results[i] = collect_one(a)
        except Exception as e:
            results[i] = {**{k: v for k, v in a.items() if k != 'token'},
                          'balance': {'ok': False, 'err': str(e)},
                          'user': {'ok': False}, 'checkin': {'ok': False},
                          'quota': {'ok': False}, 'bills': {'ok': False}}

    ts = [threading.Thread(target=work, args=(i, a)) for i, a in enumerate(accts)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=90)

    accts_out = [r for r in results if r]

    # 把网关调用按 accountId 归到各账号（含限流 429 归因）
    now_ms = int(time.time() * 1000)
    by_acct = {}
    orphan = {'req': 0, 'fail': 0, 'limited': 0, 'last_limited': None,
              'first_limited': None, 'bare_429': 0}
    for r in (usage.get('recent') or []):
        aid = r.get('acct_id') or ''
        st_code = r.get('status')
        is429 = (st_code == 429)
        s = by_acct.setdefault(aid, {
            'req': 0, 'fail': 0, 'in': 0, 'out': 0, 'tok': 0, 'models': {},
            'limited': 0, 'last_limited': None, 'first_limited': None,
            's429': 0, 's400': 0, 's5xx': 0, 's499': 0, 'last_status': None, 'last_t': None,
            'cooldown_until': None, 'cooldown_ms': 0,
        })
        s['req'] += 1
        if st_code != 200:
            s['fail'] += 1
        if is429:
            s['s429'] += 1
            s['limited'] += 1
            t = r.get('t')
            if t:
                if s['last_limited'] is None or t > s['last_limited']:
                    s['last_limited'] = t
                if s['first_limited'] is None or t < s['first_limited']:
                    s['first_limited'] = t
            # 上游给的冷却时长：换算成冷却截止时刻（取最晚的那个）
            try:
                ra = int(r.get('retry_after_ms') or 0)
            except (TypeError, ValueError):
                ra = 0
            if ra and t:
                cd = t + ra
                if s['cooldown_until'] is None or cd > s['cooldown_until']:
                    s['cooldown_until'] = cd
                    s['cooldown_ms'] = ra
        elif st_code == 400:
            s['s400'] += 1
        elif st_code == 499:
            s['s499'] += 1
        elif st_code and 500 <= int(st_code) < 600:
            s['s5xx'] += 1
        t = r.get('t')
        if t and (s['last_t'] is None or t > s['last_t']):
            s['last_t'] = t
            s['last_status'] = st_code
        s['in'] += r.get('in') or 0
        s['out'] += r.get('out') or 0
        s['tok'] += (r.get('in') or 0) + (r.get('out') or 0)
        mn = r.get('model') or '?'
        s['models'][mn] = s['models'].get(mn, 0) + 1
        if not aid:
            orphan['req'] += 1
            if is429:
                orphan['bare_429'] += 1
                orphan['limited'] += 1
                t = r.get('t')
                if t:
                    if orphan['last_limited'] is None or t > orphan['last_limited']:
                        orphan['last_limited'] = t
                    if orphan['first_limited'] is None or t < orphan['first_limited']:
                        orphan['first_limited'] = t

    # 限流判定：最近一次 429 在 10 分钟内 → 「限流中」
    LIM_WINDOW_MS = 10 * 60 * 1000

    for a in accts_out:
        g = by_acct.get(a['id'], {
            'req': 0, 'fail': 0, 'in': 0, 'out': 0, 'tok': 0, 'models': {},
            'limited': 0, 'last_limited': None, 'first_limited': None,
            's429': 0, 's400': 0, 's5xx': 0, 's499': 0, 'last_status': None, 'last_t': None,
            'cooldown_until': None, 'cooldown_ms': 0,
        })
        g['models'] = [{'name': k, 'req': v} for k, v in sorted(g['models'].items(), key=lambda kv: -kv[1])]
        ll = g.get('last_limited')
        in_window = bool(ll and (now_ms - ll) <= LIM_WINDOW_MS)
        rate = (g['limited'] / g['req']) if g['req'] else 0
        g['limit_rate'] = round(rate * 100, 1)
        # 判定优先级（用上游 Retry-After 换算的 cooldown_until 作权威依据）：
        #   cooling = 上游明确要求冷却且未到期 → 网关此刻不会选它
        #   blocked = 冷却已过期但近期仍高频 429 且最近一次就是 429
        #   mild    = 近期有 429 但主体可用
        #   recent  = 曾 429，现已恢复
        #   none    = 从未 429
        cu = g.get('cooldown_until')
        cooldown_left = max(0, int((cu - now_ms) / 1000)) if cu else 0
        if cu and cu > now_ms:
            g['limit_state'] = 'cooling'
        elif in_window and (rate >= 0.5 or g.get('last_status') == 429):
            g['limit_state'] = 'blocked'
        elif in_window:
            g['limit_state'] = 'mild'
        elif ll:
            g['limit_state'] = 'recent'
        else:
            g['limit_state'] = 'none'
        g['limit_ago_s'] = int((now_ms - ll) / 1000) if ll else None
        g['limit_in_window'] = in_window
        g['cooldown_left_s'] = cooldown_left
        g['cooling'] = bool(cu and cu > now_ms)
        a['gw'] = g

    o_ll = orphan['last_limited']
    o_in = bool(o_ll and (now_ms - o_ll) <= LIM_WINDOW_MS)
    # 网关整体冷却不是故障：全部账号都在上游冷却期内时，网关直接快速拒绝，
    # 避免每个请求都去撞墙白等。所以状态单独叫 guarded（保护性拒绝）。
    orphan['limit_state'] = 'guarded' if o_in else ('recent' if o_ll else 'none')
    orphan['limit_ago_s'] = int((now_ms - o_ll) / 1000) if o_ll else None
    orphan['limit_in_window'] = o_in
    orphan['guard_active'] = o_in

    # 汇总（只算启用账号的余额，禁用的单独标注）
    # 冷却状态持久化兜底：必须在算汇总之前，否则 recent 滑走会漏判封禁
    try:
        persist_cooldowns(accts_out, hist)
    except Exception as e:
        print(f'[cooldowns] {type(e).__name__}: {e}', flush=True)

    # 推送通知：45 次预警 + 恢复通知（同一周期不重复推）
    push_log = []
    try:
        push_log = NT.check_and_notify(accts_out)
        for p in push_log:
            print(f"[push] {p['type']} {p['acct']} sent={p['sent']}", flush=True)
    except Exception as e:
        print(f'[push] {type(e).__name__}: {e}', flush=True)

    en = [a for a in accts_out if a['enabled']]
    tot = {
        'accounts': len(accts_out),
        'enabled': len(en),
        'balance': sum((a['balance'].get('total') or 0) for a in en),
        'balance_all': sum((a['balance'].get('total') or 0) for a in accts_out),
        'daily': sum((a['balance'].get('daily') or 0) for a in en),
        'reward': sum((a['balance'].get('reward') or 0) for a in en),
        'topup': sum((a['balance'].get('topup') or 0) for a in en),
        'monthly': sum((a['balance'].get('monthly') or 0) for a in en),
        'spend': sum((a['bills'].get('today_spend') or 0) for a in accts_out),
        'gain': sum((a['bills'].get('today_gain') or 0) for a in accts_out),
        'bills': sum((a['bills'].get('today_bills') or 0) for a in accts_out),
        'checked_in': sum(1 for a in accts_out
                          if a['checkin'].get('ok') and (a['checkin'].get('granted') or (a['balance'].get('daily') or 0) > 0)),
        'limited': sum((a.get('gw') or {}).get('limited', 0) for a in accts_out),
        'limited_accts': sum(1 for a in accts_out if (a.get('gw') or {}).get('limit_state') in ('blocked', 'cooling')),
        'cooling_accts': sum(1 for a in accts_out if (a.get('gw') or {}).get('cooling')),
        'mild_accts': sum(1 for a in accts_out if (a.get('gw') or {}).get('limit_state') == 'mild'),
        'limited_total': sum((a.get('gw') or {}).get('limited', 0) for a in accts_out) + orphan['limited'],
    }
    tot['limits'] = {
        'orphan': orphan,
        'window_ms': LIM_WINDOW_MS,
        'any_active': tot['limited_accts'] > 0,
        # 网关自动降级：按上游 Retry-After 给每个账号独立冷却，全部冷却时快速拒绝
        'ready_accts': sum(1 for a in accts_out
                           if a['enabled'] and not (a.get('gw') or {}).get('cooling')),
        'earliest_recover_s': min([(a.get('gw') or {}).get('cooldown_left_s', 0)
                                   for a in accts_out
                                   if (a.get('gw') or {}).get('cooling')] or [0]),
    }

    # 模型目录取第一个能读通的账号
    models = {'ok': False, 'list': [], 'err': '无可用账号'}
    for a in accts:
        m = fetch_models(a['token'])
        if m.get('ok'):
            models = m
            break

    hist = update_history(hist, accts_out, usage)

    # 新增分析指标（健康度/消耗/高峰/账号迷你趋势/告警/延迟），失败不影响主流程
    compute_metrics(tot, accts_out, usage, hist)

    st.update({
        'ts': int(time.time() * 1000),
        'updated': now().strftime('%Y-%m-%d %H:%M:%S'),
        'accounts': accts_out,
        'total': tot,
        'models': models, 'usage': usage, 'gw_providers': gwprov,
        'account_guard': guard,
        'history': hist,
        'backoff': BO.snapshot(),
        'push_log': push_log,
        'push_history': NT.history(12),
        'took_ms': int((time.time() - t0) * 1000),
    })
    save(STATE, st)
    save(HIST, hist)
    return st


if __name__ == '__main__':
    if not GW_MGMT:
        print('缺少 RCP_MGMT 环境变量', file=sys.stderr)
        sys.exit(2)
    try:
        st = collect()
        t = st['total']
        u = st['usage']
        print(f"[{st['updated']}] 耗时 {st['took_ms']}ms")
        print(f"  账号 {t['accounts']} 个（启用 {t['enabled']}）余额合计 {t['balance']} 今日消耗 {t['spend']} 签到 {t['checked_in']}/{t['accounts']}")
        for a in st['accounts']:
            b = a['balance']
            g = a.get('gw', {})
            flag = '✅' if a['enabled'] else '⛔'
            print(f"   {flag} {a['name']:8s} 余额={b.get('total')} 日常={b.get('daily')} "
                  f"今日消耗={a['bills'].get('today_spend')} 网关调用={g.get('req')} refresh={'有' if a['has_refresh'] else '无'}")
        if u.get('ok'):
            print(f"  网关总计: {u['totals']['req']}次 失败{u['totals']['fail']} token{u['totals']['tok']}")
        print(f"  模型目录: {len(st['models'].get('list', []))} 个")
    except Exception:
        traceback.print_exc()
        sys.exit(1)