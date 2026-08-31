import Vue from 'vue'

import 'normalize.css/normalize.css' // A modern alternative to CSS resets

import ElementUI from 'element-ui'
import 'element-ui/lib/theme-chalk/index.css'
// import locale from 'element-ui/lib/locale/lang/en' // lang i18n

import '@/styles/index.scss' // global css

import App from './App'
import store from './store'
import router from './router'

import '@/icons' // icon
import '@/permission' // permission control
// 整体加载
import * as filters from './filters' // global filters
// import WebOfficeSDK from '@/assets/js/web-office-sdk-solution-v1.1.20.es.js'
// wps
/**
 * If you don't want to use mock-server
 * you want to use MockJs for mock api
 * you can execute: mockXHR()
 *
 * Currently MockJs will be used in the production environment,
 * please remove it before going online ! ! !
 */
// if (process.env.NODE_ENV === 'production') {
//   const { mockXHR } = require('../mock')
//   mockXHR()
// }

// set ElementUI lang to EN
// Vue.use(ElementUI, { locale })
// 如果想要中文版 element-ui，按如下方式声明
// Vue.use(ElementUI)
Vue.use(ElementUI, {
  size: 'medium'
})
// Vue.prototype.wps = WebOfficeSDK
Vue.use(require('vue-moment'))

// register global utility filters
Object.keys(filters).forEach(key => {
  Vue.filter(key, filters[key])
})

// register remote-script
// Vue.component('remote-script', {
//   props: {
//     src: {
//       type: String,
//       required: true
//     }
//   },
//   render: function(createElement) {
//     var self = this
//     return createElement('script', {
//       attrs: {
//         type: 'text/javascript',
//         src: this.src
//       },
//       on: {
//         load: function(event) {
//           self.$emit('load', event)
//         },
//         error: function(event) {
//           self.$emit('error', event)
//         },
//         readystatechange: function(event) {
//           if (this.readyState === 'complete') {
//             self.$emit('load', event)
//           }
//         }
//       }
//     })
//   }
// })

Vue.config.productionTip = false

new Vue({
  el: '#app',
  router,
  store,
  render: h => h(App)
})
