<template>
  <div class="page-shell">
    <div class="page-heading"><div><h2>生产环境发布</h2><p>前端通过生产 Jenkins 发布，后端按最新镜像滚动更新 Kubernetes Deployment</p></div><el-button icon="el-icon-refresh" @click="load">刷新记录</el-button></div>
    <section class="release-form">
      <div class="form-section-title">发起生产发布</div>
      <el-form label-position="top" :model="form">
        <div class="release-options">
          <el-form-item label="发布类型"><el-radio-group v-model="form.release_type" size="small" @change="changeReleaseType"><el-radio-button label="frontend">前端发布</el-radio-button><el-radio-button label="backend">后端镜像发布</el-radio-button></el-radio-group></el-form-item>
          <el-form-item v-if="form.release_type === 'frontend'" label="发布分支"><el-input v-model.trim="form.branch" /></el-form-item>
          <el-form-item v-else label="目标命名空间"><el-input :value="defaults.namespace" disabled /></el-form-item>
          <el-form-item label="触发间隔（秒）"><el-input-number v-model="form.interval_seconds" :min="0" :max="600" controls-position="right" /></el-form-item>
        </div>
        <el-alert v-if="form.release_type === 'backend'" class="release-alert" type="warning" :closable="false" title="服务名同时作为 SWR 仓库名和 default 命名空间 Deployment 名称。系统记录旧镜像并更新第一个容器；mall-back 例外走生产 Jenkins。" />
        <el-form-item><template slot="label">应用服务 <el-button type="text" class="help-button" icon="el-icon-question" @click="helpVisible = true" /></template><el-input v-model="form.jobs_content" type="textarea" :rows="11" resize="vertical" placeholder="一行一个服务名称；空行和以 # 开头的注释行会自动忽略" /><div class="input-hint">已识别 {{ parsedJobs.length }} 个服务{{ duplicateCount ? `，已自动忽略 ${duplicateCount} 个重复项` : '' }}</div></el-form-item>
        <div class="release-actions"><el-button type="danger" icon="el-icon-s-promotion" :loading="submitting" :disabled="!parsedJobs.length" @click="submit">发布到生产环境</el-button></div>
      </el-form>
    </section>
    <section class="history-section">
      <div class="section-heading"><h3>发布记录</h3><span>滚动发布中的批次每 30 秒自动刷新</span></div>
      <el-table v-loading="loading" :data="items" class="data-table" empty-text="暂无发布记录">
        <el-table-column prop="id" label="批次" width="90" /><el-table-column label="类型" width="130"><template slot-scope="{ row }"><el-tag size="mini" :type="row.release_type === 'frontend' ? 'primary' : 'danger'">{{ typeLabel(row.release_type) }}</el-tag></template></el-table-column><el-table-column prop="branch" label="分支" min-width="150" show-overflow-tooltip /><el-table-column label="服务名称" min-width="240" show-overflow-tooltip><template slot-scope="{ row }">{{ serviceNames(row) }}</template></el-table-column><el-table-column label="服务" width="160"><template slot-scope="{ row }">{{ row.total_count }} 个 / 成功 {{ row.success_count }} / 失败 {{ row.failure_count }}</template></el-table-column><el-table-column label="状态" width="110"><template slot-scope="{ row }"><el-tag size="mini" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag></template></el-table-column><el-table-column prop="triggered_name" label="发布人" width="110" /><el-table-column prop="create_time" label="创建时间" width="175" /><el-table-column label="详情" width="90" fixed="right"><template slot-scope="{ row }"><el-button type="text" @click="showDetail(row)">日志</el-button></template></el-table-column>
      </el-table>
      <pagination v-show="total" :total="total" :page.sync="query.page" :limit.sync="query.limit" @pagination="load" />
    </section>
    <el-dialog title="生产发布输入说明" :visible.sync="helpVisible" width="560px" append-to-body><div class="help-content"><p>一行填写一个服务名称，可直接粘贴 `fe_app.txt` 或 `be_app.txt` 内容。</p><p>前端发布按顺序触发生产 Jenkins，默认间隔 60 秒。</p><p>后端镜像发布从 SWR 获取对应仓库最新 Tag，保存当前镜像后更新 `default` 命名空间的同名 Deployment。</p><p>`mall-back` 后端发布例外：保留生产 Jenkins 发布，并传递 `env=PROD`。</p></div><div slot="footer"><el-button type="primary" @click="helpVisible = false">知道了</el-button></div></el-dialog>
    <el-dialog :title="`生产发布批次 #${detail.id || ''}`" :visible.sync="detailVisible" width="1200px" append-to-body @close="stopDetailRefresh"><div class="detail-summary">{{ typeLabel(detail.release_type) }} · {{ detail.branch }} · 间隔 {{ detail.interval_seconds }} 秒</div><el-table v-loading="detailLoading" :data="detail.items || []" max-height="330" class="data-table compact-table"><el-table-column prop="sequence" label="#" width="60" /><el-table-column prop="job_name" label="服务" min-width="170" show-overflow-tooltip /><el-table-column label="方式" width="90"><template slot-scope="{ row }">{{ row.deploy_mode === 'k8s' ? '镜像更新' : 'Jenkins' }}</template></el-table-column><el-table-column prop="namespace" label="命名空间" width="110" /><el-table-column prop="container_name" label="容器" width="130" show-overflow-tooltip /><el-table-column prop="previous_image" label="发布前镜像" min-width="220" show-overflow-tooltip /><el-table-column prop="target_image" label="目标镜像" min-width="220" show-overflow-tooltip /><el-table-column label="状态" width="100"><template slot-scope="{ row }"><el-tag size="mini" :type="itemStatusType(row.status)">{{ itemStatusLabel(row.status) }}</el-tag></template></el-table-column><el-table-column label="构建号" width="90"><template slot-scope="{ row }">{{ row.jenkins_build_number ? `#${row.jenkins_build_number}` : '-' }}</template></el-table-column><el-table-column prop="jenkins_result" label="Jenkins结果" width="120" /><el-table-column label="Jenkins" width="90"><template slot-scope="{ row }"><a v-if="row.jenkins_build_url || row.jenkins_queue_url" :href="row.jenkins_build_url || row.jenkins_queue_url" target="_blank" rel="noopener">打开</a><span v-else>-</span></template></el-table-column><el-table-column prop="response_message" label="结果" min-width="190" show-overflow-tooltip /></el-table><div class="log-heading"><span>执行日志</span><el-button size="mini" icon="el-icon-refresh" :loading="detailLoading" @click="refreshDetail">刷新</el-button></div><pre v-loading="detailLoading" class="release-log-output">{{ formattedLogs }}</pre><div slot="footer"><el-button @click="detailVisible = false">关闭</el-button></div></el-dialog>
  </div>
