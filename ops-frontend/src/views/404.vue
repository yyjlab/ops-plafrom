<template><div class="not-found"><h1>404</h1><p>页面不存在或没有访问权限。</p><el-button type="primary" @click="$router.push('/containers/test')">返回容器模块</el-button></div></template>
<script>export default { name: 'Page404' }</script>
<style scoped>.not-found { display: flex; min-height: 100vh; align-items: center; justify-content: center; flex-direction: column; color: #4e5b73; background: #f5f7fb; }.not-found h1 { margin: 0; color: #246bfe; font-size: 64px; }.not-found p { margin: 12px 0 24px; }</style>
