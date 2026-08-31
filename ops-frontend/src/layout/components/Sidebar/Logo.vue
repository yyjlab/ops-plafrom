<template>
  <div class="sidebar-logo-container" :class="{'collapse':collapse}">
    <transition name="sidebarLogoFade">
      <router-link v-if="collapse" key="collapse" class="sidebar-logo-link" to="/">
        <span class="brand-mark"><svg-icon icon-class="devops" /></span>
      </router-link>
      <router-link v-else key="expand" class="sidebar-logo-link" to="/">
        <span class="brand-mark"><svg-icon icon-class="devops" /></span><h1 class="sidebar-title">{{ title }}</h1>
      </router-link>
    </transition>
  </div>
</template>

<script>
export default {
  name: 'SidebarLogo',
  props: {
    collapse: {
      type: Boolean,
      required: true
    }
  },
  data() {
    return {
      title: '运维平台'
    }
  }
}
</script>

<style lang="scss" scoped>
.sidebarLogoFade-enter-active {
  transition: opacity 1.5s;
}

.sidebarLogoFade-enter,
.sidebarLogoFade-leave-to {
  opacity: 0;
}

.sidebar-logo-container {
  position: relative;
  width: 100%;
  height: 76px;
  line-height: 76px;
  background: #fff;
  text-align: left;
  border-bottom: 1px solid #e7ebf3;
  overflow: hidden;

  & .sidebar-logo-link {
    height: 100%;
    width: 100%;

    & .sidebar-title {
      display: inline-block;
      margin: 0;
      color: #1f2a44;
      font-weight: 600;
      line-height: 76px;
      font-size: 18px;
      font-family: Avenir, Helvetica Neue, Arial, Helvetica, sans-serif;
      vertical-align: middle;
    }
  }

  &.collapse {
    .sidebar-title { display: none; }
  }
}
.brand-mark { display: inline-flex; width: 30px; height: 30px; margin: 0 12px 0 20px; align-items: center; justify-content: center; border-radius: 6px; background: #246bfe; color: #fff; vertical-align: middle; }
.brand-mark .svg-icon { width: 18px; height: 18px; }
</style>
