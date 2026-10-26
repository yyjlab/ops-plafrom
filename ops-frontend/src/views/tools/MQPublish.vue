<template>
  <div class="page-shell mq-publish-page">
    <div class="page-heading mq-page-heading"><div><h2>MQ 消息批量投递</h2><p>按行生成独立消息并投递到生产 RabbitMQ，投递结果仅表示消息已路由至目标队列</p></div><div class="heading-actions"><el-alert class="config-alert" :type="configured ? 'success' : 'error'" :closable="false" :title="configMessage" /><el-button icon="el-icon-refresh" :loading="loading" @click="load">刷新记录</el-button></div></div>
    <section class="publish-form">
      <div class="form-section-title">新建投递批次</div>
      <el-form label-position="top" :model="form">
        <div class="form-grid"><el-form-item label="Exchange"><el-input v-model.trim="form.exchange_name" /></el-form-item><el-form-item label="Routing Key"><el-input v-model.trim="form.routing_key" placeholder="默认交换机时通常为队列名" /></el-form-item><el-form-item label="发送间隔（秒）"><el-input-number v-model="form.interval_seconds" :min="0.1" :max="10" :step="0.1" :precision="1" controls-position="right" /></el-form-item><el-form-item label="消息持久化"><el-radio-group v-model="form.delivery_mode"><el-radio :label="2">持久化</el-radio><el-radio :label="1">非持久化</el-radio></el-radio-group></el-form-item></div>
        <el-form-item>
          <template slot="label"><span>通用 Header（JSON，对本批次所有消息生效）</span><el-button class="header-convert-button" type="text" icon="el-icon-refresh" @click="convertHeadersToJson">转换为 JSON</el-button></template>
          <el-input v-model="form.headers_json" type="textarea" :autosize="{ minRows: 3, maxRows: 8 }" />
        </el-form-item>
        <el-form-item label="消息模式"><el-radio-group v-model="form.payload_mode"><el-radio-button label="raw">原样 JSON</el-radio-button><el-radio-button label="template">模板消息</el-radio-button></el-radio-group></el-form-item>
        <el-form-item v-if="form.payload_mode === 'template'" label="消息模板">
          <el-input v-model="form.message_template" type="textarea" :rows="4" :placeholder="templatePlaceholder" />
        </el-form-item>
        <el-form-item :label="form.payload_mode === 'raw' ? '消息内容（每行一条合法 JSON）' : '消息数据（每行一条，按模板生成消息）'"><el-input v-model="form.messages_content" type="textarea" :rows="12" resize="vertical" placeholder="一行一条消息；单批最多 2,000 条" /><div class="input-hint">当前 {{ messageCount }} 条有效消息</div></el-form-item>
        <div class="actions"><el-button icon="el-icon-view" :loading="previewing" :disabled="!configured || !messageCount" @click="preview">预览与校验</el-button><el-button type="danger" icon="el-icon-s-promotion" :loading="publishing" :disabled="!configured || !messageCount" @click="publish">开始批量投递</el-button></div>
      </el-form>
    </section>
    <section class="history-section">
      <div class="section-heading"><h3>投递记录</h3><span>执行中的批次每 10 秒自动刷新</span></div>
      <el-table v-loading="loading" :data="items" class="data-table mq-history-table">
        <el-table-column prop="id" label="批次" width="80" align="center" />
        <el-table-column prop="exchange_name" label="Exchange" width="190" show-overflow-tooltip />
        <el-table-column prop="routing_key" label="Routing Key" min-width="500" show-overflow-tooltip />
        <el-table-column label="Header" width="110" align="center">
          <template slot-scope="{row}">
            <el-popover v-if="formatHeaders(row.headers_json) !== '-'" placement="top" title="通用 Header" trigger="click">
              <pre class="message-payload header-popover-content">{{ formatHeaders(row.headers_json) }}</pre>
              <el-button slot="reference" type="text" size="mini">查看 Header</el-button>
            </el-popover>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column label="消息" width="240"><template slot-scope="{row}">{{ messageSummary(row) }}</template></el-table-column>
        <el-table-column label="间隔" width="80" align="center"><template slot-scope="{row}">{{ row.interval_seconds }}s</template></el-table-column>
        <el-table-column label="状态" width="100" align="center"><template slot-scope="{row}"><el-tag size="mini" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag></template></el-table-column>
        <el-table-column prop="created_name" label="操作人" width="130" show-overflow-tooltip />
        <el-table-column prop="create_time" label="创建时间" width="175" />
        <el-table-column label="详情" width="80" align="center"><template slot-scope="{row}"><el-button type="text" @click="showDetail(row)">查看</el-button></template></el-table-column>
      </el-table>
      <div v-loading="loading" class="mq-mobile-list">
        <article v-for="row in items" :key="row.id" class="mq-mobile-card">
          <div class="mq-mobile-card-head"><strong>批次 #{{ row.id }}</strong><el-tag size="mini" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag></div>
          <dl><div><dt>Exchange</dt><dd>{{ row.exchange_name || '-' }}</dd></div><div><dt>Routing Key</dt><dd>{{ row.routing_key || '-' }}</dd></div><div><dt>消息 / 间隔</dt><dd>{{ messageSummary(row) }} · {{ row.interval_seconds }}s</dd></div><div><dt>操作人</dt><dd>{{ row.created_name || '-' }}</dd></div><div><dt>创建时间</dt><dd>{{ row.create_time || '-' }}</dd></div></dl>
          <details v-if="formatHeaders(row.headers_json) !== '-'" class="mq-mobile-headers"><summary>查看 Header</summary><pre class="message-payload">{{ formatHeaders(row.headers_json) }}</pre></details>
          <el-button type="primary" plain @click="showDetail(row)">查看详情</el-button>
        </article>
        <p v-if="!loading && !items.length" class="mq-mobile-empty">暂无投递记录</p>
      </div>
    </section>
    <pagination v-show="total" :total="total" :page.sync="query.page" :limit.sync="query.limit" @pagination="load" />
    <el-dialog title="消息预览" :visible.sync="previewVisible" width="820px" custom-class="mq-preview-dialog" append-to-body><p class="preview-count">共 {{ previewData.total_count }} 条消息，以下展示前 {{ (previewData.preview || []).length }} 条最终消息体。</p><pre class="preview-output">{{ (previewData.preview || []).join('\n') }}</pre><div slot="footer"><el-button @click="previewVisible = false">关闭</el-button><el-button type="danger" @click="previewVisible = false; publish()">确认投递</el-button></div></el-dialog>
    <el-dialog :title="`投递批次 #${detail.id || ''}`" :visible.sync="detailVisible" width="92%" custom-class="mq-detail-dialog" append-to-body @close="closeDetail">
      <div class="detail-heading"><span>{{ detail.exchange_name }} · {{ detail.routing_key }} · 间隔 {{ detail.interval_seconds }} 秒</span><div class="detail-actions"><el-input v-model.trim="payloadKeyword" clearable size="mini" class="payload-search" placeholder="搜索消息内容" /><el-button v-if="canStop" size="mini" type="danger" icon="el-icon-video-pause" :loading="stopping" @click="stop">停止后续投递</el-button><el-button size="mini" icon="el-icon-refresh" :loading="detailLoading" @click="refreshDetail">刷新</el-button></div></div>
      <div class="batch-headers"><span>通用 Header</span><pre class="message-payload batch-header-content">{{ formatHeaders(detail.headers_json) }}</pre></div>
      <el-table v-loading="detailLoading" :data="filteredDetailItems" max-height="520" class="data-table compact-table">
        <el-table-column prop="sequence" label="#" width="70" />
        <el-table-column label="消息内容" min-width="480"><template slot-scope="{row}"><pre class="message-payload">{{ row.payload }}</pre></template></el-table-column>
        <el-table-column label="状态" width="100"><template slot-scope="{row}"><el-tag size="mini" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag></template></el-table-column>
        <el-table-column prop="http_status" label="HTTP" width="90" />
        <el-table-column label="路由" width="90"><template slot-scope="{row}">{{ row.routed === null ? '-' : row.routed ? '是' : '否' }}</template></el-table-column>
        <el-table-column prop="response_message" label="结果" min-width="180" show-overflow-tooltip />
        <el-table-column prop="finished_at" label="完成时间" width="175" />
      </el-table>
      <div v-loading="detailLoading" class="mq-mobile-detail-list"><article v-for="row in filteredDetailItems" :key="row.sequence" class="mq-mobile-detail-card"><div class="mq-mobile-card-head"><strong>消息 #{{ row.sequence }}</strong><el-tag size="mini" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag></div><pre class="message-payload">{{ row.payload }}</pre><p>HTTP {{ row.http_status || '-' }} · 路由 {{ row.routed === null ? '-' : row.routed ? '是' : '否' }}</p><p>{{ row.response_message || '-' }}</p><p>{{ row.finished_at || '-' }}</p></article><p v-if="!detailLoading && !filteredDetailItems.length">暂无匹配消息</p></div>
      <div slot="footer"><el-button @click="detailVisible = false">关闭</el-button></div>
    </el-dialog>
  </div>
