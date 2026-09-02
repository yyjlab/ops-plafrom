import request from '@/utils/request'

export const getMQPublishDefaults = () => request({ url: '/api/v1/mq-publish/defaults', method: 'get' })
export const previewMQPublish = data => request({ url: '/api/v1/mq-publish/preview', method: 'post', data })
export const createMQPublish = data => request({ url: '/api/v1/mq-publish', method: 'post', data })
export const getMQPublishBatches = params => request({ url: '/api/v1/mq-publish', method: 'get', params })
export const getMQPublishBatch = id => request({ url: `/api/v1/mq-publish/${id}`, method: 'get' })
export const stopMQPublish = id => request({ url: `/api/v1/mq-publish/${id}/stop`, method: 'post' })
