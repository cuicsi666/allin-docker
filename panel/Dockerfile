# All In 网关 · 监控面板（纯标准库，无第三方依赖）
FROM python:3.11-slim

ENV TZ=Asia/Shanghai \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY panel.py collect.py accounts.py backoff.py notify.py ./
COPY web ./web

RUN mkdir -p /app/data
VOLUME ["/app/data"]
EXPOSE 7868

CMD ["python3", "-u", "/app/panel.py"]
