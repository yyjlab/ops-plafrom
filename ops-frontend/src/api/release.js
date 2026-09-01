import request from '@/utils/request'

export const getPreReleaseDefaults = () => request({ url: '/api/v1/pre-releases/defaults', method: 'get' })
export const getPreReleases = params => request({ url: '/api/v1/pre-releases', method: 'get', params })
export const getPreRelease = id => request({ url: `/api/v1/pre-releases/${id}`, method: 'get' })
export const refreshPreReleaseJenkinsStatus = id => request({ url: `/api/v1/pre-releases/${id}/refresh-jenkins-status`, method: 'post' })
export const createPreRelease = data => request({ url: '/api/v1/pre-releases', method: 'post', data })
export const getProdReleaseDefaults = () => request({ url: '/api/v1/prod-releases/defaults', method: 'get' })
export const getProdReleases = params => request({ url: '/api/v1/prod-releases', method: 'get', params })
export const getProdRelease = id => request({ url: `/api/v1/prod-releases/${id}`, method: 'get' })
export const refreshProdReleaseJenkinsStatus = id => request({ url: `/api/v1/prod-releases/${id}/refresh-jenkins-status`, method: 'post' })
export const createProdRelease = data => request({ url: '/api/v1/prod-releases', method: 'post', data })
export const getReleaseDashboard = params => request({ url: '/api/v1/release-dashboard', method: 'get', params })
export const getBackendServiceStatus = params => request({ url: '/api/v1/backend-service-status', method: 'get', params })
