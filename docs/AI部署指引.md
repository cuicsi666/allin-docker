# AI 部署指引

> 本文件是给 **AI 助手（Claude / GPT / Gemini / DeepSeek 等）** 读的部署手册。
> 用户会把本文档（或整个仓库）发给 AI，AI 应据此**直接执行部署**，无需追问细节。

## 任务

帮用户把这个「All In 网关」项目部署到一台 Linux 服务器上，并确保能正常访问。

## 前置条件（先检查）

执行前确认服务器满足：

- [ ] Linux x86_64 / arm64，有 root 或 sudo 权限
- [ ] 已安装 Docker 和 Docker Compose（`docker compose version` 能跑通）
- [ ] 若需要公网访问：有域名解析到本机，且 80/443 端口可访问

如果 Docker 没装，先安装（以 Ubuntu/Debian 为例）：

```bash
curl -fsSL https://get.docker.com | sh
systemctl enable --now docker
```

## 部署步骤（按顺序执行）

### 第 1 步：获取代码

```bash
git clone <仓库地址> all-in-docker
cd all-in-docker
```

### 第 2 步：准备环境变量

```bash
cp .env.example .env
```

然后编辑 `.env`。**至少设置**：

```bash
ALLIN_ALLOWED_HOSTS=localhost,127.0.0.1
```

如果用户提供了域名，改成（域名替换为实际值）：

```bash
ALLIN_ALLOWED_HOSTS=实际域名
```

### 第 3 步：构建并启动

```bash
docker compose up -d --build
```

### 第 4 步：读取初始凭据

```bash
docker compose logs allin | head -30
```

从日志里找到两个值，**一定要转告用户并请其保存**：

- `网关口令 (Bearer): xxx` —— 客户端调用 API 用的 Key
- `管理凭据 (X-All-In-Management): xxx` —— 管理面板授权

### 第 5 步：验证

```bash
# 本机健康检查（替换 <网关口令> 为上一步拿到的值）
curl -s http://127.0.0.1:3425/v1/models \
  -H "Authorization: Bearer <网关口令>"
```

返回模型列表 JSON 即部署成功。

## 可选：启用监控面板

```bash
docker compose --profile console up -d --build
docker compose logs console | grep -E "随机登录密码|console"
```

面板地址 `http://127.0.0.1:7868/`，登录账号默认 `admin`，密码看日志（首次自动生成）。

## 可选：公网 HTTPS 反代

如果用户要求公网访问，配 Nginx（见 `docs/部署指南.md` 第五节），要点：

- 反代到 `127.0.0.1:3425`
- **必须**关掉 proxy_buffering / gzip（SSE 流式推理）
- `ALLIN_ALLOWED_HOSTS` 必须包含对外域名
- 证书可用 certbot 申请

## 关键注意事项（务必遵守）

1. **不要修改** `assets/default_config.json`、`src/` 里的核心代码，除非用户明确要求
2. `./data/` 是运行时数据（含密钥），**不要提交进 git、不要泄露**
3. 网关默认只监听 `127.0.0.1:3425`，这是安全设计，不要改成 `0.0.0.0`
4. 遇到 `ALLIN_ALLOWED_HOSTS` 相关 403，说明域名没加白名单
5. 首次启动若没设 `ALLIN_AUTH_KEY`，网关口令是随机生成的，看日志拿

## 常见错误排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `docker compose` 命令不存在 | 旧版 docker-compose | 用 `docker-compose` 或升级 Docker |
| 构建报错 | 网络拉不到 JDK 镜像 | 换 Docker 镜像加速器 |
| 访问 403 | Host 不在白名单 | 改 `.env` 的 ALLIN_ALLOWED_HOSTS 后 `docker compose up -d` |
| 面板「未提供管理授权」 | URL 缺管理凭据片段 | 用日志里的 `#manage=...&key=...` 拼上 |
| API 429 | 上游限流 | 正常，网关自动冷却切换，见账号保护机制文档 |

## 部署完成的交付清单

完成后向用户报告：

1. 访问地址（HTTP 或 HTTPS）
2. 网关口令 + 管理凭据（提醒妥善保存）
3. 监控面板地址 + 登录账号密码（如启用）
4. 下一步建议：让用户到管理面板接入自己的 AI 账号
