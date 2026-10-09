<template>
  <div class="login-container">
    <div class="login-background" aria-hidden="true" />
    <main class="login-layout">
      <section class="brand-panel" aria-label="运维平台介绍">
        <div class="brand-name">
          <span class="brand-mark"><i class="el-icon-s-operation" /></span>
          <span>运维平台</span>
        </div>

        <p class="brand-eyebrow">DEVOPS CONTROL CENTER</p>
        <p class="brand-description">面向开发与运维团队的协作平台，覆盖日常交付、资源管理、问题治理与常用工具。</p>

        <div class="capability-list">
          <div class="capability-item">
            <i class="el-icon-connection" />
            <div><strong>应用发布与变更</strong><span>开发与运维共用的标准化交付入口</span></div>
          </div>
          <div class="capability-item">
            <i class="el-icon-data-analysis" />
            <div><strong>资源观测与治理</strong><span>持续掌握服务、数据库与运行状态</span></div>
          </div>
          <div class="capability-item">
            <i class="el-icon-circle-check" />
            <div><strong>研发运维协同</strong><span>让日常操作有记录、有跟进、有闭环</span></div>
          </div>
        </div>

        <div class="brand-footer"><span class="status-dot" />受控访问环境</div>
      </section>

      <section class="login-panel" aria-label="平台登录">
        <div class="login-panel-header">
          <p>WELCOME BACK</p>
          <h2>欢迎登录</h2>
          <span>{{ loginMode === 'password' ? '使用平台账号继续工作' : '请用钉钉扫码登录，登录后自动关联你的钉钉身份。' }}</span>
        </div>

        <div class="login-mode-tabs" role="tablist" aria-label="登录方式">
          <button :class="{ active: loginMode === 'password' }" type="button" role="tab" :aria-selected="loginMode === 'password'" @click="switchLoginMode('password')"><i class="el-icon-user" />平台账号</button>
          <button :class="{ active: loginMode === 'dingtalk' }" type="button" role="tab" :aria-selected="loginMode === 'dingtalk'" @click="switchLoginMode('dingtalk')"><i class="el-icon-mobile-phone" />钉钉扫码</button>
        </div>

        <el-form v-if="loginMode === 'password'" ref="loginForm" :model="loginForm" :rules="loginRules" class="login-form" auto-complete="on" label-position="top">
          <el-form-item label="账号" prop="userName">
            <el-input ref="userName" v-model.trim="loginForm.userName" prefix-icon="el-icon-user" placeholder="请输入用户账号" name="userName" type="text" tabindex="1" autocomplete="username" />
          </el-form-item>

          <el-form-item label="密码" prop="psw">
            <el-input :key="passwordType" ref="psw" v-model.trim="loginForm.psw" :type="passwordType" prefix-icon="el-icon-lock" placeholder="请输入用户密码" name="psw" tabindex="2" autocomplete="current-password" @keyup.enter.native="handleLogin">
              <i slot="suffix" :class="passwordType === 'password' ? 'el-icon-view' : 'el-icon-close'" class="password-toggle" @click="showPwd" />
            </el-input>
          </el-form-item>

          <el-button :loading="loading" type="primary" class="login-submit" @click.native.prevent="handleLogin">登录<i class="el-icon-right" /></el-button>
        </el-form>

        <div v-else class="dingtalk-pane">
          <div class="dingtalk-icon"><i class="el-icon-mobile-phone" /></div>
          <strong>钉钉扫码登录</strong>
          <p>点击后会跳到钉钉授权页；授权完成后自动回到本页。</p>
          <el-button :loading="dingtalkLoading" type="primary" class="login-submit dingtalk-submit" @click="startDingTalkLogin">钉钉扫码登录<i class="el-icon-right" /></el-button>
          <p class="dingtalk-help">若提示无权限，请联系管理员确认钉钉应用可见范围。</p>
        </div>
      </section>
    </main>
  </div>
</template>

