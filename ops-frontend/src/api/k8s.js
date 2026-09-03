import request from '@/utils/request'

export const getPods = (environment, params) => request({ url: `/api/v1/containers/${environment}/pods`, method: 'get', params })

export const getPodLogs = (environment, podName, params) => request({
  url: `/api/v1/containers/${environment}/pods/${encodeURIComponent(podName)}/logs`,
  method: 'get',
  params,
  timeout: 35000
})