</template>

<script>
import Pagination from '@/components/Pagination'
import { createProdRelease, getProdRelease, getProdReleaseDefaults, getProdReleases, refreshProdReleaseJenkinsStatus } from '@/api/release'

export default {
  components: { Pagination },
  data() { return { loading: false, submitting: false, helpVisible: false, detailVisible: false, detailLoading: false, detailAutoRefreshStopped: false, items: [], total: 0, refreshTimer: null, detailRefreshTimer: null, detailRefreshStartedAt: 0, defaults: { frontend_interval_seconds: 60, backend_interval_seconds: 60, namespace: 'default' }, query: { page: 1, limit: 20 }, form: { release_type: 'frontend', branch: 'origin/master', interval_seconds: 60, jobs_content: '' }, detail: {}} },
  computed: {
    parsedJobs() { return [...new Set(this.form.jobs_content.split(/\r?\n/).map(item => item.trim()).filter(item => item && !item.startsWith('#')))] },
    duplicateCount() { const raw = this.form.jobs_content.split(/\r?\n/).map(item => item.trim()).filter(item => item && !item.startsWith('#')); return raw.length - this.parsedJobs.length },
    formattedLogs() { return (this.detail.logs || []).map(log => `[${log.create_time}] [${log.level}] ${log.message}`).join('\n') || '暂无执行日志' }
  },
  created() { this.loadDefaults(); this.load() },
  beforeDestroy() { clearTimeout(this.refreshTimer); this.stopDetailRefresh() },
  methods: {
    loadDefaults() { getProdReleaseDefaults().then(res => { this.defaults = res.data; this.form.branch = res.data.branch; this.changeReleaseType(this.form.release_type) }) },
    load() { this.loading = true; getProdReleases({ page: this.query.page, page_size: this.query.limit }).then(res => { this.items = res.data.items || []; this.total = res.data.total || 0; this.scheduleRefresh() }).finally(() => { this.loading = false }) },
    scheduleRefresh() { clearTimeout(this.refreshTimer); if (this.items.some(item => ['queued', 'running'].includes(item.status))) this.refreshTimer = setTimeout(this.load, 30000) },
    changeReleaseType(type) { this.form.interval_seconds = type === 'frontend' ? this.defaults.frontend_interval_seconds : this.defaults.backend_interval_seconds },
    submit() { if (!this.parsedJobs.length) return this.$message.warning('请至少输入一个服务'); this.$confirm(`确认按顺序发布 ${this.parsedJobs.length} 个${this.typeLabel(this.form.release_type)}服务到生产环境？`, '生产发布确认', { type: 'warning' }).then(() => { this.submitting = true; return createProdRelease(this.form) }).then(() => { this.$message.success('生产发布批次已创建'); this.form.jobs_content = ''; this.load() }).catch(() => {}).finally(() => { this.submitting = false }) },
    showDetail(row) { this.detail = { id: row.id }; this.detailAutoRefreshStopped = false; this.detailRefreshStartedAt = Date.now(); this.detailVisible = true; this.refreshDetail() },
    refreshDetail() { if (!this.detail.id) return; this.detailLoading = true; refreshProdReleaseJenkinsStatus(this.detail.id).then(res => { this.detail = res.data || {}; this.load(); this.scheduleDetailRefresh() }).catch(() => getProdRelease(this.detail.id).then(res => { this.detail = res.data || {}; this.scheduleDetailRefresh() })).finally(() => { this.detailLoading = false }) },
    scheduleDetailRefresh() { clearTimeout(this.detailRefreshTimer); this.detailRefreshTimer = null; if (Date.now() - this.detailRefreshStartedAt > 30 * 60 * 1000) { if (!this.detailAutoRefreshStopped) { this.detailAutoRefreshStopped = true; this.$message.info('已停止自动刷新，可手工刷新查看最新状态') } return } if (this.detailVisible && (['queued', 'running'].includes(this.detail.status) || (this.detail.items || []).some(item => ['queued', 'triggering', 'triggered', 'running'].includes(item.status)))) this.detailRefreshTimer = setTimeout(this.refreshDetail, 30000) },
    stopDetailRefresh() { clearTimeout(this.detailRefreshTimer); this.detailRefreshTimer = null; this.detailRefreshStartedAt = 0 },
    serviceNames(row) { return (row.service_names || []).join('，') || '-' },
    typeLabel(value) { return value === 'frontend' ? '前端' : '后端镜像' },
    statusLabel(value) { return ({ queued: '等待执行', running: '执行中', success: '发布完成', partial: '部分失败', failed: '发布失败' })[value] || value },
    statusType(value) { return ({ queued: 'info', running: 'warning', success: 'success', partial: 'warning', failed: 'danger' })[value] || 'info' },
    itemStatusLabel(value) { return ({ queued: '等待', triggering: '处理中', triggered: '已触发', running: '构建中', success: '已完成', failed: '失败' })[value] || value },
    itemStatusType(value) { return ({ queued: 'info', triggering: 'warning', triggered: 'info', running: 'warning', success: 'success', failed: 'danger' })[value] || 'info' }
  }
}
</script>

