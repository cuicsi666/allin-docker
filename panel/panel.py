#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""小浣熊控制台 · HTTP 服务（纯标准库）

认证：登录页 + HMAC 签名 Cookie（HttpOnly / SameSite=Lax）
路由同时支持 /api/* 与 /console-api/*（后者供 nginx 同域反代使用）
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect as C

PORT = int(os.environ.get('RCP_PORT', '7868'))
INTERVAL = int(os.environ.get('RCP_INTERVAL', '180'))
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web')

# ── 认证配置 ──
AUTH_ON = os.environ.get('RCP_AUTH_SESSION', '1') == '1'
USER = os.environ.get('RCP_USER', 'admin')
PASS = os.environ.get('RCP_PASS', '')
SECRET = os.environ.get('RCP_SECRET', '')
SESSION_DAYS = int(os.environ.get('RCP_SESSION_DAYS', '1095'))
_DAYS_LABEL = f'{SESSION_DAYS // 365} 年' if SESSION_DAYS >= 365 else f'{SESSION_DAYS} 天'
COOKIE = 'rc_session'
COOKIE_PATH = '/'

# 数据目录（用于持久化自动生成的密码/密钥）
_DATA_DIR = os.environ.get('RCP_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data'))
_PASS_FILE = os.path.join(_DATA_DIR, 'console-pass')
_SECRET_FILE = os.path.join(_DATA_DIR, 'console-secret')


def _ensure_credentials():
    """未显式配置密码/密钥时，自动生成并持久化，避免硬编码、也避免每次重启变化。"""
    global PASS, SECRET
    if AUTH_ON:
        if not PASS:
            try:
                os.makedirs(_DATA_DIR, exist_ok=True)
                if os.path.isfile(_PASS_FILE):
                    PASS = open(_PASS_FILE, encoding='utf-8').read().strip()
                else:
                    PASS = secrets.token_urlsafe(9)
                    with open(_PASS_FILE, 'w', encoding='utf-8') as f:
                        f.write(PASS)
                    os.chmod(_PASS_FILE, 0o600)
                    print(f'[console] 未设置密码，已生成随机登录密码：{PASS}（存于 {_PASS_FILE}）', flush=True)
            except Exception as e:
                print(f'[console] 密码持久化失败：{e}', flush=True)
        if not SECRET:
            try:
                os.makedirs(_DATA_DIR, exist_ok=True)
                if os.path.isfile(_SECRET_FILE):
                    SECRET = open(_SECRET_FILE, encoding='utf-8').read().strip()
                else:
                    SECRET = secrets.token_hex(24)
                    with open(_SECRET_FILE, 'w', encoding='utf-8') as f:
                        f.write(SECRET)
                    os.chmod(_SECRET_FILE, 0o600)
            except Exception as e:
                print(f'[console] 密钥持久化失败：{e}', flush=True)


_ensure_credentials()

_lock = threading.Lock()
_last_err = ''


# ── 会话令牌 ──
def make_token(days=None):
    exp = int(time.time()) + (days or SESSION_DAYS) * 86400
    raw = str(exp)
    sig = hmac.new(SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest()[:40]
    return f'{raw}.{sig}'


def check_token(tok):
    if not tok or '.' not in tok:
        return False
    try:
        exp, sig = tok.split('.', 1)
        if int(exp) < time.time():
            return False
        want = hmac.new(SECRET.encode(), exp.encode(), hashlib.sha256).hexdigest()[:40]
        return hmac.compare_digest(sig, want)
    except Exception:
        return False


LOGIN_HTML = '''<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>登录 · All In 网关</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{min-height:100vh;display:grid;place-items:center;padding:20px;
  background:linear-gradient(135deg,#eef2f7 0%,#f7f9fc 40%,#eaf0f8 100%);
  font:14px/1.6 -apple-system,BlinkMacSystemFont,"SF Pro SC","PingFang SC",sans-serif;
  color:#111827}
.wrap{width:100%;max-width:360px}
.card{background:#fff;border:1px solid #e3e8ef;border-radius:20px;padding:30px 26px;
  box-shadow:0 8px 32px rgba(16,24,40,.08),0 2px 8px rgba(16,24,40,.04)}
.logo{width:52px;height:52px;border-radius:16px;display:grid;place-items:center;
  background:linear-gradient(135deg,#fb923c,#f97316);color:#fff;font-size:26px;
  margin-bottom:16px;box-shadow:0 4px 14px rgba(249,115,22,.3)}
h1{font-size:20px;font-weight:680;letter-spacing:-.3px}
.sub{font-size:12.5px;color:#8c959f;margin-top:5px;margin-bottom:22px}
label{display:block;font-size:12px;color:#4b5563;font-weight:600;margin-bottom:6px}
input{width:100%;padding:11px 13px;border:1px solid #d8dee4;border-radius:10px;
  font-size:14px;font-family:inherit;background:#fbfcfd;transition:.18s;outline:none}
input:focus{border-color:#2563eb;background:#fff;box-shadow:0 0 0 3px rgba(37,99,235,.1)}
.field{margin-bottom:14px}
button{width:100%;padding:12px;border:none;border-radius:10px;cursor:pointer;
  background:linear-gradient(135deg,#2563eb,#1d4ed8);color:#fff;font-size:14.5px;
  font-weight:600;font-family:inherit;margin-top:6px;
  box-shadow:0 3px 12px rgba(37,99,235,.28);transition:.18s}
button:active{transform:scale(.98);box-shadow:0 1px 6px rgba(37,99,235,.24)}
.err{background:#fef2f2;border:1px solid #fecaca;color:#b91c1c;border-radius:9px;
  padding:9px 12px;font-size:12.5px;margin-bottom:14px}
.foot{text-align:center;font-size:11px;color:#9ca3af;margin-top:18px;line-height:1.7}
</style></head>
<body><div class="wrap"><div class="card">
  <div class="logo">🐳</div>
  <h1>All In 网关</h1>
  <div class="sub">请输入访问密码以进入控制台</div>
  {ERR}
  <form method="POST" action="/login">
    <div class="field"><label>账号</label>
      <input name="u" value="{USER}" autocomplete="username" required></div>
    <div class="field"><label>密码</label>
      <input name="p" type="password" autocomplete="current-password"
             placeholder="••••••••" required autofocus></div>
    <button type="submit">登 录</button>
  </form>
</div>
<div class="foot">🦞 小龙虾出品 · 登录状态保持 {DAYS}</div>
</div></body></html>'''


def refresh():
    global _last_err
    with _lock:
        try:
            C.collect()
            _last_err = ''
            return True
        except Exception as e:
            _last_err = f'{type(e).__name__}: {e}'
            traceback.print_exc()
            return False


def bg_loop():
    while True:
        refresh()
        time.sleep(INTERVAL)


def read_state():
    st = C.load(C.STATE, {})
    st['stale_s'] = int(time.time() - st.get('ts', 0) / 1000) if st.get('ts') else None
    st['last_err'] = _last_err
    st['interval'] = INTERVAL
    return st


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'AllInConsole/2.0'

    def log_message(self, fmt, *a):
        pass

    # ── 工具 ──
    def _send(self, code, body, ctype='application/json; charset=utf-8', extra=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _redirect(self, to, extra=None):
        self.send_response(302)
        self.send_header('Location', to)
        self.send_header('Content-Length', '0')
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()

    def _cookie(self, name):
        raw = self.headers.get('Cookie', '')
        for part in raw.split(';'):
            k, _, v = part.strip().partition('=')
            if k == name:
                return unquote(v)
        return ''

    def _logged_in(self):
        if not AUTH_ON:
            return True
        return check_token(self._cookie(COOKIE))

    def _secure_cookie_ok(self):
        # 判断是否 https（nginx 会带 X-Forwarded-Proto）
        return (self.headers.get('X-Forwarded-Proto', '') or '').lower() == 'https'

    # ── GET ──
    def do_GET(self):
        p = self.path.split('?')[0]
        # 兼容 /console-api/* 与 /api/*
        if p.startswith('/console-api/'):
            p = '/api/' + p[len('/console-api/'):]
        if p in ('/healthz', '/health'):
            return self._send(200, '{"ok":true}')

        if p == '/login':
            if self._logged_in():
                return self._redirect('/')
            body = LOGIN_HTML.replace('{ERR}', '').replace('{USER}', USER) \
                             .replace("{DAYS}", _DAYS_LABEL)
            return self._send(200, body, 'text/html; charset=utf-8')

        if not self._logged_in():
            if p.startswith('/api/'):
                return self._send(401, json.dumps({'ok': False, 'err': '未登录'}),
                                  'application/json; charset=utf-8')
            return self._redirect('/login')

        if p == '/logout':
            return self._redirect('/login', [('Set-Cookie',
                f'{COOKIE}=; Path={COOKIE_PATH}; Max-Age=0; HttpOnly; SameSite=Lax')])
        # 登录后自动带管理凭据跳转到网关后台（避免手动记 URL 片段）
        if p == '/gateway':
            mgmt = C.GW_MGMT
            key = os.environ.get('RCP_GW_KEY', '')
            frag = '#manage=' + mgmt + ('&key=' + key if key else '')
            return self._redirect('/admin' + frag)
        if p == '/api/data':
            return self._send(200, json.dumps(read_state(), ensure_ascii=False))
        if p == '/api/refresh':
            ok = refresh()
            return self._send(200, json.dumps({'ok': ok, 'err': _last_err}, ensure_ascii=False))
        if p in ('/', '/index.html'):
            try:
                with open(os.path.join(WEB_DIR, 'index.html'), 'rb') as f:
                    return self._send(200, f.read(), 'text/html; charset=utf-8')
            except Exception as e:
                return self._send(500, f'页面缺失: {e}', 'text/plain; charset=utf-8')
        return self._send(404, 'not found', 'text/plain; charset=utf-8')

    # ── POST ──
    def do_POST(self):
        p = self.path.split('?')[0]
        if p.startswith('/console-api/'):
            p = '/api/' + p[len('/console-api/'):]

        if p == '/login':
            try:
                n = int(self.headers.get('Content-Length') or 0)
                raw = self.rfile.read(n).decode('utf-8', 'replace') if n else ''
                form = parse_qs(raw)
                u = (form.get('u') or [''])[0]
                pw = (form.get('p') or [''])[0]
            except Exception:
                u = pw = ''
            if u == USER and PASS and pw == PASS:
                tok = make_token()
                flags = f'Path={COOKIE_PATH}; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Lax'
                if self._secure_cookie_ok():
                    flags += '; Secure'
                return self._redirect('/', [('Set-Cookie', f'{COOKIE}={tok}; {flags}')])
            body = LOGIN_HTML.replace('{ERR}',
                '<div class="err">账号或密码不正确</div>').replace('{USER}', USER) \
                .replace("{DAYS}", _DAYS_LABEL)
            return self._send(200, body, 'text/html; charset=utf-8')

        if not self._logged_in():
            return self._send(401, json.dumps({'ok': False, 'err': '未登录'}),
                              'application/json; charset=utf-8')

        if p == '/api/refresh':
            ok = refresh()
            return self._send(200, json.dumps({'ok': ok, 'err': _last_err}, ensure_ascii=False))
        if p == '/api/backoff/reset':
            C.BO.clear_all()
            ok = refresh()
            return self._send(200, json.dumps({'ok': ok, 'reset': True}, ensure_ascii=False))
        if p == '/api/guard/reset':
            okg, dg = C.http(C.GW_BASE + '/api/account-guard',
                             {'X-All-In-Management': C.GW_MGMT}, 'POST',
                             {'accountId': 'all'})
            ok = refresh()
            return self._send(200, json.dumps({'ok': ok, 'gw': dg if okg else str(dg)[:120]},
                                              ensure_ascii=False))
        return self._send(404, 'not found', 'text/plain; charset=utf-8')


if __name__ == '__main__':
    # 自动生成模式下 PASS/SECRET 已在 _ensure_credentials() 里补齐；
    # 只有当显式要求认证却仍未就绪时才拒绝（极端 IO 异常场景）
    if AUTH_ON and (not PASS or not SECRET):
        print('!! 认证已开启但密码/密钥仍未就绪，拒绝启动', file=sys.stderr)
        sys.exit(2)
    print(f'[console] port={PORT} auth={AUTH_ON} interval={INTERVAL}s user={USER}', flush=True)
    threading.Thread(target=bg_loop, daemon=True).start()
    ThreadingHTTPServer(('0.0.0.0', PORT), H).serve_forever()