<script>
export default {
  name: 'Login',
  data() {
    const validatePassword = (rule, value, callback) => {
      if (value.length < 6) {
        callback(new Error('密码长度不能小于6'))
      } else {
        callback()
      }
    }
    return {
      loginForm: {
        userName: '',
        psw: ''
      },
      loginRules: {
        userName: [{ required: true, message: '请输入用户账号', trigger: 'blur' }],
        psw: [{ required: true, trigger: 'blur', validator: validatePassword }]
      },
      loading: false,
      dingtalkLoading: false,
      loginMode: 'password',
      passwordType: 'password',
      redirect: undefined
    }
  },
  watch: {
    $route: {
      handler: function(route) {
        this.redirect = route.query?.redirect
      },
      immediate: true
    }
  },
  mounted() {
    const { dingtalk_token: token, dingtalk_error: error } = this.$route.query
    if (token) {
      this.$store.dispatch('user/loginWithToken', token).then(() => {
        this.$router.replace({ path: this.redirect || '/' })
      })
      return
    }
    const dingtalkErrors = {
      not_configured: '钉钉登录尚未配置',
      invalid_state: '钉钉登录已失效，请重新扫码',
      invalid_code: '钉钉授权码已过期或已使用，请重新扫码',
      client_credentials_invalid: '钉钉应用凭据校验失败，请联系管理员检查 Client ID 或 Client Secret',
      token_exchange_failed: '钉钉授权码兑换失败，请重新扫码；持续失败请联系管理员检查应用配置',
      profile_failed: '无法读取钉钉身份信息，请联系管理员检查应用权限和成员可见范围',
      missing_identity: '未获取到钉钉身份信息，请联系管理员检查应用权限',
      authorize_failed: '钉钉授权失败，请稍后重试',
      disabled: '账号已被禁用，请联系系统管理员'
    }
    if (error && dingtalkErrors[error]) {
      this.loginMode = 'dingtalk'
      this.$message.error(dingtalkErrors[error])
    }
    if (this.loginMode === 'password') this.$nextTick(() => this.$refs.userName.focus())
  },
  methods: {
    switchLoginMode(mode) {
      this.loginMode = mode
      if (mode === 'password') this.$nextTick(() => this.$refs.userName && this.$refs.userName.focus())
    },
    showPwd() {
      this.passwordType = this.passwordType === 'password' ? '' : 'password'
      this.$nextTick(() => {
        this.$refs.psw.focus()
      })
    },
    startDingTalkLogin() {
      this.dingtalkLoading = true
      const redirect = encodeURIComponent(this.redirect || '/')
      window.location.assign(`${process.env.VUE_APP_BASE_API}/api/v1/auth/dingtalk/authorize?redirect=${redirect}`)
    },
    handleLogin() {
      this.$refs.loginForm.validate(valid => {
        if (valid) {
          this.loading = true
          const tempData = { ...this.loginForm }
          this.$store.dispatch('user/login', tempData).then(() => {
            this.$router.push({ path: this.redirect || '/' })
            this.loading = false
          }).catch(() => {
            this.loading = false
          })
        } else {
          return false
        }
      })
    }
  }
}
</script>

<style lang="scss">
$login-input-text: #1d3a58;
$login-input-muted: #7d92a8;

@supports (-webkit-mask: none) {
  .login-container .el-input input {
    color: $login-input-text;
  }
}

.login-container {
  .el-form-item {
    margin-bottom: 24px;
  }

  .el-form-item__label {
    color: #314d6a;
    font-size: 14px;
    font-weight: 500;
    line-height: 22px;
    padding-bottom: 8px;
  }

  .el-input__inner {
    height: 48px;
    background: #ffffff;
    border: 1px solid #d5e1ec;
    border-radius: 6px;
    color: $login-input-text;
    caret-color: #216cc5;
    letter-spacing: 0;
  }

  .el-input__inner:focus {
    border-color: #3d8df1;
    box-shadow: 0 0 0 2px rgba(61, 141, 241, 0.12);
  }

  .el-input__prefix,
  .el-input__suffix {
    color: $login-input-muted;
  }

  .el-input__inner::placeholder {
    color: #9aaabe;
  }

  .el-input__inner:-webkit-autofill,
  .el-input__inner:-webkit-autofill:hover,
  .el-input__inner:-webkit-autofill:focus {
    -webkit-box-shadow: 0 0 0 1000px #ffffff inset !important;
    -webkit-text-fill-color: $login-input-text !important;
  }
}
</style>

<style lang="scss" scoped>
.login-container {
  position: relative;
  display: flex;
  min-height: 100%;
  width: 100%;
  overflow: hidden;
  background: #f1f7fa;
  color: #173957;
}

.login-background {
  position: absolute;
  inset: 0;
  background-color: #f1f7fa;
  background-image: url('~@/assets/images/login-devops-network.png');
  background-position: center;
  background-repeat: no-repeat;
  background-size: cover;
}

.login-container::before {
  position: absolute;
  z-index: 1;
  inset: 0;
  background: rgba(255, 255, 255, 0.14);
  content: '';
}

.login-layout {
  position: relative;
  z-index: 2;
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(360px, 440px);
  gap: 100px;
  align-items: center;
  width: min(1180px, calc(100% - 96px));
  min-height: 100vh;
  margin: 0 auto;
}

.brand-panel {
  max-width: 560px;
  padding: 48px 0;
}

