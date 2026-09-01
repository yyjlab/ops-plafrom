<template>
  <div class="page-shell">
    <div class="page-heading"><div><h2>发布看板</h2><p>查看预发和生产环境的应用发布记录</p></div><el-button icon="el-icon-refresh" @click="load">刷新</el-button></div>
    <div class="page-toolbar dashboard-toolbar">
      <el-date-picker v-model="query.date_range" type="daterange" value-format="yyyy-MM-dd" range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" :clearable="false" @change="search" />
      <el-select v-model="query.environment" clearable placeholder="环境" @change="search"><el-option label="预发环境" value="pre" /><el-option label="生产环境" value="prod" /></el-select>
      <el-select v-model="query.release_type" clearable placeholder="类型" @change="search"><el-option label="前端" value="frontend" /><el-option label="后端" value="backend" /></el-select>
      <el-input v-model="query.keyword" clearable placeholder="服务名称" @keyup.enter.native="search" />
      <el-button type="primary" icon="el-icon-search" @click="search">查询</el-button>
    </div>
    <div class="summary-strip"><span>最新发布服务 <b>{{ total }}</b></span><span class="summary-success">已完成 <b>{{ summary.completed }}</b></span><span class="summary-danger">失败 <b>{{ summary.failed }}</b></span><span class="summary-pending">执行中/已触发 <b>{{ summary.processing }}</b></span><span>已停止 <b>{{ summary.stopped }}</b></span></div>
    <el-table v-loading="loading" :data="items" class="data-table" empty-text="所选日期范围内暂无发布记录">
      <el-table-column prop="service_name" label="服务名称" min-width="260" show-overflow-tooltip />
      <el-table-column label="环境" min-width="120" align="center"><template slot-scope="{ row }"><el-tag size="mini" :type="row.environment === 'prod' ? 'danger' : 'primary'">{{ row.environment === 'prod' ? '生产' : '预发' }}</el-tag></template></el-table-column>
      <el-table-column label="类型" min-width="110" align="center"><template slot-scope="{ row }">{{ row.release_type === 'frontend' ? '前端' : '后端' }}</template></el-table-column>
      <el-table-column prop="published_time" label="发布时间" min-width="180" align="center" />
      <el-table-column label="结果" min-width="120" align="center"><template slot-scope="{ row }"><el-tag size="mini" :type="row.result_type">{{ row.result_label }}</el-tag></template></el-table-column>
      <el-table-column prop="publisher" label="发布人" min-width="130" align="center" />
      <el-table-column prop="batch_no" label="批次号" min-width="140" align="center" />
    </el-table>
    <pagination v-show="total" :total="total" :page.sync="query.page" :limit.sync="query.limit" @pagination="load" />
  </div>
</template>

<script>
import Pagination from '@/components/Pagination'
import { getReleaseDashboard } from '@/api/release'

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
      summary: { completed: 0, failed: 0, processing: 0, stopped: 0 },
      query: { page: 1, limit: 20, date_range: [today(), today()], environment: '', release_type: '', keyword: '' }
    }
  },
  created() { this.load() },
  methods: {
    load() {
      this.loading = true
      const [startDate, endDate] = this.query.date_range || []
      getReleaseDashboard({ page: this.query.page, page_size: this.query.limit, start_date: startDate, end_date: endDate, environment: this.query.environment, release_type: this.query.release_type, keyword: this.query.keyword }).then(res => {
        this.items = res.data.items || []
        this.total = res.data.total || 0
        this.summary = res.data.summary || { completed: 0, failed: 0, processing: 0, stopped: 0 }
      }).finally(() => { this.loading = false })
    },
    search() { this.query.page = 1; this.load() }
  }
}
</script>

<style scoped>
.dashboard-toolbar ::v-deep .el-date-editor { width: 260px; }.summary-strip { align-items: center; border-bottom: 1px solid #e7edf5; color: #66758c; display: flex; gap: 28px; margin: 0 0 16px; padding: 0 0 14px; }.summary-strip b { color: #253858; font-size: 18px; margin-left: 4px; }.summary-success b { color: #52a63a; }.summary-danger b { color: #e05252; }.summary-pending b { color: #d68a25; }@media (max-width: 900px) { .summary-strip { flex-wrap: wrap; gap: 10px 20px; } }
</style>