</template>

<script>
import Pagination from '@/components/Pagination'
import { createMQPublish, getMQPublishBatch, getMQPublishBatches, getMQPublishDefaults, previewMQPublish, stopMQPublish } from '@/api/mq'

export default {
  components: { Pagination },
  data() {
    return {
      configured: false,
      configMessage: '正在检查 RabbitMQ 配置',
      loading: false,
      previewing: false,
      publishing: false,
      stopping: false,
      detailLoading: false,
      previewVisible: false,
      detailVisible: false,
      previewData: {},
      detail: {},
      payloadKeyword: '',
      items: [],
      total: 0,
      refreshTimer: null,
      detailTimer: null,
      templatePlaceholder: '例如 {"orderNo":"{{line}}","saveStage":"ESTIMATE_COUPON"}。{{line}} 为当前行文本，{{line_json}} 可直接放入 JSON 值位置。',
      query: { page: 1, limit: 20 },
      form: {
        exchange_name: 'amq.default',
        routing_key: '',
        headers_json: '',
        payload_mode: 'raw',
        message_template: '',
        messages_content: '',
        interval_seconds: 0.5,
        delivery_mode: 2
      }
    }
  },
  computed: { messageCount() { return this.form.messages_content.split(/\r?\n/).filter(line => line.trim()).length }, canStop() { return ['queued', 'running', 'stopping'].includes(this.detail.status) && (this.detail.items || []).some(item => item.status === 'queued') }, filteredDetailItems() { const keyword = this.payloadKeyword.toLowerCase(); return (this.detail.items || []).filter(item => !keyword || `${item.sequence} ${item.payload || ''}`.toLowerCase().includes(keyword)) } },
  created() { this.loadDefaults(); this.load() },
  beforeDestroy() { clearTimeout(this.refreshTimer); this.stopDetailRefresh() },
  methods: {
    formatHeaders(value) {
      if (value == null) return '-'
      // Preserve JSON text so large numeric header values remain exact.
      const headers = typeof value === 'string' ? value.trim() : JSON.stringify(value)
      return !headers || /^\{\s*\}$/.test(headers) ? '-' : headers
    },
    loadDefaults() { getMQPublishDefaults().then(res => { const data = res.data || {}; this.configured = data.configured; this.configMessage = data.message || ''; this.form.exchange_name = data.exchange_name || 'amq.default'; this.form.interval_seconds = data.interval_seconds || 0.5; this.form.delivery_mode = data.delivery_mode || 2 }) },
    load() { this.loading = true; getMQPublishBatches({ page: this.query.page, page_size: this.query.limit }).then(res => { this.items = res.data.items || []; this.total = res.data.total || 0; clearTimeout(this.refreshTimer); if (this.items.some(item => ['queued', 'running', 'stopping'].includes(item.status))) this.refreshTimer = setTimeout(this.load, 10000) }).finally(() => { this.loading = false }) },
    preview() { this.previewing = true; previewMQPublish(this.form).then(res => { this.previewData = res.data || {}; this.previewVisible = true }).finally(() => { this.previewing = false }) },
    convertHeadersToJson() {
      const source = this.form.headers_json.trim()
      if (!source) {
        this.$message.warning('请先填写 Header')
        return
      }
      try {
        const parsed = JSON.parse(source)
        if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') {
          this.$message.error('Header 必须是 JSON 对象')
          return
        }
        this.form.headers_json = JSON.stringify(parsed, null, 2)
        this.$message.success('Header 已转换为 JSON')
        return
      } catch (_) {
        // Continue with the key-value format below.
      }
      const unwrapJsonString = value => {
        try {
          const parsed = JSON.parse(value)
          return typeof parsed === 'string' ? parsed : value
        } catch (_) {
          return value
        }
      }
      const headers = {}
      const lines = source.split(/\r?\n/)
      for (let index = 0; index < lines.length; index += 1) {
        const line = lines[index].trim()
        if (!line) continue
        const match = line.match(/^([^：:]+?)\s*[：:]\s*(.*)$/)
        if (!match || !match[1].trim()) {
          this.$message.error(`第 ${index + 1} 行 Header 格式无效，请使用“键：值”`)
          return
        }
        const rawKey = match[1].trim()
        const key = unwrapJsonString(rawKey)
        if (!key.trim()) {
          this.$message.error(`第 ${index + 1} 行 Header 键不能为空`)
          return
        }
        if (Object.prototype.hasOwnProperty.call(headers, key)) {
          this.$message.error(`第 ${index + 1} 行 Header 键重复：${key}`)
          return
        }
        const rawValue = match[2].trim()
        const value = rawKey.startsWith('"') && rawKey.endsWith('"') && rawValue.endsWith(',')
          ? rawValue.slice(0, -1).trim()
          : rawValue
        headers[key] = unwrapJsonString(value)
      }
      if (!Object.keys(headers).length) {
        this.$message.warning('请先填写 Header')
        return
      }
      this.form.headers_json = JSON.stringify(headers, null, 2)
      this.$message.success('Header 已转换为 JSON')
    },
    publish() { this.$confirm(`确认向 ${this.form.routing_key} 投递 ${this.messageCount} 条消息吗？`, '批量投递确认', { type: 'warning' }).then(() => { this.publishing = true; return createMQPublish(this.form) }).then(() => { this.$message.success('投递批次已创建'); this.form.messages_content = ''; this.previewVisible = false; this.load() }).catch(() => {}).finally(() => { this.publishing = false }) },
    showDetail(row) { this.payloadKeyword = ''; this.detail = { id: row.id }; this.detailVisible = true; this.refreshDetail() },
    refreshDetail() { if (!this.detail.id) return; this.detailLoading = true; getMQPublishBatch(this.detail.id).then(res => { this.detail = res.data || {}; this.load(); this.scheduleDetailRefresh() }).finally(() => { this.detailLoading = false }) },
    scheduleDetailRefresh() { clearTimeout(this.detailTimer); if (this.detailVisible && ['queued', 'running', 'stopping'].includes(this.detail.status)) this.detailTimer = setTimeout(this.refreshDetail, 10000) },
    stopDetailRefresh() { clearTimeout(this.detailTimer); this.detailTimer = null },
    closeDetail() { this.payloadKeyword = ''; this.stopDetailRefresh() },
    stop() { this.$confirm('尚未开始的消息将不再投递，已发送的消息不会撤回。确认停止吗？', '停止后续投递', { type: 'warning' }).then(() => { this.stopping = true; return stopMQPublish(this.detail.id) }).then(res => { this.detail = res.data || this.detail; this.$message.success(res.msg || '已停止后续投递'); this.load(); this.scheduleDetailRefresh() }).catch(() => {}).finally(() => { this.stopping = false }) },
    messageSummary(row) { const parts = [`${row.total_count} 条`, `成功 ${row.success_count}`, `失败 ${row.failure_count}`]; if (row.unknown_count) parts.push(`未知 ${row.unknown_count}`); if (row.interrupted_count) parts.push(`中断 ${row.interrupted_count}`); return parts.join(' / ') },
    statusLabel(value) { return ({ queued: '等待执行', running: '投递中', stopping: '停止中', stopped: '已停止', success: '投递完成', partial: '部分失败', failed: '失败', uncertain: '结果未知', interrupted: '已中断' })[value] || value },
    statusType(value) { return ({ queued: 'info', running: 'warning', stopping: 'warning', stopped: 'info', success: 'success', partial: 'warning', failed: 'danger', uncertain: 'danger', interrupted: 'info' })[value] || 'info' }
  }
}
</script>

