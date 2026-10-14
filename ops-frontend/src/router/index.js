import Vue from 'vue'
import Router from 'vue-router'
import Layout from '@/layout'

Vue.use(Router)

export const constantRoutes = [
  { path: '/login', component: () => import('@/views/login/index'), hidden: true },
  { path: '/404', component: () => import('@/views/404'), hidden: true }
]

const adminOnly = ['system_admin']
const allUsers = ['system_admin', 'normal_user']

export const asyncRoutes = [
  {
    path: '/', component: Layout, redirect: '/application-services/release-dashboard', hidden: true, meta: { roles: allUsers }
  },
  {
    path: '/application-services', component: Layout, name: 'ApplicationServices', redirect: '/application-services/services', alwaysShow: true,
    meta: { title: '应用', icon: 'application', roles: allUsers }, children: [
      { path: 'services', name: 'ApplicationServiceList', component: () => import('@/views/applications/ApplicationServices'), meta: { title: '应用服务', icon: 'application', roles: allUsers }},
      { path: 'release-dashboard', name: 'ReleaseDashboard', component: () => import('@/views/applications/ReleaseDashboard'), meta: { title: '发布看板', icon: 'dashboard', roles: allUsers }}
    ]
  },
  {
    path: '/containers', component: Layout, name: 'Containers', redirect: '/containers/test', alwaysShow: true,
    meta: { title: '容器', icon: 'docker', roles: allUsers }, children: [
      { path: 'test', name: 'ContainerTestMenu', component: () => import('@/views/containers/TestPods'), meta: { title: '测试环境', icon: 'test-system', roles: allUsers }},
      { path: 'pre', name: 'ContainerPre', component: () => import('@/views/containers/PrePods'), meta: { title: '预发环境', icon: 'network', roles: allUsers }},
      { path: 'prod', name: 'ContainerProd', component: () => import('@/views/containers/ProdPods'), meta: { title: '生产环境', icon: 'desktop', roles: allUsers }},
      { path: 'workloads', name: 'WorkloadManagement', component: () => import('@/views/containers/WorkloadManagement'), meta: { title: '生产工作负载管理', icon: 'manage', roles: adminOnly }}
    ]
  },
  {
    path: '/resources', component: Layout, name: 'Resources', redirect: '/resources/servers', alwaysShow: true,
    meta: { title: '资源', icon: 'resource', roles: adminOnly }, children: [
      { path: 'servers', name: 'ServerList', component: () => import('@/views/resources/ServerList'), meta: { title: '云服务器', icon: 'desktop', roles: adminOnly }},
      { path: 'idle', name: 'IdleServers', component: () => import('@/views/resources/IdleServers'), meta: { title: '闲置主机发现', icon: 'flaw', roles: adminOnly }}
    ]
  },
  {
    path: '/database', component: Layout, name: 'Database', redirect: '/database/slow-queries', alwaysShow: true,
    meta: { title: '数据库', icon: 'database', roles: allUsers }, children: [
      { path: 'slow-queries', name: 'SlowQueries', component: () => import('@/views/database/SlowQuery'), meta: { title: '慢 SQL 治理', icon: 'mysql', roles: allUsers }}
    ]
  },
  {
    path: '/tasks', component: Layout, name: 'Tasks', redirect: '/tasks/manage', alwaysShow: true,
    meta: { title: '任务计划', icon: 'event', roles: adminOnly }, children: [
      { path: 'manage', name: 'TaskManage', component: () => import('@/views/tasks/TaskManage'), meta: { title: '任务管理', icon: 'manage', roles: adminOnly }},
      { path: 'logs', name: 'TaskLogs', component: () => import('@/views/tasks/TaskLogs'), meta: { title: '任务日志', icon: 'report', roles: adminOnly }}
    ]
  },
  {
    path: '/applications', component: Layout, name: 'Applications', redirect: '/applications/pre', alwaysShow: true,
    meta: { title: '应用发布', icon: 'release', roles: adminOnly }, children: [
      { path: 'pre', name: 'PreDeployments', component: () => import('@/views/applications/PreDeployments'), meta: { title: '预发环境', icon: 'release', roles: adminOnly }},
      { path: 'prod', name: 'ProdDeployments', component: () => import('@/views/applications/ProdDeployments'), meta: { title: '生产环境', icon: 'release', roles: adminOnly }},
      { path: 'backend-status', name: 'BackendServiceStatus', component: () => import('@/views/applications/BackendServiceStatus'), meta: { title: '后端发布状态', icon: 'docker', roles: adminOnly }}
    ]
  },
  {
    path: '/tools', component: Layout, name: 'ApplicationTools', redirect: '/tools/mq-publish', alwaysShow: true,
    meta: { title: '应用工具', icon: 'tool', roles: adminOnly }, children: [
      { path: 'mq-publish', name: 'MQPublish', component: () => import('@/views/tools/MQPublish'), meta: { title: 'MQ 消息批量投递', icon: 'mq', roles: adminOnly }}
    ]
  },
  {
    path: '/system', component: Layout, name: 'System', redirect: '/system/users', alwaysShow: true,
    meta: { title: '系统管理', icon: 'manage', roles: adminOnly }, children: [
      { path: 'config', name: 'SystemConfig', component: () => import('@/views/system/SystemConfig'), meta: { title: '系统配置', icon: 'manage', roles: adminOnly }},
      { path: 'users', name: 'SystemUsers', component: () => import('@/views/system/Users'), meta: { title: '用户管理', icon: 'user', roles: adminOnly }},
      { path: 'roles', name: 'SystemRoles', component: () => import('@/views/system/Roles'), meta: { title: '角色管理', icon: 'tree', roles: adminOnly }},
      { path: 'operation-logs', name: 'OperationLogs', component: () => import('@/views/system/OperationLogs'), meta: { title: '操作日志', icon: 'report', roles: adminOnly }}
    ]
  },
  { path: '*', redirect: '/404', hidden: true }
]

const createRouter = () => new Router({ mode: 'history', scrollBehavior: () => ({ y: 0 }), routes: constantRoutes })
const router = createRouter()

export function resetRouter() {
  const newRouter = createRouter()
  router.matcher = newRouter.matcher
}

export default router
