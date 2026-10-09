import { getProfile, login, logout } from '@/api/user'
import { getToken, removeToken, setToken } from '@/utils/auth'
import { resetRouter } from '@/router'

const state = { token: getToken(), name: '', nickname: '', avatar: '', roles: [], uid: 0 }

const mutations = {
  SET_TOKEN: (state, token) => { state.token = token },
  SET_NAME: (state, value) => { state.name = value },
  SET_NICKNAME: (state, value) => { state.nickname = value },
  SET_ROLES: (state, value) => { state.roles = value },
  SET_UID: (state, value) => { state.uid = value }
}

const actions = {
  login({ commit }, credentials) {
    return login({ username: credentials.userName, password: credentials.psw }).then(response => {
      commit('SET_TOKEN', response.data.token)
      setToken(response.data.token)
    })
  },
  loginWithToken({ commit }, token) {
    commit('SET_TOKEN', token)
    setToken(token)
    return Promise.resolve()
  },
  getInfo({ commit }) {
    return getProfile().then(response => {
      const data = response.data
      commit('SET_NAME', data.username)
      commit('SET_NICKNAME', data.display_name)
      commit('SET_ROLES', data.roles)
      commit('SET_UID', data.id)
      return data
    })
  },
  logout({ commit }) {
    return logout().catch(() => {}).then(() => {
      commit('SET_ROLES', [])
      removeToken()
      resetRouter()
    })
  },
  resetToken({ commit }) {
    commit('SET_TOKEN', '')
    commit('SET_ROLES', [])
    removeToken()
    return Promise.resolve()
  }
}

export default { namespaced: true, state, mutations, actions }
