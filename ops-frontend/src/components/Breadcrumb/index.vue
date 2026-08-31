<template>
  <el-breadcrumb class="app-breadcrumb" separator="/">
    <el-breadcrumb-item v-for="(item, index) in levelList" :key="item.path">
      <span v-if="index === levelList.length - 1" class="current">{{ item.meta.title }}</span>
      <a v-else @click.prevent="$router.push(item.redirect || item.path)">{{ item.meta.title }}</a>
    </el-breadcrumb-item>
  </el-breadcrumb>
</template>
<script>
export default { data() { return { levelList: [] } }, watch: { $route: { handler() { this.levelList = this.$route.matched.filter(item => item.meta && item.meta.title) }, immediate: true }}}
</script>
<style lang="scss" scoped>
.app-breadcrumb.el-breadcrumb { display: inline-block; margin-left: 10px; font-size: 14px; line-height: 56px; }
.current { color: #8590a6; }
</style>
