<template>
  <div class="page-shell">
    <div class="page-heading"><div><h2>生产环境发布</h2><p>前端通过生产 Jenkins 发布，后端按最新镜像滚动更新 Kubernetes Deployment</p></div><el-button icon="el-icon-refresh" @click="load">刷新记录</el-button></div>
    <section class="release-form">
      <div class="form-section-title">发起生产发布</div>
      <el-form label-position="top" :model="form">
        <div class="release-options">
          <el-form-item label="发布类型"><el-radio-group v-model="form.release_type" size="small" @change="changeReleaseType"><el-radio-button label="backend">后端镜像发布</el-radio-button><el-radio-button label="frontend">前端发布</el-radio-button></el-radio-group></el-form-item>
          <el-form-item v-if="form.release_type === 'frontend'" label="发布分支"><el-input v-model.trim="form.branch" /></el-form-item>
          <el-form-item v-else label="目标命名空间"><el-input :value="defaults.namespace" disabled /></el-form-item>
          <el-form-item label="触发间隔（秒）"><el-input-number v-model="form.interval_seconds" :min="0" :max="600" controls-position="right" /></el-form-item>
        </div>
        <el-alert v-if="form.release_type === 'backend'" class="release-alert" type="warning" :closable="false" title="服务名同时作为 SWR 仓库名和 default 命名空间 Deployment 名称。系统记录旧镜像并更新第一个容器；mall-back 例外走生产 Jenkins。" />
        <el-form-item><template slot="label">应用服务 <el-button type="text" class="help-button" icon="el-icon-question" @click="helpVisible = true" /></template><div class="template-actions"><el-button icon="el-icon-document-copy" @click="fillServiceTemplate">填入{{ typeLabel(form.release_type) }}模板</el-button><el-button icon="el-icon-plus" @click="openServicePicker">选择服务</el-button></div><el-input v-model="form.jobs_content" type="textarea" :rows="11" resize="vertical" placeholder="一行一个服务名称；空行和以 # 开头的注释行会自动忽略" /><div class="input-hint">已识别 {{ parsedJobs.length }} 个服务{{ duplicateCount ? `，已自动忽略 ${duplicateCount} 个重复项` : '' }}</div></el-form-item>
        <div v-if="form.release_type === 'frontend' && parsedJobs.length" class="frontend-mode-picker">
          <strong>发布模式</strong>
          <p>已改造的 Job 默认选择同步预发（preprod）；勾选下方服务后改为按分支编译（build）。未改造的 Job 沿用原发布方式，具体结果以发布前检查为准。</p>
          <el-checkbox-group v-model="form.build_jobs" class="frontend-build-jobs"><el-checkbox v-for="name in parsedJobs" :key="name" :label="name">{{ name }}</el-checkbox></el-checkbox-group>
        </div>
        <div class="release-actions"><el-button icon="el-icon-check" :loading="checking" :disabled="!parsedJobs.length || submitting" @click="precheck">发布前仅检查</el-button><el-button type="danger" icon="el-icon-s-promotion" :loading="checking || submitting" :disabled="!parsedJobs.length || checking" @click="submit">发布到生产环境</el-button></div>
      </el-form>
    </section>
    <section class="history-section release-history-section">
      <div class="section-heading"><h3>发布记录</h3><span>滚动发布中的批次每 30 秒自动刷新</span></div>
      <el-table v-loading="loading" :data="items" class="data-table" empty-text="暂无发布记录">
        <el-table-column prop="batch_no" label="批次" width="150" /><el-table-column label="类型" width="130"><template slot-scope="{ row }"><el-tag size="mini" :type="row.release_type === 'frontend' ? 'primary' : 'danger'">{{ typeLabel(row.release_type) }}</el-tag></template></el-table-column><el-table-column prop="branch" label="分支" min-width="150" show-overflow-tooltip /><el-table-column label="服务名称" min-width="240" show-overflow-tooltip><template slot-scope="{ row }">{{ serviceNames(row) }}</template></el-table-column><el-table-column label="服务" width="160"><template slot-scope="{ row }">{{ row.total_count }} 个 / 成功 {{ row.success_count }} / 失败 {{ row.failure_count }}</template></el-table-column><el-table-column label="状态" width="110"><template slot-scope="{ row }"><el-tag size="mini" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag></template></el-table-column><el-table-column prop="duration_label" label="发布耗时" width="125" align="center" /><el-table-column prop="triggered_name" label="发布人" width="110" /><el-table-column prop="create_time" label="创建时间" width="175" /><el-table-column label="详情" width="90" fixed="right"><template slot-scope="{ row }"><el-button type="text" @click="showDetail(row)">日志</el-button></template></el-table-column>
      </el-table>
      <div v-loading="loading" class="release-mobile-list">
        <article v-for="row in items" :key="`mobile-${row.id}`" class="release-mobile-card">
          <div class="release-mobile-card-header">
            <strong>{{ row.batch_no }}</strong>
            <el-tag size="mini" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
          </div>
          <div class="release-mobile-card-meta"><el-tag size="mini" :type="row.release_type === 'frontend' ? 'primary' : 'danger'">{{ typeLabel(row.release_type) }}</el-tag><span>{{ row.release_type === 'frontend' ? (row.branch || '-') : (defaults.namespace || '-') }}</span></div>
          <div class="release-mobile-card-service">{{ serviceNames(row) }}</div>
          <dl class="release-mobile-card-details">
            <div><dt>服务</dt><dd>{{ row.total_count }} 个</dd></div>
            <div><dt>结果</dt><dd>成功 {{ row.success_count }} / 失败 {{ row.failure_count }}</dd></div>
            <div><dt>耗时</dt><dd>{{ row.duration_label || '-' }}</dd></div>
            <div><dt>创建时间</dt><dd>{{ row.create_time || '-' }}</dd></div>
            <div class="release-mobile-card-publisher"><dt>发布人</dt><dd>{{ row.triggered_name || '-' }}</dd></div>
          </dl>
          <el-button type="danger" plain class="release-mobile-detail-button" @click="showDetail(row)">查看发布详情</el-button>
        </article>
        <div v-if="!loading && !items.length" class="release-mobile-empty">暂无发布记录</div>
      </div>
      <pagination v-show="total" :total="total" :page.sync="query.page" :limit.sync="query.limit" @pagination="load" />
    </section>
    <el-dialog title="生产发布输入说明" :visible.sync="helpVisible" width="560px" custom-class="release-mobile-dialog" append-to-body><div class="help-content"><p>一行填写一个服务名称，可直接粘贴 `fe_app.txt` 或 `be_app.txt` 内容。</p><p>前端发布按顺序触发生产 Jenkins，默认间隔 60 秒。已配置 deploy_mode 的 Job 默认同步预发；勾选个别服务可按分支编译。旧 Job 沿用原逻辑。</p><p>后端镜像发布从 SWR 获取对应仓库最新 Tag，保存当前镜像后更新 `default` 命名空间的同名 Deployment。</p><p>`mall-back` 后端发布例外：保留生产 Jenkins 发布，并传递 `env=PROD`。</p></div><div slot="footer"><el-button type="primary" @click="helpVisible = false">知道了</el-button></div></el-dialog>
    <el-dialog :title="`选择${typeLabel(form.release_type)}服务`" :visible.sync="servicePickerVisible" width="1100px" custom-class="release-mobile-dialog" append-to-body><div class="service-picker-toolbar"><el-input v-model.trim="serviceKeyword" clearable prefix-icon="el-icon-search" placeholder="搜索服务名称" class="service-search" /><el-button icon="el-icon-circle-plus-outline" @click="addServiceTemplate">新增服务</el-button></div><el-checkbox-group v-model="selectedServices" class="service-picker-list"><el-checkbox v-for="name in filteredServiceTemplates" :key="name" :label="name">{{ name }}</el-checkbox></el-checkbox-group><div slot="footer"><el-button @click="appendSelectedServices">追加到输入框</el-button><el-button type="primary" @click="replaceWithSelectedServices">覆盖输入框</el-button></div></el-dialog>
    <el-dialog :title="precheckForRelease ? '确认发布到生产环境' : '发布前仅检查'" :visible.sync="precheckVisible" width="820px" custom-class="release-mobile-dialog release-precheck-dialog" append-to-body>
      <div v-if="precheckForRelease" class="precheck-release-summary"><span>检查通过 {{ passedPrecheckCount }} 个，未通过 {{ failedPrecheckCount }} 个</span><span class="prod-release-environment">发布环境：生产环境<span v-if="pendingReleasePayload && pendingReleasePayload.release_type === 'frontend'"> · 分支：{{ pendingReleasePayload.branch }}</span></span></div>
      <div v-if="pendingReleasePayload && pendingReleasePayload.release_type === 'frontend'" class="precheck-mode-summary">
        <strong>各服务发布模式</strong>
        <div v-for="item in (precheckResult && precheckResult.items) || []" :key="item.name" class="precheck-mode-item">
          <span class="precheck-mode-name">{{ item.name }}</span>
          <span class="precheck-mode-value">{{ publishModeLabel(item.publish_mode, item.ok) }}</span>
          <el-tag size="mini" :type="item.ok ? 'success' : 'danger'">{{ item.ok ? '检查通过' : '检查未通过' }}</el-tag>
        </div>
        <p v-if="((precheckResult && precheckResult.items) || []).some(item => item.publish_mode === 'legacy')">“按原 Job 逻辑”表示该 Job 未配置 deploy_mode，平台无法判断它实际是同步还是编译。</p>
      </div>
      <el-table :data="precheckRows" class="data-table compact-table release-precheck-table" max-height="420"><el-table-column prop="service" label="服务名称" min-width="170" show-overflow-tooltip /><el-table-column v-if="pendingReleasePayload && pendingReleasePayload.release_type === 'frontend'" prop="publishMode" label="发布模式" min-width="115" /><el-table-column prop="target" label="检查对象" width="100" /><el-table-column prop="check" label="检查项" width="110" /><el-table-column label="结果" width="75"><template slot-scope="{ row }"><el-tag size="mini" :type="row.ok ? 'success' : 'danger'">{{ row.ok ? '通过' : '失败' }}</el-tag></template></el-table-column><el-table-column prop="message" label="说明" min-width="220" show-overflow-tooltip /></el-table>
      <div class="release-mobile-check-list"><article v-for="(row, index) in precheckRows" :key="`${row.service}-${row.check}-${index}`" class="release-mobile-check-card"><div><strong>{{ row.service }}</strong><p>{{ row.publishMode ? `${row.publishMode} · ` : '' }}{{ row.target }} · {{ row.check }}</p></div><el-tag size="mini" :type="row.ok ? 'success' : 'danger'">{{ row.ok ? '通过' : '失败' }}</el-tag><p class="release-mobile-card-message">{{ row.message || '-' }}</p></article></div>
      <div slot="footer"><el-button @click="precheckVisible = false">{{ precheckForRelease ? '取消' : '关闭' }}</el-button><el-button v-if="precheckForRelease" type="danger" :loading="submitting" :disabled="!passedPrecheckCount" @click="confirmPrecheckRelease">{{ failedPrecheckCount ? `跳过 ${failedPrecheckCount} 个未通过服务，确认发布 ${passedPrecheckCount} 个` : `确认发布 ${passedPrecheckCount} 个服务` }}</el-button></div>
    </el-dialog>
    <el-dialog :title="`生产发布批次 ${detail.batch_no || detail.id || ''}`" :visible.sync="detailVisible" width="1240px" custom-class="release-mobile-dialog" append-to-body @close="stopDetailRefresh">
      <div class="detail-summary"><span>{{ typeLabel(detail.release_type) }} · {{ detailReleaseTarget() }} · 发布耗时 {{ detail.duration_label || '-' }} · 下发间隔 {{ detail.interval_seconds }} 秒 · 执行中日志每 30 秒自动刷新</span><el-button v-if="canStopDetail" size="mini" type="danger" icon="el-icon-video-pause" :loading="stopping" @click="stopRelease">停止后续下发</el-button></div>
      <el-table v-loading="detailLoading" :data="detail.items || []" max-height="330" class="data-table compact-table release-detail-table"><el-table-column prop="sequence" label="#" width="60" /><el-table-column prop="job_name" label="服务" min-width="170" show-overflow-tooltip /><el-table-column label="方式" width="120"><template slot-scope="{ row }">{{ detailModeLabel(row) }}</template></el-table-column><el-table-column prop="namespace" label="命名空间" width="110" /><el-table-column prop="container_name" label="容器" width="130" show-overflow-tooltip /><el-table-column prop="previous_image" label="发布前镜像" min-width="220" show-overflow-tooltip /><el-table-column prop="target_image" label="目标镜像" min-width="220" show-overflow-tooltip /><el-table-column label="状态" width="100"><template slot-scope="{ row }"><el-tag size="mini" :type="itemStatusType(row.status)">{{ itemStatusLabel(row.status) }}</el-tag></template></el-table-column><el-table-column label="构建号" width="90"><template slot-scope="{ row }">{{ row.jenkins_build_number ? `#${row.jenkins_build_number}` : '-' }}</template></el-table-column><el-table-column prop="jenkins_result" label="Jenkins结果" width="120" /><el-table-column label="Jenkins" width="90"><template slot-scope="{ row }"><a v-if="row.jenkins_build_url || row.jenkins_queue_url" :href="row.jenkins_build_url || row.jenkins_queue_url" target="_blank" rel="noopener">打开</a><span v-else>-</span></template></el-table-column><el-table-column label="日志" width="90"><template slot-scope="{ row }"><el-button v-if="row.jenkins_build_url || row.jenkins_build_number" type="text" @click="showJenkinsConsole(row)">控制台</el-button><span v-else>-</span></template></el-table-column><el-table-column prop="response_message" label="结果" min-width="190" show-overflow-tooltip /></el-table>
      <div v-loading="detailLoading" class="release-mobile-detail-list"><article v-for="row in detail.items || []" :key="row.id" class="release-mobile-detail-card"><div class="release-mobile-card-header"><strong>#{{ row.sequence }} {{ row.job_name }}</strong><el-tag size="mini" :type="itemStatusType(row.status)">{{ itemStatusLabel(row.status) }}</el-tag></div><dl class="release-mobile-card-details"><div><dt>方式</dt><dd>{{ detailModeLabel(row) }}</dd></div><div><dt>命名空间</dt><dd>{{ row.namespace || '-' }}</dd></div><div><dt>容器</dt><dd>{{ row.container_name || '-' }}</dd></div><div><dt>构建号</dt><dd>{{ row.jenkins_build_number ? `#${row.jenkins_build_number}` : '-' }}</dd></div></dl><div class="release-mobile-image"><span>目标镜像</span><p>{{ row.target_image || '-' }}</p></div><p class="release-mobile-card-message">{{ row.response_message || '-' }}</p><div class="release-mobile-detail-actions"><a v-if="row.jenkins_build_url || row.jenkins_queue_url" :href="row.jenkins_build_url || row.jenkins_queue_url" target="_blank" rel="noopener">打开 Jenkins</a><el-button v-if="row.jenkins_build_url || row.jenkins_build_number" type="text" @click="showJenkinsConsole(row)">查看控制台日志</el-button></div></article></div>
      <div class="log-heading"><span>执行日志</span><el-button size="mini" icon="el-icon-refresh" :loading="detailLoading" @click="refreshDetail">刷新</el-button></div><pre v-loading="detailLoading" class="release-log-output">{{ formattedLogs }}</pre><div slot="footer"><el-button @click="detailVisible = false">关闭</el-button></div>
    </el-dialog>
    <el-dialog :title="consoleTitle" :visible.sync="consoleVisible" width="980px" custom-class="release-mobile-dialog" append-to-body><pre v-loading="consoleLoading" class="jenkins-console-output">{{ consoleText }}</pre><div slot="footer"><el-button @click="consoleVisible = false">关闭</el-button></div></el-dialog>
  </div>
