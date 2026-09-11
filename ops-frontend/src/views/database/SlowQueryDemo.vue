<template>
  <div class="page-shell slow-query-page">
    <div class="page-heading slow-query-heading">
      <div>
        <div class="title-line">
          <h2>慢 SQL 治理</h2>
          <el-tag size="mini" type="warning" effect="plain">演示数据</el-tag>
        </div>
        <p>按 SQL 指纹聚合华为云 LTS 慢日志，帮助开发定位高频问题，帮助 DBA 判断资源风险</p>
      </div>
      <div class="heading-actions">
        <div class="freshness">
          <span>数据范围：截至 2026-09-10 23:59</span>
          <span>每日 02:00 汇总，最近同步 2026-09-11 02:06</span>
        </div>
        <el-tooltip content="Demo 仅模拟刷新，不调用 LTS" placement="bottom">
          <el-button icon="el-icon-refresh" :loading="syncing" @click="simulateSync">同步最新数据</el-button>
        </el-tooltip>
      </div>
    </div>

    <div class="summary-strip" aria-label="慢查询概览">
      <div v-for="item in summaries" :key="item.label" class="summary-item">
        <span>{{ item.label }}</span>
        <strong :class="item.tone">{{ item.value }}</strong>
        <small>{{ item.note }}</small>
      </div>
    </div>

    <div class="page-toolbar filter-toolbar">
      <el-radio-group v-model="filters.days" size="small" @change="refreshChart">
        <el-radio-button :label="7">近 7 天</el-radio-button>
        <el-radio-button :label="30">近 30 天</el-radio-button>
      </el-radio-group>
      <el-select v-model="filters.instance" clearable placeholder="全部实例" size="small">
        <el-option v-for="item in instanceOptions" :key="item" :label="item" :value="item" />
      </el-select>
      <el-select v-model="filters.database" clearable placeholder="全部数据库" size="small">
        <el-option v-for="item in databaseOptions" :key="item" :label="item" :value="item" />
      </el-select>
      <el-select v-model="filters.status" clearable placeholder="全部治理状态" size="small">
        <el-option label="待认领" value="pending" />
        <el-option label="治理中" value="processing" />
        <el-option label="已优化" value="resolved" />
      </el-select>
      <el-input v-model.trim="filters.keyword" clearable size="small" prefix-icon="el-icon-search" placeholder="SQL、表名、应用或负责人" />
      <el-button size="small" @click="resetFilters">重置</el-button>
    </div>

    <section class="analysis-band">
      <div class="section-heading">
        <div><h3>慢查询趋势</h3><span>数量用于看问题规模，总耗时用于看数据库影响；被 Kill 仅代表超过保护阈值的事件</span></div>
        <el-radio-group v-model="trendMetric" size="mini" @change="renderTrend">
          <el-radio-button label="count">慢 SQL 数量</el-radio-button>
          <el-radio-button label="time">总耗时</el-radio-button>
          <el-radio-button label="killed">被 Kill</el-radio-button>
        </el-radio-group>
      </div>
      <div ref="trendChart" class="trend-chart" />
    </section>

    <section class="ranking-section">
      <div class="section-heading ranking-heading">
        <div><h3>SQL 指纹排行</h3><span>参数、日期和 ID 会归一化，同类 SQL 聚合为一条</span></div>
        <el-radio-group v-model="audience" size="small">
          <el-radio-button label="developer">开发视角</el-radio-button>
          <el-radio-button label="dba">DBA 视角</el-radio-button>
        </el-radio-group>
      </div>
      <div class="ranking-controls">
        <el-radio-group v-model="rankBy" size="mini">
          <el-radio-button label="score">综合关注</el-radio-button>
          <el-radio-button label="count">高频 Top</el-radio-button>
          <el-radio-button label="totalTime">总耗时 Top</el-radio-button>
          <el-radio-button label="rowsExamined">扫描行 Top</el-radio-button>
          <el-radio-button label="lockTime">锁等待 Top</el-radio-button>
          <el-radio-button label="killed">被 Kill Top</el-radio-button>
        </el-radio-group>
        <span>共 {{ sortedRows.length }} 类 SQL</span>
      </div>

      <el-table :data="sortedRows" class="data-table desktop-table" empty-text="暂无匹配的慢 SQL">
        <el-table-column type="index" label="#" width="50" />
        <el-table-column label="SQL 摘要" min-width="310">
          <template slot-scope="{ row }">
            <button class="sql-link" type="button" @click="openDetail(row)">{{ row.summary }}</button>
            <div class="sql-meta">{{ row.fingerprint }} · 最近出现 {{ row.lastSeen }}</div>
          </template>
        </el-table-column>
        <template v-if="audience === 'developer'">
          <el-table-column prop="application" label="应用 / 负责人" min-width="165"><template slot-scope="{ row }"><div>{{ row.application }}</div><small>{{ row.owner }}</small></template></el-table-column>
          <el-table-column prop="database" label="数据库" width="105" />
          <el-table-column prop="count" label="执行次数" width="95" sortable />
          <el-table-column label="活跃天数" width="95"><template slot-scope="{ row }">{{ row.activeDays }}/{{ filters.days }} 天</template></el-table-column>
          <el-table-column label="总耗时" width="100"><template slot-scope="{ row }">{{ row.totalTime }}s</template></el-table-column>
          <el-table-column prop="killed" label="Kill" width="75" />
        </template>
        <template v-else>
          <el-table-column label="实例 / 数据库" min-width="155"><template slot-scope="{ row }"><div>{{ row.instance }}</div><small>{{ row.database }}</small></template></el-table-column>
          <el-table-column label="P95 / 最大耗时" width="130"><template slot-scope="{ row }">{{ row.p95 }}s / {{ row.maxTime }}s</template></el-table-column>
          <el-table-column label="扫描 / 返回" width="125"><template slot-scope="{ row }">{{ formatNumber(row.rowsExamined) }} / {{ formatNumber(row.rowsSent) }}</template></el-table-column>
          <el-table-column label="锁等待" width="90"><template slot-scope="{ row }">{{ row.lockTime }}s</template></el-table-column>
          <el-table-column prop="dbUser" label="数据库用户" width="115" />
          <el-table-column prop="killed" label="Kill" width="75" />
        </template>
        <el-table-column label="治理状态" width="105"><template slot-scope="{ row }"><el-tag size="mini" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="80" fixed="right"><template slot-scope="{ row }"><el-button type="text" icon="el-icon-view" @click="openDetail(row)">详情</el-button></template></el-table-column>
      </el-table>

      <div class="mobile-list">
        <article v-for="(row, index) in sortedRows" :key="row.fingerprint" class="sql-card">
          <div class="sql-card-head"><span class="rank-number">{{ index + 1 }}</span><el-tag size="mini" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag></div>
          <button class="sql-link" type="button" @click="openDetail(row)">{{ row.summary }}</button>
          <div class="mobile-metrics">
            <span><small>应用</small>{{ row.application }}</span><span><small>数据库</small>{{ row.database }}</span>
            <span><small>执行次数</small>{{ row.count }}</span><span><small>总耗时</small>{{ row.totalTime }}s</span>
            <span><small>P95</small>{{ row.p95 }}s</span><span><small>Kill</small>{{ row.killed }}</span>
          </div>
          <el-button type="text" icon="el-icon-view" @click="openDetail(row)">查看完整分析</el-button>
        </article>
      </div>
    </section>

    <el-dialog :title="detail.summary || 'SQL 详情'" :visible.sync="detailVisible" width="920px" custom-class="slow-query-dialog" append-to-body>
      <div class="detail-content">
        <div class="detail-overview">
          <div><span>实例 / 数据库</span><strong>{{ detail.instance }} / {{ detail.database }}</strong></div>
          <div><span>应用 / 负责人</span><strong>{{ detail.application }} / {{ detail.owner }}</strong></div>
          <div><span>近 {{ filters.days }} 天</span><strong>{{ detail.count }} 次，累计 {{ detail.totalTime }}s</strong></div>
          <div><span>治理状态</span><el-tag size="mini" :type="statusType(detail.status)">{{ statusLabel(detail.status) }}</el-tag></div>
        </div>
        <h4>归一化 SQL</h4>
        <pre class="sql-code">{{ detail.normalizedSql }}</pre>
        <div class="detail-grid">
          <section>
            <h4>性能画像</h4>
            <dl><dt>平均 / P95 / 最大耗时</dt><dd>{{ detail.avgTime }}s / {{ detail.p95 }}s / {{ detail.maxTime }}s</dd><dt>平均扫描 / 返回行</dt><dd>{{ formatNumber(detail.rowsExamined) }} / {{ formatNumber(detail.rowsSent) }}</dd><dt>平均锁等待</dt><dd>{{ detail.lockTime }}s</dd><dt>数据库用户</dt><dd>{{ detail.dbUser }}</dd></dl>
          </section>
          <section>
            <h4>治理建议</h4>
            <p>{{ detail.suggestion }}</p>
            <div class="governance-line"><span>认领人</span><strong>{{ detail.owner }}</strong></div>
            <div class="governance-line"><span>状态</span><strong>{{ statusLabel(detail.status) }}</strong></div>
          </section>
        </div>
        <h4>最近样本</h4>
        <el-table :data="detail.samples || []" size="mini" class="data-table sample-table">
          <el-table-column prop="time" label="发生时间" width="165" />
          <el-table-column prop="queryTime" label="查询耗时" width="100" />
          <el-table-column prop="rows" label="扫描行" width="100" />
          <el-table-column prop="host" label="来源" min-width="130" />
          <el-table-column prop="result" label="结果" width="90" />
        </el-table>
      </div>
      <div slot="footer"><el-button @click="detailVisible = false">关闭</el-button></div>
    </el-dialog>
  </div>
