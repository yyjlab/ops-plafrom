<template>
  <div class="page-shell workload-page">
    <div class="page-heading">
      <div>
        <h2>生产工作负载管理</h2>
        <p>仅管理生产环境 default 命名空间下的无状态工作负载</p>
      </div>
      <el-button icon="el-icon-refresh" :loading="loading" @click="loadAll">刷新</el-button>
    </div>

    <div class="workload-scope">
      <span><b>环境</b>生产</span>
      <span><b>命名空间</b>default</span>
      <span><b>操作范围</b>单个无状态工作负载</span>
      <el-tooltip content="仅限制本页面手工调整时可设置的最大副本数，不代表服务当前副本数或 HPA 上限。" placement="top">
        <span class="replica-limit"><b>允许最大副本数</b>{{ maxReplicas }}</span>
      </el-tooltip>
    </div>

    <div class="page-toolbar">
      <el-input v-model.trim="keyword" clearable prefix-icon="el-icon-search" placeholder="搜索服务名、工作负载名称或镜像" @keyup.enter.native="loadWorkloads" />
      <el-button type="primary" icon="el-icon-search" :loading="loading" @click="loadWorkloads">查询</el-button>
    </div>

    <el-table v-loading="loading" :data="pagedWorkloads" row-key="deployment_name" class="data-table workload-table" empty-text="暂无无状态工作负载数据">
      <el-table-column prop="deployment_name" label="工作负载名称" min-width="210" show-overflow-tooltip />
      <el-table-column label="状态" width="130" align="center">
        <template slot-scope="{ row }">
          <el-tooltip :disabled="row.health_status === 'healthy'" :content="row.health_detail" placement="top">
            <span class="workload-status" :class="`is-${row.health_status}`"><i />{{ workloadStatusLabel(row.health_status) }}</span>
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column label="实例数（就绪/期望）" width="190" align="center">
        <template slot-scope="{ row }">{{ row.ready_replicas }} / {{ row.desired_replicas }}</template>
      </el-table-column>
      <el-table-column label="当前镜像" min-width="300" show-overflow-tooltip>
        <template slot-scope="{ row }"><span class="workload-image">{{ row.current_image || '-' }}</span></template>
      </el-table-column>
      <el-table-column label="操作" width="260" fixed="right" align="center">
        <template slot-scope="{ row }">
          <el-button type="text" :disabled="hasActiveOperation(row.deployment_name)" @click="openRestart(row)">滚动更新</el-button>
          <el-button type="text" :disabled="hasActiveOperation(row.deployment_name)" @click="openImage(row)">切换版本</el-button>
          <el-button type="text" :disabled="hasActiveOperation(row.deployment_name)" @click="openScale(row)">扩缩容</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div v-loading="loading" class="workload-mobile-list">
      <p v-if="!loading && !filteredWorkloads.length">暂无无状态工作负载数据</p>
      <div v-for="row in pagedWorkloads" :key="row.deployment_name" class="workload-mobile-item">
        <div class="workload-mobile-title"><strong>{{ row.deployment_name }}</strong><span class="workload-status" :class="`is-${row.health_status}`"><i />{{ workloadStatusLabel(row.health_status) }}</span></div>
        <p class="workload-mobile-image">{{ row.current_image || '-' }}</p>
        <div class="workload-mobile-stats"><span>副本 {{ row.ready_replicas }} / {{ row.desired_replicas }}</span><span>可用 {{ row.available_replicas }}</span></div>
        <p v-if="row.health_status !== 'healthy'" class="workload-mobile-detail">{{ row.health_detail }}</p>
        <div class="workload-mobile-actions">
          <el-button size="small" :disabled="hasActiveOperation(row.deployment_name)" @click="openRestart(row)">滚动更新</el-button>
          <el-button size="small" type="danger" plain :disabled="hasActiveOperation(row.deployment_name)" @click="openImage(row)">切换版本</el-button>
          <el-button size="small" type="primary" :disabled="hasActiveOperation(row.deployment_name)" @click="openScale(row)">扩缩容</el-button>
        </div>
      </div>
    </div>

    <pagination v-show="filteredWorkloads.length" class="workload-pagination" :total="filteredWorkloads.length" :page.sync="workloadPage" :limit="workloadPageSize" layout="total, prev, pager, next" :pager-count="5" :auto-scroll="false" />

    <section class="operation-section">
      <div class="section-heading"><div><h3>最近操作</h3><span>操作提交后自动刷新状态；后端重启导致未确认的操作会标记为已中断。</span></div></div>
      <el-table v-loading="operationLoading" :data="operations" class="data-table operation-table" empty-text="暂无操作记录">
        <el-table-column prop="deployment_name" label="工作负载名称" min-width="180" show-overflow-tooltip />
        <el-table-column label="类型" width="110"><template slot-scope="{ row }">{{ operationTypeLabel(row.operation_type) }}</template></el-table-column>
        <el-table-column label="副本变化" width="145"><template slot-scope="{ row }">{{ replicaChange(row) }}</template></el-table-column>
        <el-table-column label="镜像版本变化" min-width="220" show-overflow-tooltip><template slot-scope="{ row }">{{ row.operation_type === 'image' ? `${imageTag(row.previous_image)} → ${imageTag(row.target_image)}` : '-' }}</template></el-table-column>
        <el-table-column label="结果" width="105"><template slot-scope="{ row }"><el-tag :type="operationStatusType(row.status)" size="small">{{ operationStatusLabel(row.status) }}</el-tag></template></el-table-column>
        <el-table-column prop="message" label="执行信息" min-width="280" show-overflow-tooltip />
        <el-table-column prop="created_name" label="操作人" width="130" show-overflow-tooltip />
        <el-table-column prop="create_time" label="发起时间" width="165" />
        <el-table-column prop="finished_at" label="完成时间" width="165" />
        <el-table-column label="详情" width="75" fixed="right"><template slot-scope="{ row }"><el-button type="text" @click="operationDetail = row; operationDetailVisible = true">查看</el-button></template></el-table-column>
      </el-table>
    </section>

    <el-dialog title="确认滚动更新" :visible.sync="restartVisible" width="480px" custom-class="workload-confirm-dialog" append-to-body :close-on-click-modal="false" @closed="resetRestart">
      <div class="confirm-scope"><span>环境</span><b>生产</b><span>命名空间</span><b>default</b></div>
      <p>将仅滚动更新无状态工作负载 <strong>{{ selectedWorkload.deployment_name }}</strong> 管理的 Pod，不会影响其他服务。</p>
      <el-form label-position="top"><el-form-item :label="`请输入工作负载名称 ${selectedWorkload.deployment_name} 以确认`"><el-input v-model.trim="restartForm.confirmation_name" autocomplete="off" /></el-form-item></el-form>
      <span slot="footer"><el-button @click="restartVisible = false">取消</el-button><el-button type="danger" :loading="submitting" :disabled="restartForm.confirmation_name !== selectedWorkload.deployment_name" @click="submitRestart">确认滚动更新</el-button></span>
    </el-dialog>

    <el-dialog title="确认扩缩容" :visible.sync="scaleVisible" width="480px" custom-class="workload-confirm-dialog" append-to-body :close-on-click-modal="false" @closed="resetScale">
      <div class="confirm-scope"><span>环境</span><b>生产</b><span>命名空间</span><b>default</b></div>
      <p>无状态工作负载 <strong>{{ selectedWorkload.deployment_name }}</strong> 当前期望副本为 <strong>{{ selectedWorkload.desired_replicas }}</strong>。</p>
      <el-form label-position="top">
        <el-form-item label="目标副本数"><el-input-number v-model="scaleForm.target_replicas" :min="1" :max="maxReplicas" controls-position="right" /></el-form-item>
        <el-form-item :label="`请输入工作负载名称 ${selectedWorkload.deployment_name} 以确认`"><el-input v-model.trim="scaleForm.confirmation_name" autocomplete="off" /></el-form-item>
      </el-form>
      <span slot="footer"><el-button @click="scaleVisible = false">取消</el-button><el-button type="primary" :loading="submitting" :disabled="scaleForm.confirmation_name !== selectedWorkload.deployment_name" @click="submitScale">确认调整副本</el-button></span>
    </el-dialog>
    <el-dialog title="切换生产镜像版本" :visible.sync="imageVisible" width="580px" custom-class="workload-confirm-dialog workload-image-dialog" append-to-body :close-on-click-modal="false" :close-on-press-escape="!submitting" :show-close="!submitting" @close="closeImage">
      <div class="confirm-scope"><span>环境</span><b>生产</b><span>命名空间</span><b>default</b></div>
      <div class="image-workload-name">{{ selectedWorkload.deployment_name }}</div>
      <el-form label-position="top">
        <el-form-item label="容器"><el-select v-model="imageContainer" :disabled="submitting || versionsLoading" placeholder="请选择容器" @change="changeImageContainer"><el-option v-for="item in imageContext.containers || []" :key="item.name" :label="item.name" :value="item.name" /></el-select></el-form-item>
        <el-form-item label="当前镜像"><p class="image-reference">{{ imageContext.current_image || '-' }}</p></el-form-item>
        <el-form-item label="目标版本">
          <el-select v-model="imageForm.target_tag" filterable remote clearable :remote-method="searchVersions" :loading="versionsLoading" :disabled="!imageContainer || submitting" placeholder="搜索并选择镜像 Tag" popper-class="workload-version-options">
            <el-option v-for="item in versions" :key="item.tag" :label="item.tag" :value="item.tag" :disabled="item.is_current || !item.selectable"><div class="version-option-tag">{{ item.tag }}{{ item.is_current ? '（当前版本）' : '' }}</div><div class="version-option-time">{{ item.updated_at || '更新时间未知' }}{{ !item.selectable ? ' · 摘要不可用' : '' }}</div></el-option>
          </el-select>
          <div class="version-list-actions"><el-button type="text" icon="el-icon-refresh" :loading="versionsLoading" :disabled="submitting" @click="reloadVersions">刷新版本</el-button><el-button v-if="versionsHasMore" type="text" icon="el-icon-arrow-down" :loading="versionsLoading" :disabled="submitting" @click="loadImageVersions(true)">加载更多</el-button></div>
          <p v-if="selectedVersion" class="image-reference">{{ imageContext.repository }}:{{ selectedVersion.tag }}</p>
          <p v-if="versionsError" class="version-error" role="alert">{{ versionsError }}</p>
        </el-form-item>
        <el-form-item label="切换原因" required><el-input v-model.trim="imageForm.reason" :disabled="submitting" type="textarea" :rows="2" maxlength="500" show-word-limit /></el-form-item>
      </el-form>
      <span slot="footer"><el-button :disabled="submitting" @click="imageVisible = false">取消</el-button><el-button type="danger" :loading="submitting" :disabled="!canSubmitImage" @click="submitImage">确认切换版本</el-button></span>
    </el-dialog>

    <el-dialog :title="`${operationTypeLabel(operationDetail.operation_type) || '操作'}详情`" :visible.sync="operationDetailVisible" width="640px" custom-class="workload-confirm-dialog workload-detail-dialog" append-to-body>
      <dl class="operation-detail">
        <dt>操作编号</dt><dd>{{ operationDetail.id || '-' }}</dd>
        <dt>环境 / 命名空间</dt><dd>生产 / {{ operationDetail.namespace || 'default' }}</dd>
        <dt>工作负载名称</dt><dd>{{ operationDetail.deployment_name || '-' }}</dd>
        <dt>操作类型</dt><dd>{{ operationTypeLabel(operationDetail.operation_type) }}</dd>
        <template v-if="operationDetail.operation_type === 'scale'">
          <dt>副本变化</dt><dd>{{ replicaChange(operationDetail) }}</dd>
        </template>
        <template v-else-if="operationDetail.previous_replicas !== null && operationDetail.previous_replicas !== undefined">
          <dt>操作时副本数</dt><dd>{{ operationDetail.previous_replicas }}</dd>
        </template>
        <template v-if="operationDetail.operation_type === 'image'">
          <dt>容器</dt><dd>{{ operationDetail.container_name || '-' }}</dd>
          <dt>切换前镜像</dt><dd>{{ operationDetail.previous_image || '-' }}</dd>
          <dt>目标镜像</dt><dd>{{ operationDetail.target_image || '-' }}</dd>
          <dt>操作原因</dt><dd>{{ operationDetail.reason || '-' }}</dd>
        </template>
        <dt v-if="operationDetail.expected_generation">目标 Deployment 版本代数</dt><dd v-if="operationDetail.expected_generation">{{ operationDetail.expected_generation }}</dd>
        <dt>状态</dt><dd><el-tag :type="operationStatusType(operationDetail.status)" size="small">{{ operationStatusLabel(operationDetail.status) }}</el-tag></dd>
        <dt>执行信息</dt><dd>{{ operationDetail.message || '-' }}</dd>
        <dt>操作人</dt><dd>{{ operationDetail.created_name || '-' }}</dd>
        <dt>发起时间</dt><dd>{{ operationDetail.create_time || '-' }}</dd>
        <dt>开始时间</dt><dd>{{ operationDetail.started_at || '-' }}</dd>
        <dt>完成时间</dt><dd>{{ operationDetail.finished_at || '-' }}</dd>
      </dl>
      <span slot="footer"><el-button @click="operationDetailVisible = false">关闭</el-button></span>
    </el-dialog>
  </div>
