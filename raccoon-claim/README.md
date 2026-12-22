# 小浣熊每日积分自动领取

Playwright + Chromium 无头浏览器，直接走官方网页版流程（真实点击「领取积分」），自动处理阿里云验证码 SDK。

## 原理

1. 读网关 `config.json` 里的 raccoon 账号 access token
2. 查 `setting_info.daily_point_claim.status`：`claimable` 才动手，`claimed` 跳过
3. 开一个 iPhone 视口的无头 Chromium，注入 `xhx_token` cookie 打开 `https://xiaohuanxiong.com/work/home`
4. 点「领取积分」按钮 → 页面自动加载阿里云验证码 SDK 并完成校验
5. 轮询 `setting_info` 确认 `status == claimed`

## 部署

```bash
docker compose up -d --build
```

挂载说明：`/opt/allin/data` → `/gw:ro`（读账号），`/opt/raccoon/.env` → `/app/.env`（Bark Key），`state`/`shots` 目录持久化。

环境变量 `CHECK_INTERVAL_MS`（默认 30 分钟检查一次）、`MAX_ATTEMPTS_PER_DAY`（默认 3 次）。

## 注意

- 每天 00:00 后 `daily_point_claim` 重置为 claimable，容器下一轮检查自动领取
- 若遇到滑块验证码拦截，会截图存 `/app/shots/` 并 Bark 通知手动领取
