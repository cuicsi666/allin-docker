# All In 网关 · Docker 版

把 [xunianooo/All-in](https://github.com/xunianooo/All-in)（原本是 Android App，把手机变成 AI 网关）
的**网关内核 + 管理面板**移植成无界面服务，用 Docker 一条命令部署，开箱即用。

> 上游 MIT 协议（含 Magpie 贡献），本项目同样 MIT 开源。

## 这是什么

All-in 是一个**多供应商聚合网关**：一个 OpenAI/Anthropic 兼容的 API 入口，背后接 20+ 家
AI 供应商（DeepSeek、Qwen、Kimi、GLM、小浣熊、Codex、Copilot、MiniMax……），统一鉴权、
统一计费、自动路由、自动冷却。本项目把它的核心内核剥离 Android 依赖，跑进 Docker。

## 特性

- ✅ **一条命令部署**：`docker compose up -d`，无需 Android、无需编译
- ✅ **20+ 供应商**：OpenAI / Anthropic 兼容，管理面板可视化配置
- ✅ **账号自动保护**：某账号临近风控阈值时主动限流（可调阈值/窗口），见 [账号保护机制](docs/账号保护机制.md)
- ✅ **内置监控面板**（可选）：余额、消耗、限流状态、调用统计一屏看全
- ✅ **数据持久化**：账号凭据、用量账本、管理密钥全部落在 `./data`

## 快速开始

```bash
# 1. 准备环境变量（首次可选，默认本机访问）
cp .env.example .env

# 2. 构建并启动（需要 Docker + Compose，构建用 JDK17 镜像自动完成）
docker compose up -d

# 3. 查看初始口令
docker compose logs allin | head -20
```

启动后：

| 入口 | 地址 | 说明 |
|---|---|---|
| 管理面板 | `http://<主机>:3425/` | 需带管理凭据（日志里打印）|
| OpenAI 兼容 API | `http://<主机>:3425/v1` | Bearer 鉴权 |
| 监控面板（可选） | `http://<主机>:7868/` | `--profile console` 启动 |

> 公网部署请务必在前面加一层 Nginx/Caddy 做 HTTPS 反代，并设置 `ALLIN_ALLOWED_HOSTS`，
> 详见 [部署指南](docs/部署指南.md)。

## 目录结构

```
├── Dockerfile              # 网关镜像（JDK17 运行时）
├── docker-compose.yml      # 一键部署（网关 + 可选面板）
├── .env.example            # 环境变量模板
├── src/
│   ├── java/               # 上游网关核心（226 文件，含 AccountGuard 定制）
│   └── shims/              # Android 兼容层（无界面启动器）
├── assets/                 # 管理面板 dashboard.html、默认配置、图标
├── patches/                # 移植补丁（域名反代、敏感操作凭据）
├── panel/                  # 监控面板（Python 标准库，可选）
├── scripts/                # build.sh / fetch-libs.sh / port-upstream.sh
└── docs/                   # 文档
```

## 文档

- [部署指南](docs/部署指南.md) —— 完整部署、HTTPS 反代、数据备份
- [配置说明](docs/配置说明.md) —— 环境变量、账号保护参数、路由模式
- [账号保护机制](docs/账号保护机制.md) —— 为什么需要、阈值怎么定
- [AI 部署指引](docs/AI部署指引.md) —— 把本文档直接发给 AI，让它帮你部署

## 与上游的关系

本项目是上游 [All-in](https://github.com/xunianooo/All-in) 的 Docker 移植分支，核心改动：

1. **Android 依赖剥离**：用 `src/shims` 的 4 个兼容类替代 Android Context/Log/Service
2. **2 个补丁**：`0001` 支持域名+HTTPS 反代访问；`0002` 敏感操作改认管理凭据
3. **账号自动保护**：新增 `AccountGuard`（上游无此功能，见账号保护机制文档）
4. **监控面板**：新增 `panel/`（可选，Python 标准库实现）

上游出新版时，可用 `scripts/port-upstream.sh` 重新移植合并。

## 许可证

MIT，见 [LICENSE](LICENSE)。上游致谢：Gaeul（All-in）、Magpie 社区。
