<template>
  <div class="page-shell">
    <div class="page-heading">
      <div><h2>应用服务</h2><p>项目服务台账</p></div>
      <el-button v-if="isAdmin" type="primary" icon="el-icon-plus" @click="openCreate">新增服务</el-button>
    </div>
    <div class="page-toolbar">
      <el-select v-model="query.project_group" clearable filterable placeholder="项目组" @change="search">
        <el-option label="全部项目组" value="" />
        <el-option v-for="group in projectGroups" :key="group" :label="group" :value="group" />
      </el-select>
      <el-input v-model="query.keyword" clearable placeholder="服务、项目、负责人或数据库" @clear="search" @keyup.enter.native="search" />
      <el-button type="primary" icon="el-icon-search" @click="search">查询</el-button>
    </div>
    <el-table v-loading="loading" :data="items" row-key="id" class="data-table" empty-text="暂无应用服务数据">
      <el-table-column prop="service_name" label="服务名称" min-width="150" show-overflow-tooltip />
      <el-table-column prop="project_name" label="项目名称" min-width="150" show-overflow-tooltip />
      <el-table-column prop="project_owner" label="项目负责人" width="120" />
      <el-table-column prop="project_group" label="项目组" min-width="120" show-overflow-tooltip />
      <el-table-column label="数据库" min-width="160" show-overflow-tooltip><template slot-scope="{ row }"><span>{{ (row.databases || []).join('、') || '-' }}</span></template></el-table-column>
      <el-table-column label="代码地址" width="100" align="center"><template slot-scope="{ row }"><el-link v-if="row.repository_url" :href="row.repository_url" target="_blank" type="primary" :underline="false">打开</el-link><span v-else>-</span></template></el-table-column>
      <el-table-column label="Jenkins(测试环境)" width="150" align="center"><template slot-scope="{ row }"><el-link v-if="row.jenkins_url" :href="row.jenkins_url" target="_blank" type="primary" :underline="false">打开</el-link><span v-else>-</span></template></el-table-column>
      <el-table-column prop="remark" label="备注" align="center" min-width="180" show-overflow-tooltip />
      <el-table-column prop="update_time" label="更新时间" width="175" />
      <el-table-column v-if="isAdmin" label="操作" width="140" fixed="right"><template slot-scope="{ row }"><el-button type="text" @click="openEdit(row)">编辑</el-button><el-button type="text" class="danger-action" @click="remove(row)">删除</el-button></template></el-table-column>
    </el-table>
    <pagination v-show="total" :total="total" :page.sync="query.page" :limit.sync="query.limit" @pagination="load" />

    <el-dialog :title="form.id ? '编辑应用服务' : '新增应用服务'" :visible.sync="formVisible" width="820px" top="10vh" class="service-dialog" append-to-body @closed="resetForm">
      <el-form ref="serviceForm" :model="form" :rules="rules" label-position="top" class="service-form">
        <el-row :gutter="18">
          <el-col :span="12"><el-form-item label="服务名称" prop="service_name"><el-input v-model.trim="form.service_name" placeholder="例如：recovery-order" maxlength="100" show-word-limit /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="项目名称"><el-input v-model.trim="form.project_name" placeholder="例如：订单服务" maxlength="100" show-word-limit /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="项目负责人"><el-input v-model.trim="form.project_owner" placeholder="输入负责人姓名" maxlength="100" show-word-limit /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="项目组"><el-input v-model.trim="form.project_group" placeholder="例如：回收组" maxlength="100" show-word-limit /></el-form-item></el-col>
          <el-col :span="24"><el-form-item label="数据库"><el-select v-model="form.databases" multiple filterable allow-create default-first-option placeholder="输入数据库名后按回车，可关联多个" class="database-select"><el-option v-for="database in databaseOptions" :key="database" :label="database" :value="database" /></el-select></el-form-item></el-col>
          <el-col :span="24"><el-form-item label="代码地址" prop="repository_url"><el-input v-model.trim="form.repository_url" placeholder="https://codehub-cn-south-1.devcloud.huaweicloud.com/group/project" maxlength="500" show-word-limit /></el-form-item></el-col>
          <el-col :span="24"><el-form-item label="Jenkins 地址" prop="jenkins_url"><el-input v-model.trim="form.jenkins_url" placeholder="https://test-jenkins.shunhs.cn/job/project" maxlength="500" show-word-limit /></el-form-item></el-col>
          <el-col :span="24"><el-form-item label="备注"><el-input v-model.trim="form.remark" type="textarea" :rows="3" placeholder="补充服务用途、依赖或其他说明" maxlength="500" show-word-limit /></el-form-item></el-col>
        </el-row>
      </el-form>
      <div slot="footer"><el-button @click="formVisible = false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></div>
    </el-dialog>
  </div>