</template>

<script>
import { changeWorkloadImage, getWorkloadImageVersions, getWorkloadOperations, getWorkloads, restartWorkload, scaleWorkload } from '@/api/k8s'
import Pagination from '@/components/Pagination'

export default {
  name: 'WorkloadManagement',
  components: { Pagination },
  data() {
    return {
      loading: false,
      operationLoading: false,
      submitting: false,
      keyword: '',
      workloads: [],
      workloadPage: 1,
      workloadPageSize: 20,
      operations: [],
      maxReplicas: 20,
      refreshTimer: null,
      pageDisposed: false,
      refreshing: false,
      refreshAgain: false,
      operationPollFailed: false,
      restartVisible: false,
      scaleVisible: false,
      imageVisible: false,
      imageContainer: '',
      imageContext: {},
      imageForm: { target_tag: '', reason: '' },
      versions: [],
      versionsLoading: false,
      versionsError: '',
      versionsHasMore: false,
      versionsOffset: 0,
      versionKeyword: '',
      imageRequestId: 0,
      operationDetail: {},
      operationDetailVisible: false,
      selectedWorkload: {},
      restartForm: { confirmation_name: '' },
      scaleForm: { confirmation_name: '', target_replicas: 1 }
    }
  },
  computed: {
    filteredWorkloads() {
      const keyword = this.keyword.toLowerCase()
      if (!keyword) return this.workloads
      return this.workloads.filter(row => `${row.deployment_name} ${row.current_image}`.toLowerCase().includes(keyword))
    },
    pagedWorkloads() {
      const start = (this.workloadPage - 1) * this.workloadPageSize
      return this.filteredWorkloads.slice(start, start + this.workloadPageSize)
    },
    selectedVersion() { return this.versions.find(item => item.tag === this.imageForm.target_tag) },
    canSubmitImage() {
      return !this.versionsLoading && !this.versionsError && !this.imageContext.paused && !!this.imageContext.resource_version &&
        !!this.selectedVersion && this.selectedVersion.selectable && !this.selectedVersion.is_current &&
        !!this.imageForm.reason &&
        !this.hasActiveOperation(this.selectedWorkload.deployment_name)
    }
  },
  watch: {
    keyword() { this.workloadPage = 1 },
    'filteredWorkloads.length'(total) {
      this.workloadPage = Math.min(this.workloadPage, Math.max(1, Math.ceil(total / this.workloadPageSize)))
    }
  },
  created() { this.loadAll() },
  beforeDestroy() { this.pageDisposed = true; this.imageRequestId++; clearTimeout(this.refreshTimer) },
  methods: {
    async loadAll() {
      if (this.pageDisposed) return
      if (this.refreshing) { this.refreshAgain = true; return }
      this.refreshing = true
      clearTimeout(this.refreshTimer)
      try { await Promise.all([this.loadWorkloads(), this.loadOperations()]) } finally {
        this.refreshing = false
        if (this.refreshAgain && !this.pageDisposed) { this.refreshAgain = false; this.loadAll() } else this.scheduleRefresh()
      }
    },
    loadWorkloads() {
      this.loading = true
      return getWorkloads().then(res => {
        if (this.pageDisposed) return
        this.workloads = res.data.items || []
        this.maxReplicas = res.data.max_replicas || 20
      }).catch(() => {}).finally(() => { if (!this.pageDisposed) this.loading = false })
    },
    loadOperations() {
      this.operationLoading = true
      return getWorkloadOperations({ limit: 20 }).then(res => {
        if (this.pageDisposed) return
        this.operations = res.data.items || []
        this.operationPollFailed = false
        if (this.operationDetailVisible) this.operationDetail = this.operations.find(item => item.id === this.operationDetail.id) || this.operationDetail
      }).catch(() => { this.operationPollFailed = true }).finally(() => { if (!this.pageDisposed) this.operationLoading = false })
    },
    scheduleRefresh() {
      clearTimeout(this.refreshTimer)
      if (!this.pageDisposed && (this.operationPollFailed || this.operations.some(item => ['queued', 'running'].includes(item.status)))) {
        this.refreshTimer = setTimeout(() => this.loadAll(), 5000)
      }
    },
    hasActiveOperation(deploymentName) { return this.operations.some(item => item.deployment_name === deploymentName && ['queued', 'running'].includes(item.status)) },
    openRestart(row) { this.selectedWorkload = row; this.restartVisible = true },
    openScale(row) { this.selectedWorkload = row; this.scaleForm.target_replicas = row.desired_replicas || 1; this.scaleVisible = true },
    resetRestart() { this.restartForm = { confirmation_name: '' }; this.selectedWorkload = {} },
    resetScale() { this.scaleForm = { confirmation_name: '', target_replicas: 1 }; this.selectedWorkload = {} },
    openImage(row) {
      this.selectedWorkload = row
      this.imageContext = { containers: row.containers || [] }
      this.imageContainer = ''
      this.imageForm = { target_tag: '', reason: '' }
      this.versions = []
      this.versionsError = ''
      this.versionKeyword = ''
      this.versionsHasMore = false
      this.versionsOffset = 0
      this.imageVisible = true
      this.loadImageVersions()
    },
    closeImage() { this.imageRequestId++; this.versionsLoading = false },
    changeImageContainer() { this.versionKeyword = ''; this.loadImageVersions() },
    searchVersions(keyword) { this.versionKeyword = keyword.trim(); this.loadImageVersions() },
    reloadVersions() { this.versionKeyword = ''; this.loadImageVersions() },
    async loadImageVersions(append = false) {
      if (!this.imageVisible || this.pageDisposed) return
      const requestId = ++this.imageRequestId
      this.versionsLoading = true
      this.versionsError = ''
      if (!append) { this.versions = []; this.imageForm.target_tag = ''; this.versionsHasMore = false }
      try {
        if (!/^[a-zA-Z0-9_.-]*$/.test(this.versionKeyword)) { this.versionsError = 'Tag 搜索仅支持字母、数字、下划线、点和连字符'; return }
        const res = await getWorkloadImageVersions(this.selectedWorkload.deployment_name, { container_name: this.imageContainer, offset: append ? this.versionsOffset : 0, keyword: this.versionKeyword })
        if (this.pageDisposed || !this.imageVisible || requestId !== this.imageRequestId) return
        const data = res.data
        const changed = this.imageContext.resource_version && (this.imageContext.resource_version !== data.resource_version || this.imageContext.deployment_uid !== data.deployment_uid)
        if (changed) this.imageForm.target_tag = ''
        this.imageContext = data
        this.imageContainer = data.container_name
        const items = append ? [...this.versions, ...data.items] : data.items
        this.versions = items.filter((item, index) => items.findIndex(candidate => candidate.tag === item.tag) === index)
        this.versionsHasMore = data.has_more
        this.versionsOffset = data.next_offset
        if (data.paused) this.versionsError = '工作负载已暂停更新，请先核对 Kubernetes 状态'
        else if (data.strategy_type && data.strategy_type !== 'RollingUpdate') this.versionsError = '工作负载不是滚动更新策略，已停止镜像切换'
      } catch (error) {
        if (!this.pageDisposed && this.imageVisible && requestId === this.imageRequestId) this.versionsError = error.message || '镜像版本读取失败，请重试'
      } finally {
        if (!this.pageDisposed && requestId === this.imageRequestId) this.versionsLoading = false
      }
    },
    async submitImage() {
      if (this.submitting || !this.canSubmitImage) return
      this.submitting = true
      try {
        const res = await changeWorkloadImage(this.selectedWorkload.deployment_name, {
          confirmation_name: this.selectedWorkload.deployment_name, reason: this.imageForm.reason,
          container_name: this.imageContainer, expected_image: this.imageContext.current_image,
          resource_version: this.imageContext.resource_version, deployment_uid: this.imageContext.deployment_uid,
          target_tag: this.selectedVersion.tag, target_digest: this.selectedVersion.digest
        })
        if (this.pageDisposed) return
        this.operations = [res.data, ...this.operations.filter(item => item.id !== res.data.id)]
        this.$message.success('版本切换已提交，正在等待目标版本 Pod 就绪')
        this.imageVisible = false
        this.loadAll()
      } catch (_) {
        if (!this.pageDisposed) this.imageForm.target_tag = ''
      } finally { this.submitting = false }
    },
    imageTag(image) { const name = (image || '').split('@')[0].split('/').pop(); return name.includes(':') ? name.split(':').pop() : (image || '-') },
    submitRestart() {
      this.submitting = true
      restartWorkload(this.selectedWorkload.deployment_name, this.restartForm).then(() => {
        this.$message.success('滚动更新已提交，正在等待 Pod 就绪')
        this.restartVisible = false
        this.loadAll()
      }).catch(() => {}).finally(() => { this.submitting = false })
    },
    submitScale() {
      this.submitting = true
      scaleWorkload(this.selectedWorkload.deployment_name, this.scaleForm).then(() => {
        this.$message.success('扩缩容已提交，正在等待副本就绪')
        this.scaleVisible = false
        this.loadAll()
      }).catch(() => {}).finally(() => { this.submitting = false })
    },
    replicaChange(row) { return row.operation_type === 'scale' ? `${row.previous_replicas === null ? '-' : row.previous_replicas} → ${row.target_replicas}` : (row.previous_replicas === null ? '-' : row.previous_replicas) },
    operationTypeLabel(value) { return ({ scale: '扩缩容', image: '版本切换', restart: '滚动更新' })[value] || value },
    workloadStatusLabel(value) { return ({ healthy: '运行中', deploying: '更新中', abnormal: '异常', image_mismatch: '镜像异常', not_found: '未找到' })[value] || '未知' },
    operationStatusLabel(value) { return ({ queued: '等待执行', running: '执行中', success: '完成', failed: '失败', interrupted: '已中断' })[value] || value },
    operationStatusType(value) { return ({ queued: 'info', running: 'warning', success: 'success', failed: 'danger', interrupted: 'info' })[value] || 'info' }
  }
}
</script>

