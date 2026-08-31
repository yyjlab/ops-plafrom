import request from '@/utils/request'

export const login = data => request({ url: '/api/v1/auth/login', method: 'post', data })
export const getProfile = () => request({ url: '/api/v1/auth/profile', method: 'get' })
export const logout = () => request({ url: '/api/v1/auth/logout', method: 'post' })
export const getUsers = params => request({ url: '/api/v1/system/users', method: 'get', params })
export const createUser = data => request({ url: '/api/v1/system/users', method: 'post', data })
export const updateUser = (id, data) => request({ url: `/api/v1/system/users/${id}`, method: 'put', data })
export const deleteUser = id => request({ url: `/api/v1/system/users/${id}`, method: 'delete' })
export const changeUserStatus = (id, isActive) => request({ url: `/api/v1/system/users/${id}/status`, method: 'post', params: { is_active: isActive }})
export const resetPassword = (id, password) => request({ url: `/api/v1/system/users/${id}/password`, method: 'post', data: { password }})
export const getRoles = () => request({ url: '/api/v1/system/roles', method: 'get' })
export const getOperationLogs = params => request({ url: '/api/v1/system/operation-logs', method: 'get', params })