.brand-name {
  display: flex;
  align-items: center;
  gap: 12px;
  color: #173957;
  font-size: 20px;
  font-weight: 600;
}

.brand-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border: 1px solid #2f8ee7;
  border-radius: 8px;
  background: #2d8ee8;
  color: #ffffff;
  font-size: 21px;
}

.brand-eyebrow {
  margin: 76px 0 12px;
  color: #397fc1;
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0;
}

.brand-description {
  max-width: 510px;
  margin: 0 0 44px;
  color: #617994;
  font-size: 16px;
  line-height: 1.8;
}

.capability-list {
  display: grid;
  gap: 20px;
}

.capability-item {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr);
  gap: 14px;
  align-items: center;
}

.capability-item > i {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border: 1px solid #cde1ed;
  border-radius: 7px;
  background: rgba(255, 255, 255, 0.72);
  color: #2089bf;
  font-size: 17px;
}

.capability-item div {
  display: grid;
  gap: 4px;
}

.capability-item strong {
  color: #1d466c;
  font-size: 15px;
  font-weight: 600;
}

.capability-item span {
  color: #69819b;
  font-size: 14px;
  line-height: 1.45;
}

.brand-footer {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 60px;
  color: #7890a9;
  font-size: 13px;
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #42d392;
  box-shadow: 0 0 8px rgba(66, 211, 146, 0.45);
}

.login-panel {
  padding: 42px 40px 32px;
  border: 1px solid #dfeaf3;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.96);
  box-shadow: 0 16px 40px rgba(43, 88, 126, 0.14);
  backdrop-filter: blur(6px);
}

.login-panel-header {
  margin-bottom: 32px;
}

.login-panel-header p {
  margin: 0 0 12px;
  color: #397fc1;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0;
}

.login-panel-header h2 {
  margin: 0 0 10px;
  color: #173957;
  font-size: 28px;
  font-weight: 600;
  line-height: 1.3;
}

.login-panel-header span {
  color: #758aa2;
  font-size: 14px;
}

.login-submit {
  width: 100%;
  height: 48px;
  margin-top: 4px;
  border: 0;
  border-radius: 6px;
  background: #2f80ed;
  font-size: 15px;
  font-weight: 600;
}

.login-submit:hover,
.login-submit:focus {
  background: #3b8cf4;
}

.login-submit i {
  margin-left: 8px;
}

.login-mode-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px;
  margin: 0 0 30px;
  padding: 5px;
  border-radius: 8px;
  background: #f0f4f8;
}

.login-mode-tabs button {
  height: 42px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #627991;
  cursor: pointer;
  font-size: 14px;
  transition: background 0.2s ease, box-shadow 0.2s ease, color 0.2s ease;
}

.login-mode-tabs button i {
  margin-right: 7px;
  color: #5f89b4;
  font-size: 16px;
}

.login-mode-tabs button.active {
  background: #ffffff;
  box-shadow: 0 2px 7px rgba(61, 93, 124, 0.15);
  color: #2879c6;
  font-weight: 600;
}

.dingtalk-pane {
  display: flex;
  min-height: 240px;
  flex-direction: column;
  align-items: center;
  padding: 18px 0 0;
  text-align: center;
}

.dingtalk-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 58px;
  height: 58px;
  margin-bottom: 16px;
  border-radius: 12px;
  background: #ebf5ff;
  color: #287fd1;
  font-size: 28px;
}

.dingtalk-pane strong {
  color: #214766;
  font-size: 17px;
  font-weight: 600;
}

.dingtalk-pane > p {
  max-width: 300px;
  margin: 10px 0 24px;
  color: #748aa1;
  font-size: 13px;
  line-height: 1.65;
}

.dingtalk-pane .dingtalk-submit {
  margin-top: auto;
}

.dingtalk-pane .dingtalk-help {
  margin: 16px 0 0;
  color: #94a4b5;
  font-size: 12px;
}

.password-toggle {
  cursor: pointer;
  font-size: 16px;
  line-height: 48px;
}

.login-notice {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  margin: 24px 0 0;
  color: #7b8fa5;
  font-size: 12px;
}

@media (max-width: 960px) {
  .login-layout {
    display: flex;
    justify-content: center;
    width: min(440px, calc(100% - 40px));
  }

  .brand-panel {
    display: none;
  }

  .login-container::before {
    background: rgba(242, 248, 252, 0.4);
  }
}

@media (max-width: 520px) {
  .login-layout {
    width: calc(100% - 28px);
  }

  .login-panel {
    width: 100%;
    padding: 34px 24px 28px;
  }

  .login-panel-header {
    margin-bottom: 28px;
  }

  .login-panel-header h2 {
    font-size: 25px;
  }
}
</style>
