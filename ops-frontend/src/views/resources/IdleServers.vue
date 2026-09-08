<template>
  <div class="page-shell">
    <div class="page-heading">
      <div><h2>闲置主机发现</h2><p>基于最近 30 天平均利用率 &lt;= 30% 识别低利用率主机</p></div>
      <div>
        <el-button :loading="syncing" icon="el-icon-refresh" @click="sync">同步监控数据</el-button>
        <el-button icon="el-icon-refresh" @click="refresh">刷新</el-button>
      </div>
    </div>
    <div class="page-toolbar idle-toolbar">
      <el-radio-group v-model="activeMode" size="small" @change="changeMode">
        <el-radio-button label="memory">按内存判定</el-radio-button>
        <el-radio-button label="cpu">按 CPU 判定</el-radio-button>
        <el-radio-button label="missing">监控数据缺失</el-radio-button>
      </el-radio-group>
    </div>
    <template v-if="activeMode !== 'missing'">
      <el-table v-loading="loading" :data="items" class="data-table" empty-text="暂无符合条件的闲置主机">
        <el-table-column prop="name" label="主机名称" min-width="150" show-overflow-tooltip />
        <el-table-column prop="instance_id" label="实例 ID" min-width="180" show-overflow-tooltip />
        <el-table-column prop="private_ip" label="私网 IP" min-width="130" />
        <el-table-column prop="cpu_usage_avg" label="30天平均 CPU" width="140"><template slot-scope="{ row }">{{ formatPercent(row.cpu_usage_avg) }}</template></el-table-column>
        <el-table-column prop="memory_usage_avg" label="30天平均内存" width="150"><template slot-scope="{ row }">{{ formatPercent(row.memory_usage_avg) }}</template></el-table-column>
        <el-table-column label="命中条件" width="130"><template slot-scope="{ row }">{{ criteriaLabel(row.trigger_criteria) }}</template></el-table-column>
        <el-table-column label="处理状态" width="110"><template slot-scope="{ row }"><el-tag size="mini" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="最后采集时间" width="175"><template slot-scope="{ row }">{{ row.metric_sample_time || row.metric_update_time || '-' }}</template></el-table-column>
        <el-table-column label="操作" width="110" fixed="right"><template slot-scope="{ row }"><el-button v-if="row.status === 'pending'" type="text" @click="confirm(row)">确认闲置</el-button><span v-else>-</span></template></el-table-column>
      </el-table>
      <pagination v-show="total" :total="total" :page.sync="query.page" :limit.sync="query.limit" @pagination="load" />
    </template>
    <section v-else class="missing-metric-section">
      <div class="section-heading"><div><h3>监控数据缺失</h3><span>缺少 CPU 或内存监控数据的主机，不能判定为闲置</span></div><el-button size="small" icon="el-icon-refresh" @click="loadMissingMetrics">刷新</el-button></div>
      <el-table v-loading="missingLoading" :data="missingItems" class="data-table compact-table" empty-text="当前没有缺失监控数据的主机">
        <el-table-column prop="name" label="主机名称" min-width="170" show-overflow-tooltip />
        <el-table-column prop="instance_id" label="实例 ID" min-width="180" show-overflow-tooltip />
        <el-table-column prop="private_ip" label="私网 IP" min-width="130" />
        <el-table-column label="CPU 监控" width="150"><template slot-scope="{ row }"><span v-if="row.cpu_sample_count">{{ formatPercent(row.cpu_usage_avg) }}（{{ row.cpu_sample_count }} 样本）</span><el-tag v-else size="mini" type="danger">暂无 CPU 数据</el-tag></template></el-table-column>
        <el-table-column label="内存监控" width="160"><template slot-scope="{ row }"><span v-if="row.memory_sample_count">{{ formatPercent(row.memory_usage_avg) }}（{{ row.memory_sample_count }} 样本）</span><el-tag v-else size="mini" type="danger">暂无内存数据</el-tag></template></el-table-column>
        <el-table-column prop="sample_time" label="最近采样时间" width="175" />
      </el-table>
    </section>
  </div>
</template>

<script>
import Pagination from '@/components/Pagination'
import { confirmIdleServer, getIdleServers, getMissingIdleMetrics, syncIdleServers } from '@/api/resource'

export default {
  components: { Pagination },
  data() {
    return {
      loading: false,
      syncing: false,
      items: [],
      total: 0,
      missingLoading: false,
      missingItems: [],
      activeMode: 'memory',
      query: { page: 1, limit: 20, criterion: 'memory' }
    }
  },
  created() { this.load(); this.loadMissingMetrics() },
  methods: {
    load() {
      this.loading = true
      getIdleServers({ page: this.query.page, page_size: this.query.limit, criterion: this.query.criterion }).then(res => {
        this.items = res.data.items || []
        this.total = res.data.total || 0
      }).finally(() => { this.loading = false })
    },
    loadMissingMetrics() {
      this.missingLoading = true
      getMissingIdleMetrics().then(res => { this.missingItems = res.data.items || [] }).finally(() => { this.missingLoading = false })
    },
    changeMode(mode) {
      if (mode === 'missing') {
        this.loadMissingMetrics()
        return
      }
      this.query.criterion = mode
      this.query.page = 1
      this.load()
    },
    refresh() {
      if (this.activeMode === 'missing') {
        this.loadMissingMetrics()
        return
      }
      this.load()
    },
    sync() {
      this.syncing = true
      syncIdleServers().then(res => {
        this.$message.success(res.msg)
        setTimeout(() => { this.load(); this.loadMissingMetrics() }, 1500)
      }).finally(() => { this.syncing = false })
    },
    confirm(row) {
      this.$confirm(`确认 ${row.name || row.instance_id} 为闲置主机？确认后 30 天内将从 CPU 和内存页面同时隐藏。`, '确认闲置').then(() => confirmIdleServer(row.id)).then(() => {
        this.$message.success('已确认闲置')
        this.load()
      }).catch(() => {})
    },
    formatPercent(value) { return `${Number(value || 0).toFixed(2)}%` },
    criteriaLabel(value) {
      const labels = { cpu: 'CPU', memory: '内存' }
      return (value || '').split(',').filter(Boolean).map(item => labels[item] || item).join('、') || '-'
    },
    statusLabel(value) { return ({ pending: '待确认', confirmed: '已确认', resolved: '已恢复', incomplete: '数据不完整' })[value] || value },
    statusType(value) { return ({ pending: 'warning', confirmed: 'success', resolved: 'info', incomplete: 'danger' })[value] || 'info' }
  }
}
</script>

<style scoped>
.idle-toolbar { align-items: center; gap: 24px; }
.missing-metric-section { margin-top: 18px; }
.section-heading { align-items: center; display: flex; justify-content: space-between; margin-bottom: 14px; }
.section-heading h3 { color: #253858; font-size: 16px; font-weight: 600; margin: 0 0 4px; }
.section-heading span { color: #8492a6; font-size: 13px; }
</style>