</template>

<script>
import Pagination from '@/components/Pagination'
import { createApplicationService, deleteApplicationService, getApplicationServiceGroups, getApplicationServices, updateApplicationService } from '@/api/application-service'

const emptyForm = () => ({ id: null, service_name: '', project_name: '', project_owner: '', project_group: '', databases: [], repository_url: '', jenkins_url: '', remark: '' })
const validUrl = value => !value || /^https?:\/\//i.test(value)

export default {
  components: { Pagination },
  data() {
    const validateUrl = (rule, value, callback) => callback(validUrl(value) ? undefined : new Error('链接必须以 http:// 或 https:// 开头'))
    return {
      loading: false,
      saving: false,
      items: [],
      total: 0,
      projectGroups: [],
      query: { page: 1, limit: 20, keyword: '', project_group: '' },
      formVisible: false,
      form: emptyForm(),
      rules: {
        service_name: [{ required: true, message: '请输入服务名称', trigger: 'blur' }],
        repository_url: [{ validator: validateUrl, trigger: 'blur' }],
        jenkins_url: [{ validator: validateUrl, trigger: 'blur' }]
      }
    }
  },
  computed: {
    isAdmin() { return this.$store.getters.roles.includes('system_admin') },
    databaseOptions() {
      return [...new Set(this.items.flatMap(item => item.databases || []))].sort()
    }
  },
  created() { this.load(); this.loadProjectGroups() },
  methods: {
    load() {
      this.loading = true
      getApplicationServices({ page: this.query.page, page_size: this.query.limit, keyword: this.query.keyword, project_group: this.query.project_group }).then(res => {
        this.items = res.data.items || []
        this.total = res.data.total || 0
      }).finally(() => { this.loading = false })
    },
    loadProjectGroups() {
      getApplicationServiceGroups().then(res => { this.projectGroups = res.data || [] })
    },
    search() {
      this.query.page = 1
      this.load()
    },
    openCreate() {
      this.form = emptyForm()
      this.formVisible = true
    },
    openEdit(row) {
      this.form = { ...emptyForm(), ...row, databases: [...(row.databases || [])] }
      this.formVisible = true
    },
    resetForm() {
      this.form = emptyForm()
      if (this.$refs.serviceForm) this.$refs.serviceForm.clearValidate()
    },
    save() {
      this.$refs.serviceForm.validate(valid => {
        if (!valid) return
        this.saving = true
        const data = { ...this.form }
        const request = data.id ? updateApplicationService(data.id, data) : createApplicationService(data)
        request.then(() => {
          this.$message.success('已保存')
          this.formVisible = false
          this.load()
          this.loadProjectGroups()
        }).finally(() => { this.saving = false })
      })
    },
    remove(row) {
      this.$confirm(`确认删除服务“${row.service_name}”吗？`, '删除确认', { type: 'warning' }).then(() => {
        deleteApplicationService(row.id).then(() => {
          this.$message.success('已删除')
          this.load()
          this.loadProjectGroups()
        })
      }).catch(() => {})
    }
  }
}
</script>

<style lang="scss" scoped>
.service-form ::v-deep .el-form-item { margin-bottom: 20px; }
.service-form ::v-deep .el-form-item__label { padding: 0 0 8px; color: #4e5b73; font-weight: 600; line-height: 20px; }
.service-form ::v-deep .el-input__inner { height: 40px; }
.database-select { width: 100%; }
.service-form ::v-deep .el-textarea__inner { min-height: 92px !important; }
.service-dialog ::v-deep .el-dialog__body { padding: 22px 28px 8px; }
</style>
