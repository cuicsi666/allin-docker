# All In 网关 —— 无界面 Docker 版（由 Android 版移植）
# 多阶段构建：阶段一用 JDK 编译源码，阶段二用 JRE 运行
# 这样 clone 后无需预置 allin.jar / lib，直接 docker compose up -d --build

# ── 构建阶段 ──
FROM eclipse-temurin:17-jdk-jammy AS build
WORKDIR /build
COPY src ./src
COPY assets ./assets
COPY scripts ./scripts
# 下载依赖并编译（产出 /build/allin.jar 与 /build/lib）
RUN bash ./scripts/fetch-libs.sh && bash ./scripts/build.sh

# ── 运行时阶段 ──
FROM eclipse-temurin:17-jre-jammy

ENV TZ=Asia/Shanghai \
    LANG=C.UTF-8 \
    ALLIN_DATA_DIR=/data \
    ALLIN_ASSETS_DIR=/app/assets \
    ALLIN_ALLOWED_HOSTS=localhost,127.0.0.1

WORKDIR /app
COPY --from=build /build/allin.jar /app/allin.jar
COPY --from=build /build/lib /app/lib
COPY assets /app/assets

RUN mkdir -p /data
VOLUME ["/data"]
EXPOSE 3425

ENTRYPOINT ["java", "-Xms64m", "-Xmx256m", "-XX:+UseSerialGC", \
            "-Dfile.encoding=UTF-8", "-Duser.timezone=Asia/Shanghai", \
            "-cp", "/app/allin.jar:/app/lib/*", "com.gaeul.allin.AllInServer"]