<style lang="scss" scoped>
.workload-page { min-width: 0; }
.workload-scope { display: flex; flex-wrap: wrap; gap: 12px 28px; margin: 18px 0; color: #52657f; font-size: 13px; }
.workload-scope b { margin-right: 8px; color: #253858; }
.replica-limit { cursor: help; }
.workload-page .page-toolbar ::v-deep .el-input { width: 320px; }
.workload-table { width: 100%; }
.workload-pagination { margin-top: 16px; padding: 12px 0; background: transparent; }
.workload-status { display: inline-flex; align-items: center; gap: 7px; color: #52657f; font-size: 13px; white-space: nowrap; }
.workload-status i { width: 8px; height: 8px; border: 1px solid currentColor; border-radius: 50%; }
.workload-status.is-healthy { color: #47a447; }
.workload-status.is-deploying { color: #d99a19; }
.workload-status.is-abnormal, .workload-status.is-image_mismatch { color: #d9534f; }
.workload-status.is-not_found { color: #8492a6; }
.workload-image { color: #66758c; font-size: 13px; }
.operation-section { margin-top: 28px; padding-top: 20px; border-top: 1px solid #e7edf5; }
.section-heading { margin-bottom: 14px; }
.section-heading h3 { margin: 0 0 6px; color: #253858; font-size: 16px; }
.section-heading span { color: #8492a6; font-size: 13px; }
.confirm-scope { display: flex; flex-wrap: wrap; gap: 6px 12px; margin-bottom: 14px; color: #66758c; font-size: 13px; }
.confirm-scope b { color: #253858; }
.confirm-scope span:nth-of-type(2) { margin-left: 12px; }
.workload-mobile-list { display: none; }
.image-workload-name { color: #253858; font-size: 16px; font-weight: 600; margin-bottom: 18px; overflow-wrap: anywhere; }
.image-reference { margin: 0; color: #52657f; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
.version-list-actions { display: flex; gap: 16px; }
.version-error { color: #d9534f; font-size: 13px; line-height: 1.6; margin-bottom: 0; overflow-wrap: anywhere; }
.operation-detail { margin: 0; }
.operation-detail dt { color: #8492a6; font-size: 13px; margin-bottom: 6px; }
.operation-detail dd { color: #253858; line-height: 1.6; margin: 0 0 16px; overflow-wrap: anywhere; white-space: pre-wrap; }

@media (max-width: 900px) {
  .workload-page .page-toolbar ::v-deep .el-input { width: 100%; }
  .workload-table { display: none; }
  .workload-mobile-list { display: grid; gap: 10px; }
  .workload-mobile-item { padding: 14px; border: 1px solid #e7edf5; border-radius: 6px; background: #fff; }
  .workload-mobile-title, .workload-mobile-stats, .workload-mobile-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
  .workload-mobile-title strong { min-width: 0; overflow: hidden; color: #253858; font-size: 15px; text-overflow: ellipsis; white-space: nowrap; }
  .workload-mobile-image, .workload-mobile-detail { margin: 10px 0; overflow-wrap: anywhere; color: #66758c; font-size: 12px; line-height: 1.6; }
  .workload-mobile-stats { justify-content: flex-start; color: #52657f; font-size: 13px; }
  .workload-mobile-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .workload-mobile-actions .el-button { margin-left: 0; min-width: 0; min-height: 40px; }
  .workload-mobile-actions .el-button:last-child { grid-column: 1 / -1; }
  .workload-pagination ::v-deep .el-pagination { padding: 2px 0; white-space: normal; }
  .workload-pagination ::v-deep .el-pagination__total { display: block; margin-bottom: 8px; }
  .workload-pagination ::v-deep .el-pagination.is-background .btn-prev,
  .workload-pagination ::v-deep .el-pagination.is-background .btn-next,
  .workload-pagination ::v-deep .el-pagination.is-background .el-pager li { min-width: 28px; margin: 0; }
  .operation-table { font-size: 12px; }
  .operation-table ::v-deep th, .operation-table ::v-deep td { padding: 8px 0; }
}
</style>

<style lang="scss">
.workload-image-dialog .el-select { width: 100%; }
.workload-confirm-dialog .el-dialog__body p, .workload-confirm-dialog .el-form-item__label { overflow-wrap: anywhere; }
.workload-detail-dialog .el-dialog__body { max-height: calc(100vh - 200px); overflow-y: auto; }
.workload-version-options { max-width: calc(100vw - 32px); }
.workload-version-options .el-select-dropdown__item { height: auto; min-height: 56px; padding: 8px 16px; line-height: 20px; white-space: normal; }
.workload-version-options .version-option-tag { overflow-wrap: anywhere; }
.workload-version-options .version-option-time { color: #8492a6; font-size: 12px; font-weight: normal; }
@media (max-width: 900px) {
  .workload-confirm-dialog { width: calc(100% - 28px) !important; margin-top: 8vh !important; }
  .workload-confirm-dialog .el-dialog__body { padding: 16px 20px; }
  .workload-confirm-dialog .el-dialog__footer { padding: 12px 20px 20px; }
  .workload-confirm-dialog .el-dialog__footer > span { display: flex; gap: 10px; }
  .workload-confirm-dialog .el-dialog__footer .el-button { flex: 1; margin-left: 0; }
}
</style>
