# 阶段一：构建 Vue 应用
FROM swr.cn-north-4.myhuaweicloud.com/ddn-k8s/docker.io/node:16-alpine AS builder
WORKDIR /app
COPY ops-frontend/package*.json ./
RUN npm config set registry https://registry.npmmirror.com
RUN npm ci --prefer-offline
COPY ops-frontend/ .
RUN npm run build:prod

# 阶段二：用 nginx 提供静态文件
FROM swr.cn-south-1.myhuaweicloud.com/recovery-uat/nginx:1.21.4
COPY --from=builder /app/dist /usr/share/nginx/html
COPY ops-frontend/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
