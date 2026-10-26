<template>
  <div class="page-shell backend-status-page">
    <div class="page-heading"><div><h2>后端发布状态</h2><p>查询当天发布服务的实时 Kubernetes 运行状态</p></div><el-button icon="el-icon-refresh" :loading="loading" @click="load">刷新</el-button></div>
    <div class="page-toolbar status-toolbar">
      <el-date-picker v-model="query.date_range" type="daterange" value-format="yyyy-MM-dd" range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" :clearable="false" @change="search" />
      <el-select v-model="query.environment" placeholder="环境" @change="search"><el-option label="预发环境" value="pre" /><el-option label="生产环境" value="prod" /><el-option label="全部环境" value="" /></el-select>
      <el-input v-model="query.keyword" clearable placeholder="服务名称" @keyup.enter.native="search" />
      <el-button type="primary" icon="el-icon-search" @click="search">查询</el-button>
    </div>
    <div class="summary-strip"><span>今日服务 <b>{{ total }}</b></span><span class="summary-success">本页健康 <b>{{ summary.healthy }}</b></span><span class="summary-pending">发布中 <b>{{ summary.deploying }}</b></span><span class="summary-danger">异常 <b>{{ summary.abnormal + summary.other }}</b></span></div>
    <el-table v-loading="loading" :data="items" class="data-table" empty-text="所选日期范围内暂无后端发布服务">
      <el-table-column prop="service_name" label="服务名称" min-width="190" show-overflow-tooltip />
      <el-table-column label="环境" min-width="95" align="center"><template slot-scope="{ row }"><el-tag size="mini" :type="row.environment === 'prod' ? 'danger' : 'primary'">{{ row.environment === 'prod' ? '生产' : '预发' }}</el-tag></template></el-table-column>
      <el-table-column prop="batch_no" label="最近批次" min-width="140" align="center" />
      <el-table-column prop="release_count" label="发布次数" min-width="100" align="center" />
      <el-table-column prop="published_time" label="最后发布时间" min-width="175" align="center" />
      <el-table-column label="当前镜像" min-width="260"><template slot-scope="{ row }"><div v-if="row.current_image" class="image-cell"><el-tooltip :content="row.current_image" placement="top-start"><span class="image-value">{{ row.current_image }}</span></el-tooltip><el-tooltip content="复制完整镜像地址" placement="top"><el-button class="copy-image-button" type="text" icon="el-icon-document-copy" @click="copyImage(row.current_image)" /></el-tooltip></div><span v-else>-</span></template></el-table-column>
      <el-table-column label="副本就绪" min-width="115" align="center"><template slot-scope="{ row }">{{ row.available_replicas }}/{{ row.desired_replicas }}</template></el-table-column>
      <el-table-column label="Pod 就绪" min-width="105" align="center"><template slot-scope="{ row }">{{ row.ready_pods }}/{{ row.pod_count }}</template></el-table-column>
      <el-table-column prop="restart_count" label="重启" min-width="80" align="center" />
      <el-table-column label="当前状态" min-width="115" align="center"><template slot-scope="{ row }"><el-tooltip :content="row.health_detail" placement="top"><el-tag size="mini" :type="row.health_type">{{ row.health_label }}</el-tag></el-tooltip></template></el-table-column>
      <el-table-column prop="check_time" label="检查时间" min-width="175" align="center" />
      <el-table-column label="操作" width="95" fixed="right" align="center"><template slot-scope="{ row }"><el-button type="text" @click="showPods(row)">Pod 明细</el-button></template></el-table-column>
    </el-table>
    <div class="backend-mobile-list">
      <article v-for="(row, index) in items" :key="`${row.service_name}-${row.environment}-${index}`" class="backend-mobile-card">
        <div class="backend-mobile-card-head"><strong>{{ row.service_name }}</strong><el-tag size="mini" :type="row.health_type">{{ row.health_label }}</el-tag></div>
        <p class="backend-mobile-health">{{ row.health_detail || '-' }}</p>
        <dl><div><dt>环境 / 批次</dt><dd>{{ row.environment === 'prod' ? '生产' : '预发' }} · {{ row.batch_no || '-' }}</dd></div><div><dt>副本 / Pod</dt><dd>{{ row.available_replicas }}/{{ row.desired_replicas }} · {{ row.ready_pods }}/{{ row.pod_count }}</dd></div><div><dt>最后发布</dt><dd>{{ row.published_time || '-' }}</dd></div><div><dt>当前镜像</dt><dd>{{ row.current_image || '-' }}</dd></div></dl>
        <el-button type="primary" plain @click="showPods(row)">Pod 明细</el-button>
      </article>
      <p v-if="!loading && !items.length" class="backend-mobile-empty">所选日期范围内暂无后端发布服务</p>
    </div>
    <pagination v-show="total" class="backend-pagination" :total="total" :page.sync="query.page" :limit.sync="query.limit" @pagination="load" />
    <el-dialog :title="`${selected.service_name || ''} - Pod 明细`" :visible.sync="podVisible" width="1040px" custom-class="backend-pod-dialog" append-to-body @close="stopPodRefresh"><div class="pod-summary"><div><div>{{ selected.environment === 'prod' ? '生产环境' : '预发环境' }} · {{ selected.health_label || '-' }} · {{ selected.health_detail || '-' }}</div><div class="pod-count-summary">当前 Pod {{ selected.pod_count || 0 }} 个 · Pod 就绪 {{ selected.ready_pods || 0 }}/{{ selected.pod_count || 0 }} · 新版本副本 {{ selected.updated_replicas || 0 }}/{{ selected.desired_replicas || 0 }} · 可用副本 {{ selected.available_replicas || 0 }}/{{ selected.desired_replicas || 0 }} · 每 20 秒自动刷新</div></div><el-button size="mini" icon="el-icon-refresh" :loading="podLoading" @click="refreshPods">刷新</el-button></div><el-table v-loading="podLoading" :data="selected.pods || []" max-height="420" class="data-table compact-table" empty-text="暂无匹配 Pod"><el-table-column prop="name" label="Pod 名称" min-width="260" show-overflow-tooltip /><el-table-column label="就绪" width="90" align="center"><template slot-scope="{ row }"><el-tag size="mini" :type="row.ready ? 'success' : 'warning'">{{ row.ready ? 'Ready' : 'NotReady' }}</el-tag></template></el-table-column><el-table-column prop="phase" label="状态" width="100" align="center" /><el-table-column prop="running_time" label="运行时长" width="100" align="center" /><el-table-column prop="restart_count" label="重启次数" width="100" align="center" /><el-table-column prop="image" label="镜像" min-width="220" show-overflow-tooltip /><el-table-column label="原因" min-width="160" show-overflow-tooltip><template slot-scope="{ row }">{{ row.reason || '-' }}</template></el-table-column><el-table-column label="操作" width="80" fixed="right" align="center"><template slot-scope="{ row }"><el-button type="text" icon="el-icon-document" @click="openPodLogs(row)">日志</el-button></template></el-table-column></el-table><div v-loading="podLoading" class="backend-mobile-pod-list"><article v-for="pod in selected.pods || []" :key="pod.name" class="backend-mobile-pod-card"><strong>{{ pod.name }}</strong><el-tag size="mini" :type="pod.ready ? 'success' : 'warning'">{{ pod.ready ? 'Ready' : 'NotReady' }}</el-tag><p>{{ pod.phase || '-' }} · 运行 {{ pod.running_time || '-' }} · 重启 {{ pod.restart_count || 0 }} 次</p><p>{{ pod.image || '-' }}</p><p v-if="pod.reason">{{ pod.reason }}</p><el-button type="text" icon="el-icon-document" @click="openPodLogs(pod)">查看日志</el-button></article><p v-if="!podLoading && !(selected.pods || []).length">暂无匹配 Pod</p></div><div slot="footer"><el-button @click="podVisible = false">关闭</el-button></div></el-dialog>
    <el-dialog :title="`${logPod.name || ''} - 容器日志`" :visible.sync="logVisible" width="92%" top="3vh" custom-class="backend-log-dialog" append-to-body @close="closePodLogs"><div class="pod-log-toolbar"><el-select v-model="logQuery.container" placeholder="选择容器" :disabled="logLoading"><el-option v-for="container in logPod.containers || []" :key="container" :label="container" :value="container" /></el-select><el-select v-model="logQuery.tail_lines" :disabled="logLoading"><el-option :value="100" label="最近 100 行" /><el-option :value="200" label="最近 200 行" /><el-option :value="500" label="最近 500 行" /><el-option :value="1000" label="最近 1000 行" /></el-select><el-button icon="el-icon-refresh" :loading="logLoading" @click="loadPodLogs">刷新</el-button></div><el-input v-model="logKeyword" clearable prefix-icon="el-icon-search" placeholder="搜索日志内容" class="pod-log-search"><span v-if="logKeyword" slot="suffix" class="log-match-count">{{ matchedLogLineCount }} 行</span></el-input><pre v-loading="logLoading" class="pod-log-output" v-html="highlightedLogContent || '暂无日志'" /><div slot="footer"><el-button @click="logVisible = false">关闭</el-button></div></el-dialog>
  </div>