<style scoped>
  .message-payload.header-popover-content { max-height: 280px; max-width: calc(100vw - 60px); width: 440px; }
  .batch-headers { margin-bottom: 16px; min-width: 0; }.batch-headers > span { color: #66758c; display: block; font-size: 13px; margin-bottom: 8px; }.batch-headers .batch-header-content { background: #f6f8fb; border: 1px solid #e7edf5; border-radius: 4px; max-height: 180px; padding: 10px 12px; }.mq-mobile-list, .mq-mobile-detail-list { display: none; }
  .mq-page-heading { gap: 24px; }.heading-actions { align-items: center; display: flex; gap: 16px; }.config-alert { min-width: 340px; width: 420px; }.config-alert ::v-deep .el-alert__title { font-size: 13px; }.publish-form, .history-section { border-top: 1px solid #e7edf5; margin-top: 20px; padding-top: 20px; }.form-section-title, .section-heading h3 { color: #253858; font-size: 16px; font-weight: 600; margin: 0; }.form-grid { display: grid; gap: 18px; grid-template-columns: minmax(190px, 1fr) minmax(240px, 1.2fr) minmax(160px, .6fr) minmax(180px, .8fr); max-width: 1080px; }.form-grid ::v-deep .el-input-number { width: 100%; }.header-convert-button { margin-left: 10px; padding: 0; }.input-hint, .section-heading span, .preview-count { color: #8492a6; font-size: 13px; }.input-hint { margin-top: 7px; }.actions, .detail-actions, .detail-heading, .section-heading { align-items: center; display: flex; gap: 10px; }.section-heading { justify-content: space-between; margin-bottom: 14px; }.history-section { margin-bottom: 14px; }.mq-history-table { width: 100%; }.detail-heading { color: #66758c; justify-content: space-between; margin-bottom: 14px; }.payload-search { width: 250px; }.message-payload { color: #253858; font-family: Consolas, Monaco, monospace; font-size: 12px; line-height: 18px; margin: 0; max-height: 72px; overflow: auto; white-space: pre-wrap; word-break: break-word; }.preview-output { background: #1f2d35; color: #d8e2ea; max-height: 360px; overflow: auto; padding: 14px; white-space: pre-wrap; word-break: break-word; }
  @media (max-width: 991px) {
    .mq-publish-page { padding: 16px; }
    .mq-page-heading, .heading-actions, .detail-actions, .detail-heading, .section-heading { align-items: flex-start; flex-direction: column; }
    .config-alert, .payload-search { min-width: 0; width: 100%; }
    .form-grid { grid-template-columns: 1fr; }
    .mq-history-table { display: none; }
    .mq-mobile-list, .mq-mobile-detail-list { display: grid; gap: 10px; }
    .mq-mobile-card, .mq-mobile-detail-card { background: #fff; border: 1px solid #e7edf5; border-radius: 6px; min-width: 0; padding: 14px; }
    .mq-mobile-card-head { align-items: flex-start; display: flex; gap: 12px; justify-content: space-between; }
    .mq-mobile-card-head strong { color: #253858; }
    .mq-mobile-card-head .el-tag { flex: 0 0 auto; }
    .mq-mobile-card dl { display: grid; gap: 8px; font-size: 13px; margin: 12px 0; }
    .mq-mobile-card dl div { display: grid; gap: 8px; grid-template-columns: 90px minmax(0, 1fr); }
    .mq-mobile-card dt { color: #8492a6; }
    .mq-mobile-card dd { color: #52657f; margin: 0; overflow-wrap: anywhere; }
    .mq-mobile-headers { margin-bottom: 12px; }
    .mq-mobile-headers summary { color: #409eff; cursor: pointer; font-size: 13px; }
    .mq-mobile-headers .message-payload { max-height: 160px; }
    .mq-mobile-card > .el-button { min-height: 40px; width: 100%; }
    .mq-mobile-empty, .mq-mobile-detail-list > p { color: #8492a6; text-align: center; }
    .mq-mobile-detail-card .message-payload { max-height: 160px; }
    .mq-mobile-detail-card p { color: #52657f; font-size: 12px; overflow-wrap: anywhere; }
    .mq-publish-page > .pagination-container ::v-deep .el-pagination__sizes, .mq-publish-page > .pagination-container ::v-deep .el-pagination__jump { display: none; }
    .mq-publish-page > .pagination-container ::v-deep .el-pagination { padding: 0; white-space: normal; }
    .mq-publish-page > .pagination-container ::v-deep .el-pagination__total { display: block; margin-bottom: 8px; }
  }
</style>

<style>
@media (max-width: 991px) {
  .mq-preview-dialog, .mq-detail-dialog { margin: 12px auto !important; width: calc(100% - 24px) !important; }
  .mq-preview-dialog .el-dialog__body, .mq-detail-dialog .el-dialog__body { max-height: calc(100vh - 130px); overflow-y: auto; padding: 16px; }
  .mq-preview-dialog .el-dialog__footer .el-button { margin-left: 8px; }
  .mq-detail-dialog .data-table { display: none; }
  .mq-detail-dialog .batch-header-content { max-width: 100%; }
}
</style>
