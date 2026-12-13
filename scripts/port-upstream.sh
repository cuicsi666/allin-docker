#!/usr/bin/env bash
# 上游出新版时重新移植：拉源码 → 只保留纯 Java 核心 → 打补丁（shims/ 由本仓库维护）
# 用法: scripts/port-upstream.sh [git-ref]   默认 main
set -euo pipefail
cd "$(dirname "$0")/.."
ref="${1:-main}"
tmp=$(mktemp -d)
git clone --depth 1 --branch "$ref" https://github.com/xunianooo/All-in.git "$tmp/up"
rm -rf src/java && mkdir -p src/java
cp -r "$tmp/up/app/src/main/java/." src/java/
cp -r "$tmp/up/app/src/main/assets/." assets/
# 去掉依赖 Android 框架的界面/服务/系统集成类（由 src/shims 提供无界面替代）
cd src/java/com/gaeul/allin
rm -f MainActivity.java LoginActivity.java GatewayService.java KeepAliveScheduler.java \
      KeepAliveReceiver.java BootReceiver.java AppUpdateManager.java AppUpdateJobService.java \
      BackgroundKeepAlive.java AccountTransferController.java AccountExportDocument.java \
      BackupActivityController.java PermissionCenter.java
cd - >/dev/null
# 核心补丁：0001 域名反代访问；0002 敏感操作改认管理凭据
for p in patches/*.patch; do echo "apply $p"; patch -p1 < "$p"; done
./scripts/build.sh
echo "移植完成：$tmp/up"