</template>

<script>
import * as echarts from 'echarts'

const SQL_ROWS = [
  {
    fingerprint: 'sql_8f21c4', summary: '设备入库统计 COUNT + JOIN', application: 'recovery-storage', owner: '存储业务组', instance: 'rds-recovery-pro', database: 'storage', dbUser: 'storage_app', count: 186, count30: 724, activeDays: 7, activeDays30: 28, totalTime: 1428, totalTime30: 5612, avgTime: 7.68, p95: 11.4, maxTime: 68.2, rowsExamined: 121233, rowsSent: 1, lockTime: 0.01, killed: 3, killed30: 11, lastSeen: '09-10 22:41', status: 'processing',
    normalizedSql: 'SELECT COUNT(?) FROM storage.recycle_updoor_inspections AS rui WHERE rui.follower = ? AND rui.created_at BETWEEN ? AND ?',
    suggestion: '优先检查 follower、created_at 的联合索引和统计查询范围；确认是否可由汇总表替代在线 COUNT。',
    samples: [{ time: '2026-09-10 22:41', queryTime: '8.31s', rows: '126,804', host: '10.2.0.233', result: '完成' }, { time: '2026-09-10 16:08', queryTime: '67.20s', rows: '1,020,331', host: '10.2.0.233', result: 'Kill' }]
  },
  {
    fingerprint: 'sql_a9137d', summary: '设备竞拍状态多条件统计', application: 'recovery-price', owner: '价格业务组', instance: 'rds-recovery-pro', database: 'recovery', dbUser: 'price_app', count: 94, count30: 398, activeDays: 6, activeDays30: 25, totalTime: 980, totalTime30: 4120, avgTime: 10.43, p95: 18.7, maxTime: 64.1, rowsExamined: 895421, rowsSent: 1, lockTime: 0.04, killed: 8, killed30: 29, lastSeen: '09-10 17:52', status: 'pending',
    normalizedSql: 'SELECT COUNT(?) FROM device_2b AS b LEFT JOIN device AS d ON b.device_id = d.id WHERE b.deleted = ? AND d.lock_status = ? AND d.subject_id = ? AND d.inbound_time IS NOT NULL',
    suggestion: '该查询扫描行数和 Kill 次数都偏高。先确认 LEFT JOIN 是否可改为 INNER JOIN，再按过滤选择性评估联合索引。',
    samples: [{ time: '2026-09-10 17:52', queryTime: '68.00s', rows: '930,120', host: '10.2.0.126', result: 'Kill' }, { time: '2026-09-10 16:30', queryTime: '60.00s', rows: '882,401', host: '10.2.0.126', result: 'Kill' }]
  },
  {
    fingerprint: 'sql_31ce80', summary: '订单列表按状态与时间排序', application: 'recovery-order', owner: '订单业务组', instance: 'rds-order-pro', database: 'orders', dbUser: 'order_app', count: 326, count30: 1328, activeDays: 7, activeDays30: 30, totalTime: 815, totalTime30: 3292, avgTime: 2.5, p95: 4.9, maxTime: 9.8, rowsExamined: 68420, rowsSent: 20, lockTime: 0, killed: 0, killed30: 0, lastSeen: '09-10 23:12', status: 'pending',
    normalizedSql: 'SELECT id, order_no, status FROM orders WHERE tenant_id = ? AND status IN (?, ?) ORDER BY created_at DESC LIMIT ?, ?',
    suggestion: '高频但单次耗时不高。检查 tenant_id、status、created_at 的索引覆盖，并评估深分页是否需要游标。',
    samples: [{ time: '2026-09-10 23:12', queryTime: '3.02s', rows: '72,120', host: '10.2.0.88', result: '完成' }]
  },
  {
    fingerprint: 'sql_d027ab', summary: '资金流水报表范围聚合', application: 'recovery-funds', owner: '资金业务组', instance: 'rds-finance-pro', database: 'funds', dbUser: 'funds_report', count: 37, count30: 151, activeDays: 4, activeDays30: 17, totalTime: 704, totalTime30: 2891, avgTime: 19.03, p95: 31.5, maxTime: 58.7, rowsExamined: 1480210, rowsSent: 12, lockTime: 0.02, killed: 0, killed30: 0, lastSeen: '09-10 11:20', status: 'processing',
    normalizedSql: 'SELECT channel, SUM(amount) FROM fund_flow WHERE created_at BETWEEN ? AND ? AND status = ? GROUP BY channel',
    suggestion: '报表查询累计数据库时间较高。建议拆到只读实例或离线汇总，并检查 created_at、status 的过滤效率。',
    samples: [{ time: '2026-09-10 11:20', queryTime: '24.61s', rows: '1,502,113', host: '10.2.0.91', result: '完成' }]
  },
  {
    fingerprint: 'sql_f63109', summary: '用户详情按手机号查询', application: 'recovery-customer-user', owner: '用户业务组', instance: 'rds-recovery-pro', database: 'customer', dbUser: 'customer_app', count: 28, count30: 603, activeDays: 2, activeDays30: 24, totalTime: 74, totalTime30: 1536, avgTime: 2.64, p95: 3.2, maxTime: 4.7, rowsExamined: 52201, rowsSent: 1, lockTime: 0, killed: 0, killed30: 0, lastSeen: '09-09 14:09', status: 'resolved',
    normalizedSql: 'SELECT id, name, mobile FROM customer_user WHERE mobile = ? AND deleted = ?',
    suggestion: '已补充 mobile、deleted 联合索引，继续观察 7 天；若频次和扫描行持续下降，可关闭治理项。',
    samples: [{ time: '2026-09-09 14:09', queryTime: '1.12s', rows: '1', host: '10.2.0.73', result: '完成' }]
  }
]