</template>

<script>
import Pagination from '@/components/Pagination'
import { createProdRelease, createReleaseServiceTemplate, getProdRelease, getProdReleaseDefaults, getProdReleases, getProdReleaseJenkinsConsole, getReleaseServiceTemplates, precheckProdRelease, refreshProdReleaseJenkinsStatus, stopProdRelease } from '@/api/release'

export default {
  components: { Pagination },
  data() { return { loading: false, submitting: false, checking: false, stopping: false, helpVisible: false, servicePickerVisible: false, serviceKeyword: '', selectedServices: [], serviceTemplates: { backend: [], frontend: [] }, precheckVisible: false, precheckForRelease: false, precheckResult: null, pendingReleasePayload: null, consoleVisible: false, consoleLoading: false, consoleTitle: 'Jenkins 控制台日志', consoleText: '', detailVisible: false, detailLoading: false, detailAutoRefreshStopped: false, items: [], total: 0, refreshTimer: null, listRequestId: 0, detailRefreshTimer: null, detailRefreshStartedAt: 0, defaults: { frontend_interval_seconds: 60, backend_interval_seconds: 60, namespace: 'default' }, query: { page: 1, limit: 10 }, form: { release_type: 'backend', branch: 'origin/master', interval_seconds: 60, jobs_content: '', build_jobs: [] }, detail: {}} },
  computed: {
    parsedJobs() { return [...new Set(this.form.jobs_content.split(/\r?\n/).map(item => item.trim()).filter(item => item && !item.startsWith('#')))] },
    duplicateCount() { const raw = this.form.jobs_content.split(/\r?\n/).map(item => item.trim()).filter(item => item && !item.startsWith('#')); return raw.length - this.parsedJobs.length },
    formattedLogs() { return (this.detail.logs || []).map(log => `[${log.create_time}] [${log.level}] ${log.message}`).join('\n') || '暂无执行日志' },
    precheckRows() { return ((this.precheckResult && this.precheckResult.items) || []).flatMap(item => (item.checks || []).map(check => ({ service: item.name, publishMode: this.publishModeLabel(item.publish_mode, item.ok), target: item.target, check: check.name, ok: check.ok, message: check.message }))) },
    passedPrecheckCount() { return ((this.precheckResult && this.precheckResult.items) || []).filter(item => item.ok).length },
    failedPrecheckCount() { return ((this.precheckResult && this.precheckResult.items) || []).filter(item => !item.ok).length },
    filteredServiceTemplates() { const keyword = this.serviceKeyword.toLowerCase(); return this.serviceTemplates[this.form.release_type].filter(name => !keyword || name.toLowerCase().includes(keyword)) },
    canStopDetail() { return ['queued', 'running', 'stopping'].includes(this.detail.status) && (this.detail.items || []).some(item => item.status === 'queued') }
  },
  created() { this.loadServiceTemplates(); this.loadDefaults(); this.load() },
  beforeDestroy() { clearTimeout(this.refreshTimer); this.stopDetailRefresh() },
  methods: {
    loadServiceTemplates() { return getReleaseServiceTemplates().then(res => { const templates = { backend: [], frontend: [] }; (res.data || []).forEach(item => { if (templates[item.release_type]) templates[item.release_type].push(item.service_name) }); this.serviceTemplates = templates }) },
    loadDefaults() { getProdReleaseDefaults().then(res => { this.defaults = res.data; this.form.branch = res.data.branch; this.changeReleaseType(this.form.release_type) }) },
    load() { const requestId = ++this.listRequestId; const loadReleases = () => getProdReleases({ page: this.query.page, page_size: this.query.limit }); this.loading = true; loadReleases().then(res => { const activeBatchIds = (res.data.items || []).filter(item => ['queued', 'running', 'stopping'].includes(item.status)).map(item => item.id); if (!activeBatchIds.length) return res; return Promise.all(activeBatchIds.map(id => refreshProdReleaseJenkinsStatus(id).catch(() => null))).then(loadReleases) }).then(res => { if (requestId !== this.listRequestId) return; this.items = res.data.items || []; this.total = res.data.total || 0; this.scheduleRefresh() }).finally(() => { if (requestId === this.listRequestId) this.loading = false }) },
    scheduleRefresh() { clearTimeout(this.refreshTimer); if (this.items.some(item => ['queued', 'running', 'stopping'].includes(item.status))) this.refreshTimer = setTimeout(this.load, 30000) },
    changeReleaseType(type) { this.form.interval_seconds = type === 'frontend' ? this.defaults.frontend_interval_seconds : this.defaults.backend_interval_seconds; this.form.jobs_content = ''; this.form.build_jobs = []; this.selectedServices = [] },
    fillServiceTemplate() { const services = this.serviceTemplates[this.form.release_type]; if (!services.length) return this.$message.warning('当前发布类型暂无服务模板'); this.$confirm(`确认填入${this.typeLabel(this.form.release_type)}模板？当前应用服务输入框内容将被覆盖。`, '确认填入模板', { confirmButtonText: '确认填入', cancelButtonText: '取消', type: 'warning', customClass: 'release-mobile-message-box' }).then(() => { this.form.jobs_content = services.join('\n') }).catch(() => {}) },
    openServicePicker() { this.serviceKeyword = ''; this.selectedServices = this.parsedJobs.filter(name => this.serviceTemplates[this.form.release_type].includes(name)); this.servicePickerVisible = true },
    addServiceTemplate() { this.$prompt(`输入要加入${this.typeLabel(this.form.release_type)}模板的服务名称`, '新增发布服务', { confirmButtonText: '新增', cancelButtonText: '取消', inputPlaceholder: '例如 recovery-new-service', inputValidator: value => (value && value.trim() ? true : '请输入服务名称'), customClass: 'release-mobile-message-box' }).then(({ value }) => createReleaseServiceTemplate({ release_type: this.form.release_type, service_name: value.trim() })).then(() => this.loadServiceTemplates()).then(() => this.$message.success('服务已加入模板')).catch(() => {}) },
    appendSelectedServices() { const merged = [...new Set([...this.parsedJobs, ...this.selectedServices])]; this.form.jobs_content = merged.join('\n'); this.servicePickerVisible = false },
    replaceWithSelectedServices() { this.form.jobs_content = this.selectedServices.join('\n'); this.servicePickerVisible = false },
    showJenkinsConsole(row) { this.consoleVisible = true; this.consoleLoading = true; this.consoleTitle = `${row.job_name} ${row.jenkins_build_number ? `#${row.jenkins_build_number}` : ''} 控制台日志`; this.consoleText = ''; getProdReleaseJenkinsConsole(row.id).then(res => { const data = res.data || {}; this.consoleTitle = `${data.job_name || row.job_name} ${data.build_number ? `#${data.build_number}` : ''} 控制台日志`; this.consoleText = data.console || '暂无日志内容' }).finally(() => { this.consoleLoading = false }) },
    precheck() { this.runPrecheck(false) },
    submit() { this.runPrecheck(true) },
    releasePayload() { return { ...this.form, build_jobs: this.form.release_type === 'frontend' ? this.form.build_jobs.filter(name => this.parsedJobs.includes(name)) : [] } },
    runPrecheck(forRelease) {
      if (!this.parsedJobs.length) return this.$message.warning('请至少输入一个服务')
      const payload = this.releasePayload()
      this.pendingReleasePayload = null
      this.precheckForRelease = forRelease
      this.checking = true
      return precheckProdRelease(payload).then(res => {
        this.precheckResult = res.data || {}
        const confirmedModes = payload.release_type === 'frontend'
          ? Object.fromEntries((this.precheckResult.items || []).filter(item => item.ok).map(item => [item.name, item.publish_mode])) : {}
        this.pendingReleasePayload = { ...payload, confirmed_frontend_modes: confirmedModes }
        this.precheckVisible = true
        if (!forRelease) this.$message[this.precheckResult.ok ? 'success' : 'warning'](this.precheckResult.ok ? '发布前检查通过' : '发布前检查存在失败项')
      }).catch(() => { this.precheckForRelease = false; this.pendingReleasePayload = null }).finally(() => { this.checking = false })
    },
    confirmPrecheckRelease() {
      if (!this.passedPrecheckCount || !this.pendingReleasePayload || this.submitting) return
      this.submitting = true
      return createProdRelease({ ...this.pendingReleasePayload, skip_failed_precheck: true }).then(res => {
        this.precheckVisible = false
        this.$message.success(res.msg || '生产发布批次已创建')
        this.form.jobs_content = ''
        this.form.build_jobs = []
        this.pendingReleasePayload = null
        this.load()
      }).catch(() => {
        this.precheckVisible = false
        this.precheckForRelease = false
        this.pendingReleasePayload = null
      }).finally(() => { this.submitting = false })
    },
    showDetail(row) { this.detail = { id: row.id }; this.detailAutoRefreshStopped = false; this.detailRefreshStartedAt = Date.now(); this.detailVisible = true; this.refreshDetail() },
    stopRelease() { this.$confirm('停止后，尚未开始的服务不会再下发；已开始或正在滚动的服务将继续完成，不会自动回滚。确认停止吗？', '停止后续下发确认', { type: 'warning', customClass: 'release-mobile-message-box' }).then(() => { this.stopping = true; return stopProdRelease(this.detail.id) }).then(res => { this.detail = res.data || this.detail; this.$message.success(res.msg || '已停止后续下发'); this.load(); this.scheduleDetailRefresh() }).catch(() => {}).finally(() => { this.stopping = false }) },
    refreshDetail() { if (!this.detail.id) return; this.detailLoading = true; refreshProdReleaseJenkinsStatus(this.detail.id).then(res => { this.detail = res.data || {}; this.load(); this.scheduleDetailRefresh() }).catch(() => getProdRelease(this.detail.id).then(res => { this.detail = res.data || {}; this.scheduleDetailRefresh() })).finally(() => { this.detailLoading = false }) },
    scheduleDetailRefresh() { clearTimeout(this.detailRefreshTimer); this.detailRefreshTimer = null; if (Date.now() - this.detailRefreshStartedAt > 30 * 60 * 1000) { if (!this.detailAutoRefreshStopped) { this.detailAutoRefreshStopped = true; this.$message.info('已停止自动刷新，可手工刷新查看最新状态') } return } if (this.detailVisible && (['queued', 'running', 'stopping'].includes(this.detail.status) || (this.detail.items || []).some(item => ['queued', 'triggering', 'triggered', 'running', 'rolling'].includes(item.status)))) this.detailRefreshTimer = setTimeout(this.refreshDetail, 30000) },
    stopDetailRefresh() { clearTimeout(this.detailRefreshTimer); this.detailRefreshTimer = null; this.detailRefreshStartedAt = 0 },
    serviceNames(row) { return (row.service_names || []).join('，') || '-' },
    detailReleaseTarget() { if (this.detail.release_type === 'frontend') return this.detail.branch || '-'; const firstItem = (this.detail.items || [])[0] || {}; return firstItem.namespace || this.defaults.namespace || '-' },
    publishModeLabel(mode, ok = true) { return ({ legacy: '按原 Job 逻辑', preprod: '同步预发', build: '按分支编译' })[mode] || (ok ? '' : '无法判断') },
    detailModeLabel(row) { if (row.deploy_mode === 'k8s') return '镜像更新'; if (this.detail.release_type === 'frontend') return this.publishModeLabel(row.frontend_publish_mode) || 'Jenkins（历史）'; return 'Jenkins' },
    typeLabel(value) { return value === 'frontend' ? '前端' : '后端镜像' },
    statusLabel(value) { return ({ queued: '等待执行', running: '执行中', stopping: '停止中', stopped: '已停止', success: '发布完成', partial: '部分失败', failed: '发布失败' })[value] || value },
    statusType(value) { return ({ queued: 'info', running: 'warning', stopping: 'warning', stopped: 'info', success: 'success', partial: 'warning', failed: 'danger' })[value] || 'info' },
    itemStatusLabel(value) { return ({ queued: '等待', triggering: '处理中', triggered: '已触发', running: '构建中', rolling: '滚动中', stopped: '已停止', success: '已完成', failed: '失败' })[value] || value },
    itemStatusType(value) { return ({ queued: 'info', triggering: 'warning', triggered: 'info', running: 'warning', rolling: 'warning', stopped: 'info', success: 'success', failed: 'danger' })[value] || 'info' }
  }
}
</script>

<style scoped>
.release-form, .history-section { border-top: 1px solid #e7edf5; margin-top: 20px; padding-top: 20px; }.form-section-title, .section-heading h3 { color: #253858; font-size: 16px; font-weight: 600; margin: 0; }.release-options { display: grid; gap: 20px; grid-template-columns: minmax(260px, 1.35fr) minmax(220px, 1fr) minmax(170px, .55fr); max-width: 920px; }.release-options ::v-deep .el-form-item { margin-bottom: 18px; }.release-options ::v-deep .el-input-number { width: 100%; }.release-alert { margin: 0 0 18px; max-width: 920px; }.help-button { margin-left: 3px; padding: 0; }.template-actions { display: flex; gap: 12px; justify-content: flex-start; margin-bottom: 10px; }.template-actions ::v-deep .el-button { min-width: 150px; }.service-picker-toolbar { display: flex; gap: 12px; margin-bottom: 12px; }.service-search { flex: 1; }.service-picker-list { display: grid; gap: 10px 18px; grid-template-columns: repeat(4, minmax(0, 1fr)); max-height: 420px; overflow: auto; padding: 4px 2px; }.service-picker-list ::v-deep .el-checkbox { margin-right: 0; white-space: nowrap; }.input-hint, .section-heading span { color: #8492a6; font-size: 13px; line-height: 20px; }.input-hint { margin-top: 7px; }.release-actions { display: flex; gap: 10px; margin-top: 4px; }.section-heading { align-items: baseline; display: flex; gap: 12px; margin-bottom: 14px; }.help-content { color: #52627a; line-height: 1.75; }.help-content p { margin: 0 0 10px; }.precheck-release-summary { align-items: center; display: flex; justify-content: space-between; margin-bottom: 14px; }.prod-release-environment { color: #e05252; font-weight: 600; }.detail-summary { align-items: center; color: #66758c; display: flex; justify-content: space-between; margin-bottom: 14px; }.log-heading { align-items: center; color: #253858; display: flex; font-weight: 600; justify-content: space-between; margin: 18px 0 8px; }.release-log-output, .jenkins-console-output { background: #1f2d35; color: #d8e2ea; font: 13px/1.7 Consolas, Monaco, monospace; margin: 0; overflow: auto; padding: 14px; white-space: pre-wrap; word-break: break-word; }.release-log-output { max-height: 270px; }.jenkins-console-output { min-height: 420px; max-height: 620px; }@media (max-width: 1100px) { .service-picker-list { grid-template-columns: repeat(3, minmax(0, 1fr)); } }@media (max-width: 900px) { .release-options { gap: 0; grid-template-columns: 1fr; }.template-actions, .service-picker-toolbar { flex-wrap: wrap; }.section-heading { align-items: flex-start; flex-direction: column; gap: 4px; }.precheck-release-summary { align-items: flex-start; flex-direction: column; gap: 6px; } }
</style>

<style scoped>
.release-mobile-list, .release-mobile-check-list, .release-mobile-detail-list { display: none; }
.service-picker-list { width: 100%; min-width: 0; }
.service-picker-list ::v-deep .el-checkbox { display: flex; align-items: flex-start; width: 100%; min-width: 0; max-width: 100%; white-space: normal; }
.service-picker-list ::v-deep .el-checkbox__input { flex: 0 0 auto; margin-top: 3px; }
.service-picker-list ::v-deep .el-checkbox__label { flex: 1 1 0%; min-width: 0; white-space: normal; overflow-wrap: anywhere; word-break: break-word; line-height: 20px; }
.frontend-mode-picker { border: 1px solid #e3ebf6; border-radius: 6px; margin: 0 0 18px; max-width: 920px; padding: 12px 16px; }
.frontend-mode-picker strong { color: #253858; font-size: 14px; }
.frontend-mode-picker p { color: #66758c; font-size: 13px; line-height: 20px; margin: 6px 0 10px; }
.frontend-build-jobs { display: flex; flex-wrap: wrap; gap: 8px 18px; max-height: 160px; overflow: auto; }
.frontend-build-jobs ::v-deep .el-checkbox { margin-right: 0; max-width: 100%; white-space: normal; }
.frontend-build-jobs ::v-deep .el-checkbox__label { overflow-wrap: anywhere; word-break: break-word; }
.precheck-mode-summary { background: #f7f9fc; border: 1px solid #e3ebf6; border-radius: 6px; margin-bottom: 14px; max-height: 220px; overflow: auto; padding: 10px 12px; }
.precheck-mode-summary > strong { color: #253858; display: block; font-size: 14px; margin-bottom: 8px; }
.precheck-mode-item { align-items: center; display: flex; flex-wrap: wrap; gap: 6px 12px; padding: 6px 0; }
.precheck-mode-name { color: #34415a; flex: 1 1 180px; min-width: 0; overflow-wrap: anywhere; }
.precheck-mode-value { color: #2675c4; font-weight: 600; }
.precheck-mode-summary > p { color: #66758c; font-size: 12px; line-height: 18px; margin: 8px 0 0; }

@media (max-width: 991px) {
  .page-shell { padding: 16px; }
  .page-heading { align-items: flex-start; flex-direction: column; gap: 12px; margin-bottom: 14px; }
  .page-heading > .el-button { min-height: 40px; width: 100%; }
  .release-form, .history-section { margin-top: 16px; padding-top: 16px; }
  .release-form ::v-deep .el-radio-group { display: flex; width: 100%; }
  .release-form ::v-deep .el-radio-button { flex: 1; }
  .release-form ::v-deep .el-radio-button__inner { width: 100%; }
  .template-actions, .release-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .template-actions ::v-deep .el-button { min-width: 0; width: 100%; }
  .release-actions ::v-deep .el-button { margin-left: 0; min-height: 42px; width: 100%; }
  .release-alert { line-height: 20px; }
  .release-history-section > .data-table { display: none; }
  .release-precheck-table, .release-detail-table { display: none; }
  .release-mobile-list { display: grid; gap: 12px; }
  .release-mobile-check-list, .release-mobile-detail-list { display: grid; gap: 10px; }
  .release-mobile-card { background: #fff; border: 1px solid #e7edf5; border-radius: 6px; padding: 14px; }
  .release-mobile-check-card, .release-mobile-detail-card { background: #fff; border: 1px solid #e7edf5; border-radius: 6px; padding: 12px; }
  .release-mobile-check-card { align-items: flex-start; display: grid; gap: 8px; grid-template-columns: minmax(0, 1fr) auto; }
  .release-mobile-check-card strong, .release-mobile-detail-card strong { color: #253858; font-size: 14px; word-break: break-word; }
  .release-mobile-check-card p { color: #8492a6; font-size: 12px; margin: 4px 0 0; }
  .release-mobile-card-header, .release-mobile-card-meta { align-items: center; display: flex; justify-content: space-between; gap: 10px; }
  .release-mobile-card-header strong { color: #253858; font-size: 15px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .release-mobile-card-meta { color: #66758c; font-size: 13px; justify-content: flex-start; margin-top: 9px; }
  .release-mobile-card-service { color: #34415a; font-size: 14px; line-height: 21px; margin-top: 10px; word-break: break-word; }
  .release-mobile-card-details { display: grid; gap: 10px 14px; grid-template-columns: 1fr 1fr; margin: 14px 0; }
  .release-mobile-card-details div { min-width: 0; }
  .release-mobile-card-details dt { color: #8492a6; font-size: 12px; margin-bottom: 3px; }
  .release-mobile-card-details dd { color: #52627a; font-size: 13px; margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .release-mobile-card-publisher { grid-column: 1 / -1; }
  .release-mobile-card-publisher dd { overflow-wrap: anywhere; white-space: normal; }
  .release-mobile-detail-button { min-height: 40px; width: 100%; }
  .release-mobile-card-message { color: #52627a; font-size: 13px; line-height: 20px; margin: 0; overflow-wrap: anywhere; }
  .release-mobile-check-card .release-mobile-card-message { grid-column: 1 / -1; }
  .release-mobile-image { margin: 0 0 10px; }
  .release-mobile-image span { color: #8492a6; font-size: 12px; }
  .release-mobile-image p { color: #52627a; font-family: Consolas, Monaco, monospace; font-size: 12px; line-height: 18px; margin: 4px 0 0; overflow-wrap: anywhere; }
  .release-mobile-detail-actions { align-items: center; display: flex; gap: 16px; margin-top: 8px; }
  .release-mobile-empty { border: 1px dashed #dce3ee; color: #8492a6; font-size: 13px; padding: 32px 16px; text-align: center; }
  .release-history-section ::v-deep .pagination-container { display: flex; justify-content: center; margin-top: 18px; }
  .service-picker-list { gap: 12px; grid-template-columns: repeat(2, minmax(0, 1fr)); max-height: calc(100vh - 290px); }
  .service-picker-list ::v-deep .el-checkbox { min-height: 40px; }
  .detail-summary, .log-heading { align-items: flex-start; flex-direction: column; gap: 10px; }
  .release-log-output { max-height: 40vh; }
  .jenkins-console-output { min-height: 48vh; max-height: 62vh; }
}

@media (max-width: 390px) {
  .template-actions, .release-actions { grid-template-columns: 1fr; }
}

@media (max-width: 600px) {
  .service-picker-list { grid-template-columns: 1fr; }
}
</style>

<style>
@media (max-width: 991px) {
  .release-mobile-dialog { margin: 12px auto !important; width: calc(100% - 24px) !important; }
  .release-mobile-dialog .el-dialog__body { padding: 16px; }
  .release-mobile-dialog .el-dialog__footer { padding: 10px 16px 16px; }
  .release-mobile-dialog .service-picker-toolbar { align-items: stretch; flex-wrap: wrap; }
  .release-mobile-dialog .service-search { flex-basis: 100%; }
  .release-mobile-dialog .service-picker-toolbar > .el-button { width: 100%; }
  .release-precheck-dialog .el-dialog__footer { display: flex; flex-wrap: wrap; gap: 10px; justify-content: flex-end; }
  .release-precheck-dialog .el-dialog__footer .el-button { margin-left: 0; min-height: 40px; }
  .release-precheck-dialog .el-dialog__footer .el-button:last-child { flex: 1 1 100%; height: auto; line-height: 18px; white-space: normal; }
  .release-mobile-message-box { width: calc(100% - 32px); }
}
</style>
