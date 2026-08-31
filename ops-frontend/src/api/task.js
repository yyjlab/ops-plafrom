import request from '@/utils/request'

export const getTasks = params => request({ url: '/api/v1/tasks', method: 'get', params })
export const createTask = data => request({ url: '/api/v1/tasks', method: 'post', data })
export const updateTask = (id, data) => request({ url: `/api/v1/tasks/${id}`, method: 'put', data })
export const deleteTask = id => request({ url: `/api/v1/tasks/${id}`, method: 'delete' })
export const runTask = id => request({ url: `/api/v1/tasks/${id}/run`, method: 'post' })
export const getTaskLogs = params => request({ url: '/api/v1/tasks/logs', method: 'get', params })
