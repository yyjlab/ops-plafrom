import request from '@/utils/request'

export const getPods = (environment, params) => request({ url: `/api/v1/containers/${environment}/pods`, method: 'get', params })

export const getPodLogs = (environment, podName, params) => request({
  url: `/api/v1/containers/${environment}/pods/${encodeURIComponent(podName)}/logs`,
  method: 'get',
  params,
  timeout: 35000
})

export const getWorkloads = () => request({ url: '/api/v1/containers/workloads', method: 'get', timeout: 35000 })

export const getWorkloadOperations = params => request({ url: '/api/v1/containers/workloads/operations', method: 'get', params })

export const restartWorkload = (deploymentName, data) => request({
  url: `/api/v1/containers/workloads/${encodeURIComponent(deploymentName)}/restart`,
  method: 'post',
  data,
  timeout: 35000
})

export const scaleWorkload = (deploymentName, data) => request({
  url: `/api/v1/containers/workloads/${encodeURIComponent(deploymentName)}/scale`,
  method: 'post',
  data,
  timeout: 35000
})