export default {
  name: 'SlowQueryDemo',
  data() {
    return {
      syncing: false,
      filters: { days: 7, instance: '', database: '', status: '', keyword: '' },
      trendMetric: 'count',
      audience: 'developer',
      rankBy: 'score',
      detailVisible: false,
      detail: {},
      chart: null,
      rows: SQL_ROWS
    }
  },
  computed: {
    instanceOptions() { return [...new Set(this.rows.map(item => item.instance))] },
    databaseOptions() { return [...new Set(this.rows.map(item => item.database))] },
    filteredRows() {
      const keyword = this.filters.keyword.toLowerCase()
      const rows = this.rows.map(row => this.filters.days === 30 ? { ...row, count: row.count30, activeDays: row.activeDays30, totalTime: row.totalTime30, killed: row.killed30 } : row)
      return rows.filter(row => (!this.filters.instance || row.instance === this.filters.instance) &&
        (!this.filters.database || row.database === this.filters.database) &&
        (!this.filters.status || row.status === this.filters.status) &&
        (!keyword || [row.summary, row.normalizedSql, row.application, row.owner, row.database].join(' ').toLowerCase().includes(keyword)))
    },
    sortedRows() {
      const key = this.rankBy === 'score' ? 'score' : this.rankBy
      return this.filteredRows.map(row => ({ ...row, score: row.totalTime + row.killed * 80 + row.activeDays * 12 })).sort((a, b) => b[key] - a[key])
    },
    summaries() {
      const rows = this.filteredRows
      const totalCount = rows.reduce((sum, row) => sum + row.count, 0)
      const totalTime = rows.reduce((sum, row) => sum + row.totalTime, 0)
      const killed = rows.reduce((sum, row) => sum + row.killed, 0)
      return [
        { label: '慢 SQL 事件', value: this.formatNumber(totalCount), note: `近 ${this.filters.days} 天`, tone: '' },
        { label: 'SQL 指纹', value: rows.length, note: '归一化后类型', tone: '' },
        { label: '累计数据库时间', value: `${(totalTime / 60).toFixed(1)} 分`, note: '用于评估整体影响', tone: 'warning' },
        { label: '被 Kill', value: killed, note: '超过保护阈值', tone: killed ? 'danger' : '' },
        { label: '持续复发', value: rows.filter(row => row.activeDays >= 5 && row.status !== 'resolved').length, note: '至少出现 5 天', tone: 'danger' },
        { label: '涉及数据库', value: new Set(rows.map(row => row.database)).size, note: '生产实例聚合', tone: '' }
      ]
    }
  },
  mounted() {
    this.renderTrend()
    window.addEventListener('resize', this.resizeChart)
  },
  beforeDestroy() {
    window.removeEventListener('resize', this.resizeChart)
    if (this.chart) this.chart.dispose()
  },
  methods: {
    simulateSync() {
      this.syncing = true
      setTimeout(() => {
        this.syncing = false
        this.$message.info('Demo 仅刷新模拟数据，未调用 LTS 接口')
      }, 700)
    },
    resetFilters() {
      this.filters = { days: 7, instance: '', database: '', status: '', keyword: '' }
      this.$nextTick(this.renderTrend)
    },
    refreshChart() { this.$nextTick(this.renderTrend) },
    renderTrend() {
      if (!this.$refs.trendChart) return
      if (!this.chart) this.chart = echarts.init(this.$refs.trendChart)
      const trendData = this.filters.days === 30 ? {
        labels: ['08-12', '08-14', '08-16', '08-18', '08-20', '08-22', '08-24', '08-26', '08-28', '08-30', '09-01', '09-03', '09-05', '09-07', '09-09', '09-10'],
        count: [71, 83, 65, 108, 91, 102, 77, 119, 136, 98, 143, 110, 116, 153, 176, 122],
        time: [16, 19, 14, 27, 22, 25, 17, 28, 35, 23, 39, 26, 24, 37, 43, 31],
        killed: [0, 1, 0, 2, 1, 1, 0, 3, 2, 1, 4, 1, 2, 3, 6, 1]
      } : {
        labels: ['09-04', '09-05', '09-06', '09-07', '09-08', '09-09', '09-10'],
        count: [82, 116, 94, 153, 128, 176, 122],
        time: [18, 24, 21, 37, 29, 43, 31],
        killed: [0, 2, 1, 3, 0, 6, 1]
      }
      const source = {
        count: { name: '慢 SQL 数量', values: trendData.count, unit: '条', color: '#409eff' },
        time: { name: '总耗时', values: trendData.time, unit: '分钟', color: '#e6a23c' },
        killed: { name: '被 Kill', values: trendData.killed, unit: '次', color: '#f56c6c' }
      }[this.trendMetric]
      this.chart.setOption({
        color: [source.color],
        grid: { left: 16, right: 18, top: 24, bottom: 8, containLabel: true },
        tooltip: { trigger: 'axis', formatter: params => `${params[0].axisValue}<br/>${source.name}：${params[0].value} ${source.unit}` },
        xAxis: { type: 'category', boundaryGap: false, data: trendData.labels, axisLine: { lineStyle: { color: '#dfe5ed' }}, axisLabel: { color: '#7b8798' }},
        yAxis: { type: 'value', minInterval: 1, splitLine: { lineStyle: { color: '#eef1f5' }}, axisLabel: { color: '#7b8798', formatter: `{value} ${source.unit}` }},
        series: [{ name: source.name, type: 'line', smooth: true, symbolSize: 7, data: source.values, areaStyle: { color: source.color, opacity: 0.08 }, lineStyle: { width: 2 }}]
      }, true)
    },
    resizeChart() { if (this.chart) this.chart.resize() },
    openDetail(row) { this.detail = row; this.detailVisible = true },
    statusLabel(status) { return ({ pending: '待认领', processing: '治理中', resolved: '已优化' })[status] || status },
    statusType(status) { return ({ pending: 'danger', processing: 'warning', resolved: 'success' })[status] || 'info' },
    formatNumber(value) { return Number(value || 0).toLocaleString('zh-CN') }
  }
}
</script>

