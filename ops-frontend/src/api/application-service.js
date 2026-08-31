import request from '@/utils/request'

export const getApplicationServices = params => request({ url: '/api/v1/application-services', method: 'get', params })
export const getApplicationServiceGroups = () => request({ url: '/api/v1/application-service-groups', method: 'get' })
export const createApplicationService = data => request({ url: '/api/v1/application-services', method: 'post', data })
export const updateApplicationService = (id, data) => request({ url: `/api/v1/application-services/${id}`, method: 'put', data })
export const deleteApplicationService = id => request({ url: `/api/v1/application-services/${id}`, method: 'delete' })