<style scoped>
.release-form, .history-section { border-top: 1px solid #e7edf5; margin-top: 20px; padding-top: 20px; }.form-section-title, .section-heading h3 { color: #253858; font-size: 16px; font-weight: 600; margin: 0; }.release-options { display: grid; gap: 20px; grid-template-columns: minmax(260px, 1.35fr) minmax(220px, 1fr) minmax(170px, .55fr); max-width: 920px; }.release-options ::v-deep .el-form-item { margin-bottom: 18px; }.release-options ::v-deep .el-input-number { width: 100%; }.release-alert { margin: 0 0 18px; max-width: 920px; }.help-button { margin-left: 3px; padding: 0; }.input-hint, .section-heading span { color: #8492a6; font-size: 13px; line-height: 20px; }.input-hint { margin-top: 7px; }.release-actions { margin-top: 4px; }.section-heading { align-items: baseline; display: flex; gap: 12px; margin-bottom: 14px; }.help-content { color: #52627a; line-height: 1.75; }.help-content p { margin: 0 0 10px; }.detail-summary { color: #66758c; margin-bottom: 14px; }.log-heading { align-items: center; color: #253858; display: flex; font-weight: 600; justify-content: space-between; margin: 18px 0 8px; }.release-log-output { background: #1f2d35; color: #d8e2ea; font: 13px/1.7 Consolas, Monaco, monospace; margin: 0; max-height: 270px; overflow: auto; padding: 14px; white-space: pre-wrap; word-break: break-word; }@media (max-width: 900px) { .release-options { gap: 0; grid-template-columns: 1fr; }.section-heading { align-items: flex-start; flex-direction: column; gap: 4px; } }
</style>