<style scoped>
.slow-query-page { color: #303b4f; }
.slow-query-heading { gap: 24px; }
.title-line, .heading-actions, .section-heading, .ranking-controls, .sql-card-head { align-items: center; display: flex; }
.title-line { gap: 10px; }
.heading-actions { gap: 18px; }
.freshness { color: #8492a6; display: flex; flex-direction: column; font-size: 12px; line-height: 1.7; text-align: right; }
.summary-strip { background: #fff; border: 1px solid #e7ebf0; display: grid; grid-template-columns: repeat(6, minmax(120px, 1fr)); margin-bottom: 18px; }
.summary-item { border-right: 1px solid #edf0f5; min-width: 0; padding: 15px 18px; }
.summary-item:last-child { border-right: 0; }
.summary-item span, .summary-item small { color: #8492a6; display: block; font-size: 12px; }
.summary-item strong { color: #253858; display: block; font-size: 22px; font-weight: 600; line-height: 1.5; }
.summary-item strong.warning { color: #b56b00; }
.summary-item strong.danger { color: #d94b3d; }
.filter-toolbar { flex-wrap: wrap; }
.filter-toolbar .el-input { flex: 1; min-width: 230px; max-width: 360px; }
.filter-toolbar .el-select { width: 170px; }
.analysis-band, .ranking-section { background: #fff; border-top: 1px solid #e7ebf0; margin-top: 18px; padding-top: 18px; }
.section-heading { justify-content: space-between; margin-bottom: 12px; }
.section-heading h3 { color: #253858; font-size: 16px; margin: 0 0 5px; }
.section-heading span, .ranking-controls > span, .sql-meta { color: #8492a6; font-size: 12px; }
.trend-chart { height: 260px; width: 100%; }
.ranking-heading { margin-bottom: 14px; }
.ranking-controls { border-bottom: 1px solid #edf0f5; justify-content: space-between; margin-bottom: 12px; padding-bottom: 12px; }
.sql-link { background: none; border: 0; color: #2574c7; cursor: pointer; display: block; font: inherit; line-height: 1.45; padding: 0; text-align: left; }
.sql-link:hover { color: #409eff; }
.sql-meta { margin-top: 4px; }
.data-table small { color: #8492a6; display: block; margin-top: 3px; }
.mobile-list { display: none; }
.detail-overview { background: #f7f9fc; border: 1px solid #e7ebf0; display: grid; grid-template-columns: repeat(4, 1fr); margin-bottom: 18px; }
.detail-overview > div { border-right: 1px solid #e7ebf0; padding: 12px; }
.detail-overview > div:last-child { border-right: 0; }
.detail-overview span, .detail-overview strong { display: block; }
.detail-overview span { color: #8492a6; font-size: 12px; margin-bottom: 5px; }
.detail-overview strong { color: #33415c; font-size: 13px; }
.detail-content h4 { color: #33415c; font-size: 14px; margin: 18px 0 9px; }
.sql-code { background: #1f2d35; color: #d8e2ea; font-family: Consolas, Monaco, monospace; font-size: 13px; line-height: 1.65; margin: 0; max-height: 190px; overflow: auto; padding: 14px; white-space: pre-wrap; word-break: break-word; }
.detail-grid { display: grid; gap: 24px; grid-template-columns: 1fr 1fr; }
.detail-grid section { min-width: 0; }
.detail-grid dl { display: grid; font-size: 13px; gap: 8px 14px; grid-template-columns: 150px 1fr; margin: 0; }
.detail-grid dt { color: #8492a6; }
.detail-grid dd { color: #33415c; margin: 0; }
.detail-grid p { color: #56647a; font-size: 13px; line-height: 1.7; margin: 0 0 12px; }
.governance-line { border-top: 1px solid #edf0f5; display: flex; font-size: 13px; justify-content: space-between; padding: 8px 0; }
.governance-line span { color: #8492a6; }

@media (max-width: 900px) {
  .slow-query-page { padding: 14px; }
  .slow-query-heading, .heading-actions, .section-heading, .ranking-controls { align-items: stretch; flex-direction: column; }
  .heading-actions { gap: 10px; width: 100%; }
  .heading-actions .el-button { margin-left: 0; min-height: 40px; width: 100%; }
  .freshness { text-align: left; }
  .summary-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .summary-item { border-bottom: 1px solid #edf0f5; padding: 12px; }
  .summary-item:nth-child(2n) { border-right: 0; }
  .summary-item:nth-last-child(-n+2) { border-bottom: 0; }
  .filter-toolbar { align-items: stretch; display: grid; grid-template-columns: 1fr; }
  .filter-toolbar .el-input, .filter-toolbar .el-select { max-width: none; width: 100%; }
  .filter-toolbar ::v-deep .el-radio-group { display: flex; }
  .filter-toolbar ::v-deep .el-radio-button { flex: 1; }
  .filter-toolbar ::v-deep .el-radio-button__inner { width: 100%; }
  .section-heading { gap: 10px; }
  .section-heading ::v-deep .el-radio-group, .ranking-controls ::v-deep .el-radio-group { display: grid; grid-template-columns: repeat(2, 1fr); }
  .section-heading ::v-deep .el-radio-button__inner, .ranking-controls ::v-deep .el-radio-button__inner { border: 1px solid #dcdfe6; border-radius: 0; overflow: hidden; text-overflow: ellipsis; width: 100%; }
  .trend-chart { height: 230px; }
  .desktop-table { display: none; }
  .mobile-list { display: block; }
  .sql-card { border-bottom: 1px solid #e7ebf0; padding: 14px 2px; }
  .sql-card:first-child { border-top: 1px solid #e7ebf0; }
  .sql-card-head { justify-content: space-between; margin-bottom: 9px; }
  .rank-number { color: #8492a6; font-size: 13px; }
  .mobile-metrics { display: grid; gap: 10px; grid-template-columns: repeat(2, minmax(0, 1fr)); margin: 13px 0 4px; }
  .mobile-metrics span { color: #33415c; font-size: 13px; min-width: 0; }
  .mobile-metrics small { color: #8492a6; display: block; font-size: 11px; margin-bottom: 3px; }
}

@media (max-width: 760px) {
  .detail-overview, .detail-grid { grid-template-columns: 1fr; }
  .detail-overview > div { border-bottom: 1px solid #e7ebf0; border-right: 0; }
  .detail-overview > div:last-child { border-bottom: 0; }
  .sample-table { overflow-x: auto; }
}
</style>

<style>
.slow-query-dialog { max-width: 920px; width: calc(100% - 32px) !important; }
@media (max-width: 760px) {
  .slow-query-dialog { margin-top: 5vh !important; }
  .slow-query-dialog .el-dialog__body { padding: 10px 14px 18px; }
}
</style>
