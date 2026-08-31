# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

运维平台 monorepo，FastAPI 后端 + Vue 2 前端，支持本地/生产双环境，Docker 一键部署。

```
devops/
├── ops-backend/          # FastAPI 后端（Python 3.11）
├── ops-frontend/         # Vue 2 前端
├── docker-compose.yml        # 生产部署（外部 MySQL）
└── docker-compose.dev.yml    # 本地开发（含 MySQL）
```

---

## 本地开发

### 一键启动（Docker，推荐）

```bash
# 启动全栈（MySQL + FastAPI + Vue dev server）
docker-compose -f docker-compose.dev.yml up --build

# 访问
# 前端: http://localhost:9090
# 后端 Swagger: http://localhost:9091/docs
# 默认账号: admin / admin123
```

### 手动启动

**后端：**
```bash
cd ops-backend
pip install -r requirements.txt
APP_ENV=dev uvicorn app.main:app --reload --port 9091
```
首次启动自动建表并写入种子数据（admin 账号 + 4 个初始角色）。

**前端：**
```bash
cd ops-frontend
npm install
npm run dev        # http://localhost:9090，代理 /dev-api → 127.0.0.1:9091
```

---

## 生产部署

```bash
# 1. 复制并填写生产环境配置
cp ops-backend/.env.prod.example ops-backend/.env.prod
# 编辑 .env.prod，填入真实 DB 地址、密码、SECRET_KEY

# 2. 构建并启动
docker-compose up --build -d
```

Nginx 监听 `:80`，将 `/prod-api/` 请求代理到 backend 服务并剥离前缀。

---

## Backend（ops-backend）

### 环境配置

通过 `APP_ENV` 环境变量选择配置文件：
- `APP_ENV=dev` → 加载 `.env.dev`
- `APP_ENV=prod` → 加载 `.env.prod`

主要配置项（见 [app/core/config.py](ops-backend/app/core/config.py)）：

| 变量 | 说明 |
|------|------|
| `DB_HOST/PORT/USER/PASSWORD/NAME` | 核心库（用户/角色/任务） |
| `OPS_DB_*` | 运维资源库（CVM 数据，可选，留空则禁用 `/resource/*` 接口） |
| `SECRET_KEY` | JWT 签名密钥，生产必须替换 |
| `K8S_KUBECONFIG_TEST/PRE/PROD` | K8s kubeconfig 路径 |

### 架构

```
app/
├── main.py          # FastAPI app、lifespan（DB 初始化 + APScheduler 启停）
├── core/
│   ├── config.py    # pydantic-settings，按 APP_ENV 加载 .env
│   ├── security.py  # JWT（python-jose）、SHA256 密码哈希
│   └── deps.py      # FastAPI 依赖：get_db、get_current_user、require_admin
├── db/
│   ├── session.py   # SQLAlchemy 2.0 同步引擎 + SessionLocal
│   └── init_db.py   # create_all() + 种子数据（角色/admin 用户）
├── models/
│   ├── user.py      # User、Role、user_role（多对多）
│   └── task.py      # ScheduledTask、TaskLog
├── schemas/
│   └── common.py    # ApiResponse[T]（code/msg/data 统一格式）
├── api/             # FastAPI 路由（路径与前端 API 调用完全对应）
│   ├── auth.py      # /auth/login|logout|user_info
│   ├── users.py     # /user/*（CRUD + 状态/角色/密码）
│   ├── roles.py     # /user/role/*（CRUD + 分配用户）
│   ├── k8s.py       # /k8s/pod_status
│   ├── resource.py  # /resource/cvm_resource/* 和 /resource/cvm_idle_resource/*
│   ├── task.py      # /task/* + /task/{id}/logs
│   └── appops.py    # /appops/dockercheck|versioncheck|nginxwebcheck
└── services/
    ├── k8s_service.py      # kubernetes Python 客户端封装
    ├── resource_service.py # 直连 ops DB（SQLAlchemy Core + text()）
    ├── task_service.py     # APScheduler 单例，add_job/remove_job
    └── appops_service.py   # paramiko SSH 封装（需按实际基础设施实现）
```

### 认证流程

- 登录返回 JWT token，前端存 cookie，每次请求携带 `X-Token` header
- `get_current_user` 依赖解码 token，查 DB 验证用户有效性
- `require_admin` 在 `get_current_user` 基础上检查 roles 含 "admin"

### 密码

SHA256 哈希（与原 Flask 版兼容），在 [app/core/security.py](ops-backend/app/core/security.py) 封装。

### 任务调度

APScheduler BackgroundScheduler，在 lifespan 启动/停止。路由层通过 `task_service.add_job(task)` / `remove_job(id)` 动态增删任务。执行结果写入 `scheduled_task_log` 表。

---

## Frontend（ops-frontend）

### 常用命令

```bash
npm run dev            # 开发服务器 :9090
npm run build:prod     # 生产构建 → dist/
npm run lint           # ESLint 检查
npm run lint -- --fix  # 自动修复
npm run test:unit      # Jest 单元测试
npx jest tests/unit/path/to/spec.js   # 单个测试文件
```

### 架构关键点

- `src/api/` — Axios API 模块（一个文件对应一个后端域）
- `src/router/index.js` — `constantRoutes`（无需登录）+ `asyncRoutes`（按角色过滤）
- `src/store/modules/permission.js` — 根据用户角色过滤 `asyncRoutes`
- `src/utils/request.js` — 全局 axios 实例，注入 `X-Token` header，检查响应 `code == "0000"`
- `src/permission.js` — 路由守卫，无 token 跳登录，有 token 但无角色则拉取用户信息

### 角色权限矩阵

| 角色 | 首页 | 容器 | 资源 | 任务 | 应用运维 | 系统管理 |
|------|:----:|:----:|:----:|:----:|:--------:|:--------:|
| admin | ✓ | | | ✓ | | ✓ |
| ops | ✓ | ✓ | ✓ | ✓ | ✓ | |
| dev | ✓ | ✓ | ✓ | | | |
| guest | ✓ | | | | | |

### 环境变量

- `.env.development`：`VUE_APP_BASE_API=dev-api`（经 vue.config.js proxy 转发到 `:9091`）
- `.env.production`：`VUE_APP_BASE_API=/prod-api`（经 nginx 代理到 backend 服务）

---

## 扩展指南

**新增 API 接口：**
1. 在 `ops-backend/app/schemas/` 添加 Pydantic 模型
2. 在 `ops-backend/app/api/` 对应路由文件添加路由（或新建文件并在 `main.py` 注册）
3. 在 `ops-frontend/src/api/` 对应文件添加调用

**实现 appops SSH 功能：**
在 [ops-backend/app/services/appops_service.py](ops-backend/app/services/appops_service.py) 中填充 `docker_check`、`version_check`、`nginx_web_check` 方法，使用 `self._ssh_run()` 连接实际主机。

**配置 ops DB（CVM 资源）：**
在 `.env.dev` 或 `.env.prod` 中填写 `OPS_DB_*` 变量，`/resource/*` 接口将自动启用。
