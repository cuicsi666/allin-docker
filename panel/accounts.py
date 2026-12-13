#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多账号支持：从 All In 网关 config.json 读取全部小浣熊账号"""
import json, os, datetime

CFG_PATH = os.environ.get('RCP_GW_CONFIG', '/opt/allin/data/config.json')
TZ = datetime.timezone(datetime.timedelta(hours=8))


def load_accounts():
    """返回 [{id,name,enabled,token,refresh,expires,uid,accountId}]，读不到则回退环境变量单账号。"""
    out = []
    try:
        with open(CFG_PATH, encoding='utf-8') as f:
            cfg = json.load(f)
        for p in cfg.get('providers', []):
            if p.get('id') != 'raccoon':
                continue
            for a in p.get('accounts', []):
                tok = a.get('access') or a.get('token') or ''
                if not tok or len(tok) < 100:
                    continue
                exp = a.get('expires') or 0
                out.append({
                    'id': a.get('id'),
                    'name': a.get('name') or a.get('accountId') or (a.get('id') or '')[-8:],
                    'account_id': a.get('accountId'),
                    'uid': a.get('uid'),
                    'enabled': bool(a.get('enabled')),
                    'token': tok,
                    'has_refresh': bool(a.get('refresh')),
                    'expires': exp,
                    'expires_str': datetime.datetime.fromtimestamp(exp / 1000, TZ).strftime('%Y-%m-%d %H:%M') if exp else '',
                    'days_left': round((exp / 1000 - datetime.datetime.now(TZ).timestamp()) / 86400, 1) if exp else None,
                    'source': a.get('source'),
                    'added_at': a.get('addedAt'),
                    'last_refresh': a.get('lastRefresh'),
                })
    except Exception as e:
        print(f'[accounts] 读取 {CFG_PATH} 失败: {e}', flush=True)

    if not out:
        t = os.environ.get('RCP_TOKEN', '')
        if t:
            out = [{'id': 'env', 'name': '默认账号', 'account_id': '', 'uid': '',
                    'enabled': True, 'token': t, 'has_refresh': False, 'expires': 0,
                    'expires_str': '', 'days_left': None, 'source': 'env',
                    'added_at': None, 'last_refresh': None}]
    # 启用的排前面
    out.sort(key=lambda x: (not x['enabled'], x['name']))
    return out


def mask_phone(ph):
    ph = str(ph or '')
    return (ph[:3] + '****' + ph[-4:]) if len(ph) >= 7 else ph