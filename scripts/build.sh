#!/usr/bin/env bash
# 编译无界面网关：产物 allin.jar（需要 JDK 17 + lib/ 下的依赖）
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d lib ] || ./scripts/fetch-libs.sh
rm -rf build/classes && mkdir -p build/classes
find src -name '*.java' > build/sources.txt
javac -nowarn -encoding UTF-8 -d build/classes -cp "lib/*" @build/sources.txt
jar --create --file allin.jar --main-class com.gaeul.allin.AllInServer -C build/classes .
ls -lh allin.jar
