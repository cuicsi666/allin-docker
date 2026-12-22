// 小浣熊每日积分自动领取（Playwright + Chromium）
// 逻辑：读网关 config.json 的 4 个 raccoon 账号 → 查 setting_info 是否 claimable → 用浏览器打开
// https://xiaohuanxiong.com/work/home 点「领取积分」→ 通过 API 确认 status=claimed → Bark 通知。
const fs = require('fs');
const { chromium } = require('playwright');

const CFG = process.env.GW_CONFIG || '/gw/config.json';
const ENV_FILE = process.env.ENV_FILE || '/app/.env';
const STATE_FILE = process.env.STATE_FILE || '/app/state/state.json';
const CHECK_INTERVAL_MS = Number(process.env.CHECK_INTERVAL_MS || 1800000); // 默认 30 分钟检查一次
const MAX_ATTEMPTS_PER_DAY = Number(process.env.MAX_ATTEMPTS_PER_DAY || 3);

function log(...a) { console.log(new Date().toISOString(), ...a); }

function today() {
  const d = new Date();
  const p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function loadState() {
  try { return JSON.parse(fs.readFileSync(STATE_FILE, 'utf8')) || {}; } catch { return {}; }
}
function saveState(s) {
  try { fs.mkdirSync(require('path').dirname(STATE_FILE), { recursive: true }); fs.writeFileSync(STATE_FILE, JSON.stringify(s, null, 2)); } catch (e) { log('state save err', e.message); }
}

function barkKey() {
  try {
    const s = fs.readFileSync(ENV_FILE, 'utf8');
    const m = s.match(/^RCP_BARK_KEY=(.*)$/m);
    return m ? m[1].trim().replace(/^["']|["']$/g, '') : '';
  } catch { return ''; }
}

async function bark(title, body, url) {
  const key = barkKey();
  if (!key) return;
  try {
    let u = `https://api.day.app/${key}/${encodeURIComponent(title)}/${encodeURIComponent(body)}?group=raccoon`;
    if (url) u += `&url=${encodeURIComponent(url)}`;
    await fetch(u, { signal: AbortSignal.timeout(10000) });
  } catch (e) { log('bark fail', e.message); }
}

function loadAccounts() {
  const cfg = JSON.parse(fs.readFileSync(CFG, 'utf8'));
  const out = [];
  for (const p of cfg.providers || []) {
    if (p.id !== 'raccoon') continue;
    for (const a of p.accounts || []) {
      if (a.enabled === false) continue;
      const token = a.access || a.token || '';
      if (!token) continue;
      out.push({ id: a.id, name: a.name || a.id, token });
    }
  }
  return out;
}

async function apiJson(token, p) {
  const r = await fetch('https://xiaohuanxiong.com' + p, {
    headers: { Authorization: 'Bearer ' + token, Accept: 'application/json' },
    signal: AbortSignal.timeout(20000),
  });
  const t = await r.text();
  try { return JSON.parse(t); } catch { return null; }
}

async function claimStatus(token) {
  const d = await apiJson(token, '/api/web/office/v3/setting_info');
  return (d && d.data && d.data.daily_point_claim) || null;
}

const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1';

async function tryClaim(browser, acct) {
  let st;
  try { st = await claimStatus(acct.token); } catch (e) { log(acct.name, 'status err', e.message); return { ok: false, reason: 'status_err' }; }
  if (st && st.status === 'claimed') { return { ok: true, already: true }; }
  if (st && st.enabled === false) { return { ok: false, reason: 'disabled', skip: true }; }

  const ctx = await browser.newContext({
    viewport: { width: 390, height: 844 }, deviceScaleFactor: 2,
    isMobile: true, hasTouch: true, locale: 'zh-CN', userAgent: UA,
  });
  await ctx.addCookies([
    { name: 'xhx_token', value: acct.token, domain: '.xiaohuanxiong.com', path: '/', secure: true },
    { name: 'raccoon_token', value: acct.token, domain: '.xiaohuanxiong.com', path: '/', secure: true },
  ]);
  const page = await ctx.newPage();
  let claimed = false;
  page.on('response', async (resp) => {
    try {
      const u = resp.url();
      if (u.includes('/api/web/points/v2/daily-claim') && !u.includes('prepare')) {
        const j = await resp.json().catch(() => null);
        if (j && j.code === 0 && j.data && j.data.status === 'claimed') claimed = true;
      }
    } catch {}
  });

  try {
    await page.goto('https://xiaohuanxiong.com/work/home', { waitUntil: 'domcontentloaded', timeout: 60000 });
  } catch (e) { log(acct.name, 'goto err', e.message); await ctx.close(); return { ok: false, reason: 'goto_err' }; }

  const btn = page.locator('button:has-text("领取积分")').first();
  try {
    await btn.waitFor({ state: 'visible', timeout: 30000 });
  } catch {
    const st2 = await claimStatus(acct.token).catch(() => null);
    if (st2 && st2.status === 'claimed') { await ctx.close(); return { ok: true, already: true }; }
    await page.screenshot({ path: `/app/shots/${acct.id}.png` }).catch(() => {});
    await ctx.close();
    return { ok: false, reason: 'no_button' };
  }

  await btn.click({ timeout: 10000 }).catch((e) => log(acct.name, 'click err', e.message));

  const deadline = Date.now() + 45000;
  while (Date.now() < deadline) {
    if (claimed) break;
    await page.waitForTimeout(2000);
    const st2 = await claimStatus(acct.token).catch(() => null);
    if (st2 && st2.status === 'claimed') { claimed = true; break; }
  }

  if (!claimed) {
    let hint = '';
    try { hint = (await page.locator('body').innerText()).slice(0, 300).replace(/\n+/g, ' '); } catch {}
    await page.screenshot({ path: `/app/shots/${acct.id}.png` }).catch(() => {});
    log(acct.name, '未确认领取（可能需验证码）', hint.slice(0, 120));
    await ctx.close();
    return { ok: false, reason: 'captcha', hint };
  }
  await ctx.close();
  log(acct.name, '领取成功 ✅');
  return { ok: true, claimed: true };
}

async function cycle() {
  const accts = loadAccounts();
  if (!accts.length) { log('no raccoon accounts'); return; }
  const day = today();
  const state = loadState();
  if (state.day !== day) { state.day = day; state.attempts = {}; state.failNotified = {}; }
  const attempts = state.attempts || (state.attempts = {});

  const need = [];
  for (const a of accts) {
    try {
      const st = await claimStatus(a.token);
      if (st && st.status === 'claimable') {
        if ((attempts[a.id] || 0) >= MAX_ATTEMPTS_PER_DAY) { log(a.name, '今日已尝试', attempts[a.id], '次，跳过'); continue; }
        need.push(a);
      } else if (st && st.status === 'claimed') {
        log(a.name, '今日已领取');
      } else {
        log(a.name, '状态:', st ? st.status : 'null');
      }
    } catch (e) { log(a.name, 'pre-check err', e.message); }
  }
  log(`账号 ${accts.length} 个，今日待领取 ${need.length} 个`);
  if (!need.length) { saveState(state); return; }

  const browser = await chromium.launch({ headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const results = [];
  for (const a of need) {
    attempts[a.id] = (attempts[a.id] || 0) + 1;
    try {
      const r = await tryClaim(browser, a);
      results.push({ name: a.name, id: a.id, ...r });
      if (r.ok) { delete state.failNotified[a.id]; }
    } catch (e) {
      log(a.name, 'claim exception', e.message);
      results.push({ name: a.name, id: a.id, ok: false, reason: 'exception' });
    }
  }
  await browser.close();

  for (const r of results) {
    if (!r.ok && !state.failNotified[r.id] && attempts[r.id] >= MAX_ATTEMPTS_PER_DAY) {
      state.failNotified[r.id] = true;
      await bark('⚠️ 小浣熊自动签到需要处理', `${r.name}：${r.reason}，今日已尝试 ${attempts[r.id]} 次，请手动领取`, 'https://xiaohuanxiong.com/work/home');
    }
    if (!r.ok && attempts[r.id] < MAX_ATTEMPTS_PER_DAY) {
      log(r.name, '本次未成功（', r.reason, '），稍后重试（已尝试 ' + attempts[r.id] + ' 次）');
    }
  }
  saveState(state);
}

(async () => {
  fs.mkdirSync('/app/shots', { recursive: true });
  log('raccoon-claim 启动，间隔', CHECK_INTERVAL_MS, 'ms');
  for (;;) {
    try { await cycle(); } catch (e) { log('cycle err', e.message); }
    await new Promise(r => setTimeout(r, CHECK_INTERVAL_MS));
  }
})();