</template>

<script>
import Pagination from '@/components/Pagination'
import { getBackendServicePods, getBackendServiceStatus } from '@/api/release'
import { getPodLogs } from '@/api/k8s'

const today = () => {
  const value = new Date()
  const month = String(value.getMonth() + 1).padStart(2, '0')
  const day = String(value.getDate()).padStart(2, '0')
  return `${value.getFullYear()}-${month}-${day}`
}

export default {
  components: { Pagination },
  data() {
    return {
      loading: false,
      items: [],
      total: 0,
      summary: { healthy: 0, deploying: 0, abnormal: 0, other: 0 },
      refreshTimer: null,
      podRefreshTimer: null,
      podRequestId: 0,
      podVisible: false,
      podLoading: false,
      selected: {},
      logVisible: false,
      logLoading: false,
      logRequestId: 0,
      logPod: {},
      logContent: '',
      logKeyword: '',
      logQuery: { container: '', tail_lines: 200 },
      query: { page: 1, limit: 20, date_range: [today(), today()], environment: 'pre', keyword: '' }
    }
  },
  computed: {
    filteredLogContent() {
      const keyword = this.logKeyword.trim().toLowerCase()
      if (!keyword) return this.logContent
      return this.logContent.split('\n').filter(line => line.toLowerCase().includes(keyword)).join('\n')
    },
    matchedLogLineCount() {
      const keyword = this.logKeyword.trim()
      if (!keyword) return 0
      return this.filteredLogContent ? this.filteredLogContent.split('\n').length : 0
    },
    highlightedLogContent() {
      const content = this.filteredLogContent
      const keyword = this.logKeyword.trim()
      if (!content) return ''
      if (!keyword) return this.escapeHtml(content)

      const lowerKeyword = keyword.toLowerCase()
      const lowerContent = content.toLowerCase()
      let position = 0
      let index = lowerContent.indexOf(lowerKeyword, position)
      let html = ''
      while (index !== -1) {
        html += this.escapeHtml(content.slice(position, index))
        html += `<mark>${this.escapeHtml(content.slice(index, index + keyword.length))}</mark>`
        position = index + keyword.length
        index = lowerContent.indexOf(lowerKeyword, position)
      }
      return html + this.escapeHtml(content.slice(position))
    }
  },
  created() { this.load() },
  beforeDestroy() { clearTimeout(this.refreshTimer); this.stopPodRefresh(); this.closePodLogs() },
  methods: {
    escapeHtml(value) {
      return value.replace(/[&<>'"]/g, character => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        "'": '&#39;',
        '"': '&quot;'
      }[character]))
    },
    load() {
      this.loading = true
      const [startDate, endDate] = this.query.date_range || []
      getBackendServiceStatus({ page: this.query.page, page_size: this.query.limit, start_date: startDate, end_date: endDate, environment: this.query.environment, keyword: this.query.keyword }).then(res => {
        this.items = res.data.items || []
        this.total = res.data.total || 0
        this.summary = res.data.summary || { healthy: 0, deploying: 0, abnormal: 0, other: 0 }
        this.scheduleRefresh()
      }).finally(() => { this.loading = false })
    },
    scheduleRefresh() {
      clearTimeout(this.refreshTimer)
      if (this.items.some(item => item.health_status === 'deploying')) this.refreshTimer = setTimeout(this.load, 10000)
    },
    search() { this.query.page = 1; this.load() },
    copyImage(value) {
      const input = document.createElement('textarea')
      input.value = value
      input.setAttribute('readonly', '')
      input.style.position = 'fixed'
      input.style.opacity = '0'
      document.body.appendChild(input)
      input.select()
      const copied = document.execCommand('copy')
      document.body.removeChild(input)
      this.$message[copied ? 'success' : 'error'](copied ? '镜像地址已复制' : '复制失败，请手工复制')
    },
    openPodLogs(row) {
      this.logPod = row
      this.logQuery = { container: (row.containers || [])[0] || '', tail_lines: 200 }
      this.logKeyword = ''
      this.logContent = ''
      this.logVisible = true
      this.loadPodLogs()
    },
    closePodLogs() {
      this.logRequestId += 1
      this.logLoading = false
    },
    loadPodLogs() {
      if (!this.logPod.name || !this.selected.environment) return
      const requestId = ++this.logRequestId
      const podName = this.logPod.name
      const environment = this.selected.environment
      const container = this.logQuery.container
      this.logLoading = true
      getPodLogs(environment, podName, this.logQuery).then(res => {
        if (requestId !== this.logRequestId || this.logPod.name !== podName || this.selected.environment !== environment || this.logQuery.container !== container) return
        this.logContent = res.data.content || ''
      }).finally(() => { if (requestId === this.logRequestId) this.logLoading = false })
    },
    showPods(row) { this.stopPodRefresh(); this.selected = { ...row }; this.podVisible = true; this.refreshPods() },
    refreshPods() {
      if (!this.selected.service_name || !this.selected.environment) return
      const requestId = ++this.podRequestId
      const serviceName = this.selected.service_name
      const environment = this.selected.environment
      const expectedImage = this.selected.target_image || ''
      this.podLoading = true
      getBackendServicePods({ environment, service_name: serviceName, expected_image: expectedImage }).then(res => {
        const refreshed = res.data || {}
        if (requestId !== this.podRequestId || refreshed.environment !== environment || refreshed.service_name !== serviceName) return
        this.selected = { ...this.selected, ...refreshed }
        const index = this.items.findIndex(item => item.environment === refreshed.environment && item.service_name === refreshed.service_name)
        if (index >= 0) this.$set(this.items, index, { ...this.items[index], ...refreshed })
        this.refreshSummary()
      }).finally(() => { if (requestId === this.podRequestId) { this.podLoading = false; this.schedulePodRefresh() } })
    },
    schedulePodRefresh() {
      clearTimeout(this.podRefreshTimer)
      if (this.podVisible && this.selected.service_name && this.selected.environment) this.podRefreshTimer = setTimeout(this.refreshPods, 20000)
    },
    stopPodRefresh() { clearTimeout(this.podRefreshTimer); this.podRefreshTimer = null; this.podRequestId += 1 },
    refreshSummary() {
      const summary = { healthy: 0, deploying: 0, abnormal: 0, other: 0 }
      this.items.forEach(item => {
        if (item.health_status in summary) summary[item.health_status] += 1
        else summary.other += 1
      })
      this.summary = summary
    }
  }
}
</script>

