#!/usr/bin/env bash
# 下载运行时依赖（与上游 app/build.gradle 对齐）
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p lib
base=https://repo1.maven.org/maven2
curl -sSLf -o lib/nanohttpd-2.3.1.jar      $base/org/nanohttpd/nanohttpd/2.3.1/nanohttpd-2.3.1.jar
curl -sSLf -o lib/okhttp-4.12.0.jar        $base/com/squareup/okhttp3/okhttp/4.12.0/okhttp-4.12.0.jar
curl -sSLf -o lib/okio-jvm-3.6.0.jar       $base/com/squareup/okio/okio-jvm/3.6.0/okio-jvm-3.6.0.jar
curl -sSLf -o lib/kotlin-stdlib-1.9.10.jar $base/org/jetbrains/kotlin/kotlin-stdlib/1.9.10/kotlin-stdlib-1.9.10.jar
curl -sSLf -o lib/zstd-jni-1.5.7-4.jar     $base/com/github/luben/zstd-jni/1.5.7-4/zstd-jni-1.5.7-4.jar
ls -lh lib
