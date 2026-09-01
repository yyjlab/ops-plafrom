import request from '@/utils/request'

export const getSystemConfig = () => request({ url: '/api/v1/system/config', method: 'get' })
export const updateSystemConfig = data => request({ url: '/api/v1/system/config', method: 'put', data })
