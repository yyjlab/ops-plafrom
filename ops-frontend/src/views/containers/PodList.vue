<template>
  <div class="page-shell">
    <div class="page-heading"><div><h2>{{ title }}</h2><p>查看当前环境的 Pod 运行状态</p></div><el-button icon="el-icon-refresh" @click="load">刷新</el-button></div>
    <div class="page-toolbar">
      <el-input v-model="query.application" clearable placeholder="应用名称" @keyup.enter.native="load" />
      <el-select v-model="query.status" clearable placeholder="Pod 状态"><el-option label="Running" value="Running" /><el-option label="Pending" value="Pending" /><el-option label="Failed" value="Failed" /></el-select>
      <el-button type="primary" icon="el-icon-search" @click="load">查询</el-button>
    </div>
    <el-table v-loading="loading" :data="pagedItems" row-key="name" class="data-table" empty-text="暂无 Pod 数据">
      <el-table-column prop="name" label="Pod 名称" min-width="280" show-overflow-tooltip />
      <el-table-column prop="application" label="应用" min-width="180" show-overflow-tooltip />
      <el-table-column label="状态" width="110"><template slot-scope="{ row }"><el-tag :type="statusType(row.status)" size="small">{{ row.status }}</el-tag></template></el-table-column>
      <el-table-column prop="restart_count" label="重启次数" width="100" align="center" />
      <el-table-column label="节点 IP" width="150"><template slot-scope="{ row }">{{ row.node_ip || row.node || '-' }}</template></el-table-column>
      <el-table-column prop="cpu_resources" label="CPU Request / Limit" min-width="190" show-overflow-tooltip />
      <el-table-column prop="memory_resources" label="内存 Request / Limit" min-width="190" show-overflow-tooltip />
      <el-table-column prop="running_time" label="运行时长" width="110" />
      <el-table-column prop="images" label="镜像" min-width="300" show-overflow-tooltip><template slot-scope="{ row }">{{ (row.images || []).join(', ') }}</template></el-table-column>
      <el-table-column label="操作" width="90" fixed="right" align="center"><template slot-scope="{ row }"><el-button type="text" icon="el-icon-document" @click="openLogs(row)">日志</el-button></template></el-table-column>
    </el-table>
    <pagination v-show="items.length" :total="items.length" :page.sync="query.page" :limit.sync="query.limit" @pagination="handlePagination" />
    <el-dialog :title="`${selectedPod.name || ''} - 容器日志`" :visible.sync="logVisible" width="92%" top="3vh" append-to-body>
      <div class="pod-log-toolbar">
        <el-select v-model="logQuery.container" placeholder="选择容器" :disabled="logLoading">
          <el-option v-for="container in selectedPod.containers || []" :key="container" :label="container" :value="container" />
        </el-select>
        <el-select v-model="logQuery.tail_lines" :disabled="logLoading">
          <el-option :value="100" label="最近 100 行" />
          <el-option :value="200" label="最近 200 行" />
          <el-option :value="500" label="最近 500 行" />
          <el-option :value="1000" label="最近 1000 行" />
        </el-select>
        <el-button icon="el-icon-refresh" :loading="logLoading" @click="loadLogs">刷新</el-button>
      </div>
      <el-input v-model="logKeyword" clearable prefix-icon="el-icon-search" placeholder="搜索日志内容" class="pod-log-search">
        <span v-if="logKeyword" slot="suffix" class="log-match-count">{{ matchedLineCount }} 行</span>
      </el-input>
      <pre v-loading="logLoading" class="pod-log-output" v-html="highlightedLogContent || '暂无日志'" />
    </el-dialog>
  </div>
</template>

<script>
import { getPodLogs, getPods } from '@/api/k8s'
import Pagination from '@/components/Pagination'

export default {
  components: { Pagination },
  props: {
    environment: { type: String, required: true },
    title: { type: String, required: true }
  },
  data() {
    return {
      loading: false,
      items: [],
      query: { application: '', status: '', page: 1, limit: 20 },
      logVisible: false,
      logLoading: false,
      selectedPod: {},
      logContent: '',
      logKeyword: '',
      logQuery: { container: '', tail_lines: 200 }
    }
  },
  computed: {
    pagedItems() {
      const start = (this.query.page - 1) * this.query.limit
      return this.items.slice(start, start + this.query.limit)
    },
    filteredLogContent() {
      const keyword = this.logKeyword.trim().toLowerCase()
      if (!keyword) return this.logContent
      return this.logContent.split('\n').filter(line => line.toLowerCase().includes(keyword)).join('\n')
    },
    matchedLineCount() {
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
      const params = { application: this.query.application, status: this.query.status }
      getPods(this.environment, params).then(res => {
        this.items = res.data.items || []
        this.query.page = 1
      }).finally(() => { this.loading = false })
    },
    handlePagination({ page, limit }) {
      this.query.page = page
      this.query.limit = limit
    },
    openLogs(row) {
      this.selectedPod = row
      this.logQuery = { container: (row.containers || [])[0] || '', tail_lines: 200 }
      this.logKeyword = ''
      this.logContent = ''
      this.logVisible = true
      this.loadLogs()
    },
    loadLogs() {
      this.logLoading = true
      getPodLogs(this.environment, this.selectedPod.name, this.logQuery).then(res => {
        this.logContent = res.data.content || ''
      }).finally(() => { this.logLoading = false })
    },
    statusType(status) { return status === 'Running' ? 'success' : status === 'Pending' ? 'warning' : 'danger' }
  }
}
</script>

<style lang="scss" scoped>
.pod-log-toolbar { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }
.pod-log-toolbar .el-select { width: 170px; }
.pod-log-search { margin-bottom: 10px; }
.pod-log-output { height: clamp(420px, calc(100vh - 270px), 800px); margin: 0; overflow: auto; padding: 18px 20px; border-radius: 4px; background: #222f35; color: #e7edf4; font-family: Consolas, 'Courier New', monospace; font-size: 13px; line-height: 1.7; white-space: pre-wrap; word-break: break-word; }
.log-match-count { display: inline-flex; align-items: center; height: 28px; margin: 5px 8px 0 0; color: #7b879c; font-size: 12px; }
.pod-log-output ::v-deep mark { padding: 1px 2px; border-radius: 2px; background: #ffd666; color: #2f3745; font-weight: 700; }
</style>