<style scoped>
.status-toolbar ::v-deep .el-date-editor { width: 260px; }.summary-strip { align-items: center; border-bottom: 1px solid #e7edf5; color: #66758c; display: flex; gap: 28px; margin: 0 0 16px; padding: 0 0 14px; }.summary-strip b { color: #253858; font-size: 18px; margin-left: 4px; }.summary-success b { color: #52a63a; }.summary-danger b { color: #e05252; }.summary-pending b { color: #d68a25; }.pod-summary { align-items: flex-start; color: #66758c; display: flex; justify-content: space-between; margin-bottom: 14px; }.pod-count-summary { color: #8492a6; font-size: 13px; line-height: 22px; margin-top: 4px; }.image-cell { align-items: center; display: flex; gap: 4px; min-width: 0; }.image-value { cursor: default; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.copy-image-button { flex: 0 0 auto; padding: 0; }.pod-log-toolbar { align-items: center; display: flex; gap: 12px; margin-bottom: 12px; }.pod-log-toolbar .el-select { width: 170px; }.pod-log-search { margin-bottom: 10px; }.pod-log-output { background: #222f35; border-radius: 4px; color: #e7edf4; font-family: Consolas, 'Courier New', monospace; font-size: 13px; height: clamp(420px, calc(100vh - 270px), 800px); line-height: 1.7; margin: 0; overflow: auto; padding: 18px 20px; white-space: pre-wrap; word-break: break-word; }.log-match-count { align-items: center; color: #7b879c; display: inline-flex; font-size: 12px; height: 28px; margin: 5px 8px 0 0; }.pod-log-output ::v-deep mark { background: #ffd666; border-radius: 2px; color: #2f3745; font-weight: 700; padding: 1px 2px; }.backend-mobile-list, .backend-mobile-pod-list { display: none; }
@media (max-width: 991px) {
  .backend-status-page { padding: 16px; }
  .backend-status-page .page-heading { align-items: flex-start; flex-direction: column; gap: 12px; }
  .backend-status-page .page-heading > .el-button { min-height: 40px; width: 100%; }
  .status-toolbar { align-items: stretch; flex-direction: column; }
  .status-toolbar ::v-deep .el-date-editor, .status-toolbar ::v-deep .el-select, .status-toolbar ::v-deep .el-input, .status-toolbar > .el-button { width: 100%; }
  .status-toolbar > .el-button { min-height: 40px; }
  .summary-strip { flex-wrap: wrap; gap: 10px 20px; }
  .backend-status-page > .data-table { display: none; }
  .backend-mobile-list { display: grid; gap: 10px; }
  .backend-mobile-card { background: #fff; border: 1px solid #e7edf5; border-radius: 6px; min-width: 0; padding: 14px; }
  .backend-mobile-card-head { align-items: flex-start; display: flex; gap: 12px; justify-content: space-between; }
  .backend-mobile-card-head strong { color: #253858; min-width: 0; overflow-wrap: anywhere; }
  .backend-mobile-card-head .el-tag { flex: 0 0 auto; }
  .backend-mobile-health { color: #8492a6; font-size: 12px; overflow-wrap: anywhere; }
  .backend-mobile-card dl { color: #52657f; display: grid; gap: 8px; font-size: 13px; margin: 12px 0; }
  .backend-mobile-card dl div { display: grid; gap: 8px; grid-template-columns: 86px minmax(0, 1fr); }
  .backend-mobile-card dt { color: #8492a6; }
  .backend-mobile-card dd { margin: 0; overflow-wrap: anywhere; }
  .backend-mobile-card > .el-button { min-height: 40px; width: 100%; }
  .backend-mobile-empty { color: #8492a6; text-align: center; }
  .backend-pagination { margin-top: 16px; }
  .backend-pagination ::v-deep .el-pagination__sizes, .backend-pagination ::v-deep .el-pagination__jump { display: none; }
  .backend-pagination ::v-deep .el-pagination { padding: 0; white-space: normal; }
  .backend-pagination ::v-deep .el-pagination__total { display: block; margin-bottom: 8px; }
  .pod-summary { flex-direction: column; gap: 10px; overflow-wrap: anywhere; }
  .pod-log-toolbar { align-items: stretch; flex-direction: column; }
  .pod-log-toolbar .el-select { width: 100%; }
  .backend-mobile-pod-list { display: grid; gap: 10px; }
  .backend-mobile-pod-card { border: 1px solid #e7edf5; border-radius: 6px; min-width: 0; padding: 12px; }
  .backend-mobile-pod-card strong, .backend-mobile-pod-card p { overflow-wrap: anywhere; }
  .backend-mobile-pod-card .el-tag { margin-left: 8px; }
  .backend-mobile-pod-card p { color: #52657f; font-size: 12px; line-height: 1.5; margin: 8px 0; }
  .backend-mobile-pod-list > p { color: #8492a6; text-align: center; }
  .pod-log-output { height: min(50vh, 460px); }
}
</style>

<style>
@media (max-width: 991px) {
  .backend-pod-dialog, .backend-log-dialog { margin: 12px auto !important; width: calc(100% - 24px) !important; }
  .backend-pod-dialog .el-dialog__body, .backend-log-dialog .el-dialog__body { max-height: calc(100vh - 130px); overflow-y: auto; padding: 16px; }
  .backend-pod-dialog .data-table { display: none; }
  .backend-pod-dialog .el-dialog__title, .backend-log-dialog .el-dialog__title { display: inline-block; max-width: calc(100% - 30px); overflow-wrap: anywhere; }
}
</style>
