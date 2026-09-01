<template>
  <div class="page-shell">
    <div class="page-heading"><div><h2>系统配置</h2><p>维护平台通知渠道；密码、Webhook 与加签密钥均加密保存</p></div><el-button type="primary" icon="el-icon-check" :loading="saving" @click="save">保存配置</el-button></div>
    <el-form v-loading="loading" :model="form" label-position="top" class="config-form">
      <section class="config-section">
        <div class="section-heading"><h3>邮箱 SMTP</h3><el-switch v-model="form.email.enabled" active-text="启用邮件通知" /></div>
        <div class="config-grid">
          <el-form-item label="SMTP 服务器"><el-input v-model.trim="form.email.host" placeholder="例如 smtp.example.com" /></el-form-item>
          <el-form-item label="端口"><el-input-number v-model="form.email.port" :min="1" :max="65535" controls-position="right" /></el-form-item>
          <el-form-item label="用户名"><el-input v-model.trim="form.email.username" /></el-form-item>
          <el-form-item label="发件人地址"><el-input v-model.trim="form.email.from_email" placeholder="例如 ops@example.com" /></el-form-item>
          <el-form-item label="密码"><el-input v-model="form.email.password" type="password" show-password :placeholder="form.email.password_configured ? '已保存，留空不修改' : '请输入 SMTP 密码'" /><el-checkbox v-if="form.email.password_configured" v-model="form.email.clear_password" class="clear-secret">清空已保存密码</el-checkbox></el-form-item>
          <el-form-item label="连接方式"><el-radio-group v-model="form.email.security_mode"><el-radio-button label="ssl">SSL/TLS</el-radio-button><el-radio-button label="starttls">STARTTLS</el-radio-button><el-radio-button label="plain">不加密</el-radio-button></el-radio-group></el-form-item>
        </div>
      </section>
      <section class="config-section">
        <div class="section-heading"><h3>钉钉机器人</h3><el-switch v-model="form.dingtalk.enabled" active-text="启用钉钉通知" /></div>
        <div class="config-grid dingtalk-grid">
          <el-form-item label="Webhook 地址"><el-input v-model.trim="form.dingtalk.webhook" :placeholder="form.dingtalk.webhook_configured ? '已保存，留空不修改' : 'https://oapi.dingtalk.com/robot/send?access_token=...'" /><el-checkbox v-if="form.dingtalk.webhook_configured" v-model="form.dingtalk.clear_webhook" class="clear-secret">清空已保存 Webhook</el-checkbox></el-form-item>
          <el-form-item label="加签密钥"><el-input v-model="form.dingtalk.secret" type="password" show-password :placeholder="form.dingtalk.secret_configured ? '已保存，留空不修改' : '可选，启用加签时填写'" /><el-checkbox v-if="form.dingtalk.secret_configured" v-model="form.dingtalk.clear_secret" class="clear-secret">清空已保存密钥</el-checkbox></el-form-item>
        </div>
      </section>
    </el-form>
  </div>
</template>

<script>
import { getSystemConfig, updateSystemConfig } from '@/api/system-config'

const empty = () => ({
  email: { enabled: false, host: '', port: 465, username: '', password: '', password_configured: false, clear_password: false, from_email: '', security_mode: 'ssl' },
  dingtalk: { enabled: false, webhook: '', webhook_configured: false, clear_webhook: false, secret: '', secret_configured: false, clear_secret: false }
})

export default {
  data() { return { loading: false, saving: false, form: empty() } },
  created() { this.load() },
  methods: {
    load() {
      this.loading = true
      getSystemConfig().then(res => {
        const data = res.data || {}
        this.form = {
          ...empty(),
          ...data,
          email: { ...empty().email, ...(data.email || {}), password: '', clear_password: false },
          dingtalk: { ...empty().dingtalk, ...(data.dingtalk || {}), webhook: '', secret: '', clear_webhook: false, clear_secret: false }
        }
      }).finally(() => { this.loading = false })
    },
    save() {
      this.saving = true
      updateSystemConfig(this.form).then(() => { this.$message.success('系统配置已保存'); this.load() }).finally(() => { this.saving = false })
    }
  }
}
</script>

<style scoped>
.config-form { max-width: 1060px; }.config-section { border-top: 1px solid #e7edf5; margin-top: 20px; padding-top: 20px; }.section-heading { align-items: center; display: flex; justify-content: space-between; margin-bottom: 14px; }.section-heading h3 { color: #253858; font-size: 16px; margin: 0; }.config-grid { display: grid; gap: 0 20px; grid-template-columns: repeat(2, minmax(0, 1fr)); }.dingtalk-grid { grid-template-columns: 1fr; }.config-grid ::v-deep .el-input-number { width: 100%; }.clear-secret { display: block; margin-top: 8px; }@media (max-width: 900px) { .config-grid { grid-template-columns: 1fr; } }
</style>
