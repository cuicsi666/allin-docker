FROM node:24-slim
WORKDIR /app
ENV PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.npmmirror.com/binaries/playwright \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    TZ=Asia/Shanghai
COPY package.json .
RUN npm config set registry https://registry.npmmirror.com \
 && npm install --no-audit --no-fund \
 && npx playwright install --with-deps chromium
COPY claim.js .
CMD ["node", "claim.js"]
