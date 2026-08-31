import request from '@/utils/request'

export const getServers = params => request({ url: '/api/v1/resources/servers', method: 'get', params })
export const syncServers = () => request({ url: '/api/v1/resources/servers/sync', method: 'post' })
export const getIdleServers = params => request({ url: '/api/v1/resources/idle-servers', method: 'get', params })
export const getMissingIdleMetrics = () => request({ url: '/api/v1/resources/idle-servers/missing-metrics', method: 'get' })
export const confirmIdleServer = id => request({ url: `/api/v1/resources/idle-servers/${id}/confirm`, method: 'post' })
export const syncIdleServers = () => request({ url: '/api/v1/resources/idle-servers/sync', method: 'post' })
