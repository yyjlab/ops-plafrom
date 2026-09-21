import request from '@/utils/request'

export const getSlowQueryOverview = params => request({ url: '/api/v1/database/slow-queries/overview', method: 'get', params })
export const getSlowQueryTrend = params => request({ url: '/api/v1/database/slow-queries/trend', method: 'get', params })
export const getSlowQueryGovernanceSummary = params => request({ url: '/api/v1/database/slow-queries/governance-summary', method: 'get', params })
export const getSlowQueryFilters = () => request({ url: '/api/v1/database/slow-queries/filters', method: 'get' })
export const getSlowQueryWeeklyReportConfig = () => request({ url: '/api/v1/database/slow-queries/weekly-report-config', method: 'get' })
export const updateSlowQueryWeeklyReportConfig = data => request({ url: '/api/v1/database/slow-queries/weekly-report-config', method: 'put', data })
export const refreshSlowQueryProjectGroups = () => request({ url: '/api/v1/database/slow-queries/project-group-refresh', method: 'post' })
export const getSlowQueries = params => request({ url: '/api/v1/database/slow-queries', method: 'get', params })
export const getSlowQueryDetail = (id, params) => request({ url: `/api/v1/database/slow-queries/${id}`, method: 'get', params })
export const updateSlowQueryGovernance = (id, data) => request({ url: `/api/v1/database/slow-queries/${id}/governance`, method: 'patch', data })
export const getSlowQuerySyncRuns = params => request({ url: '/api/v1/database/slow-queries/sync-runs', method: 'get', params })
export const startSlowQuerySync = data => request({ url: '/api/v1/database/slow-queries/sync-runs', method: 'post', data })
export const createSlowQueryExportRun = data => request({ url: '/api/v1/database/slow-queries/export-runs', method: 'post', data })
export const getSlowQueryExportRuns = params => request({ url: '/api/v1/database/slow-queries/export-runs', method: 'get', params })
export const downloadSlowQueryExportRun = id => request({
  url: `/api/v1/database/slow-queries/export-runs/${id}/download`,
  method: 'get',
  responseType: 'blob',
  rawResponse: true
})
