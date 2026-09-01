<template>
  <div class="page-shell">
    <div class="page-heading">
      <div><h2>任务管理</h2><p>维护定时任务并支持即时手动执行</p></div>
      <el-button type="primary" icon="el-icon-plus" @click="openCreate">创建任务</el-button>
    </div>
    <div class="page-toolbar">
      <el-input v-model="query.keyword" clearable placeholder="任务名称" @keyup.enter.native="search" />
      <el-select v-model="query.enabled" clearable placeholder="启用状态" @change="search"><el-option label="启用" :value="1" /><el-option label="停用" :value="0" /></el-select>
      <el-button type="primary" icon="el-icon-search" @click="search">查询</el-button>
    </div>
    <el-table v-loading="loading" :data="items" class="data-table">
      <el-table-column prop="name" label="任务名称" min-width="150" />
      <el-table-column label="类型" width="100"><template slot-scope="{ row }">{{ typeLabel(row.type) }}</template></el-table-column>
      <el-table-column prop="cron" label="Cron" min-width="150" />
      <el-table-column label="启用" width="90"><template slot-scope="{ row }"><el-tag :type="row.enabled ? 'success' : 'info'" size="small">{{ row.enabled ? '启用' : '停用' }}</el-tag></template></el-table-column>
      <el-table-column label="失败通知" width="110"><template slot-scope="{ row }"><el-tag :type="row.notify_on_failure ? 'warning' : 'info'" size="small">{{ row.notify_on_failure ? '已开启' : '未开启' }}</el-tag></template></el-table-column>
      <el-table-column label="最近状态" width="110"><template slot-scope="{ row }"><el-tag :type="statusType(row.status)" size="small">{{ row.status }}</el-tag></template></el-table-column>
      <el-table-column prop="description" label="说明" min-width="180" show-overflow-tooltip />
      <el-table-column label="操作" width="220" fixed="right"><template slot-scope="{ row }"><el-button type="text" @click="openEdit(row)">编辑</el-button><el-button type="text" @click="run(row)">执行</el-button><el-button type="text" @click="$router.push({ path: '/tasks/logs', query: { task_id: row.id } })">日志</el-button><el-button type="text" class="danger-action" @click="remove(row)">删除</el-button></template></el-table-column>
    </el-table>
    <pagination v-show="total" :total="total" :page.sync="query.page" :limit.sync="query.limit" @pagination="load" />

    <el-dialog :title="editing ? '编辑任务' : '创建任务'" :visible.sync="dialogVisible" width="920px" top="5vh" class="task-dialog" append-to-body @open="initEditor" @closed="resetForm">
      <el-form ref="form" :model="form" :rules="rules" label-position="top" class="task-form">
        <el-row :gutter="18">
          <el-col :span="12"><el-form-item label="任务名称" prop="name"><el-input v-model="form.name" placeholder="输入任务名称" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="Cron"><el-input v-model="form.cron" placeholder="例如 0 2 * * *；留空表示仅手动执行" /></el-form-item></el-col>
        </el-row>
        <el-form-item label="任务类型" prop="type" class="task-type-field">
          <el-radio-group v-model="form.type" @change="changeTaskType"><el-radio-button label="shell">Shell</el-radio-button><el-radio-button label="python">Python</el-radio-button></el-radio-group>
        </el-form-item>
        <el-form-item label="执行命令" prop="command"><el-input v-model="form.command" placeholder="必须包含 ${script_path}" /><div class="command-help">${script_path} 会在执行时自动替换为临时脚本文件路径，请勿填写本机固定脚本路径。</div></el-form-item>
        <el-form-item label="脚本内容" prop="content" class="script-content-field"><textarea ref="scriptEditor" /></el-form-item>
        <el-row :gutter="18">
          <el-col :span="18"><el-form-item label="任务说明"><el-input v-model="form.description" placeholder="补充任务用途或执行说明" /></el-form-item></el-col>
          <el-col :span="6"><el-form-item label="启用"><el-switch v-model="form.enabled" :active-value="1" :inactive-value="0" /></el-form-item></el-col>
        </el-row>
        <el-form-item label="失败通知"><el-switch v-model="form.notify_on_failure" :active-value="1" :inactive-value="0" active-text="任务失败或超时时通知" /><div class="command-help">保存前会校验已配置可用的 SMTP 收件人或钉钉机器人；通知内容不包含原始错误输出。</div></el-form-item>
        <el-form-item v-if="form.notify_on_failure" label="收件邮箱"><el-input v-model.trim="form.notify_emails" placeholder="多个邮箱用逗号分隔；留空则只发送钉钉通知" /></el-form-item>
      </el-form>
      <div slot="footer"><el-button @click="dialogVisible = false">取消</el-button><el-button type="primary" :loading="saving" @click="submit">保存</el-button></div>
    </el-dialog>
  </div>
</template>

<script>
import CodeMirror from 'codemirror'
import 'codemirror/lib/codemirror.css'
import 'codemirror/theme/material.css'
import 'codemirror/mode/python/python'
import 'codemirror/mode/shell/shell'
import Pagination from '@/components/Pagination'
import { createTask, deleteTask, getTasks, runTask, updateTask } from '@/api/task'

const defaultCommand = type => (type === 'python' ? 'python ${script_path}' : 'bash ${script_path}')
const empty = () => ({ name: '', type: 'shell', cron: '', command: defaultCommand('shell'), content: '', description: '', enabled: 1, notify_on_failure: 0, notify_emails: '' })

export default {
  components: { Pagination },
  data() {
    const validateCommand = (rule, value, callback) => callback(value.includes('${script_path}') ? undefined : new Error('执行命令必须包含 ${script_path}'))
    return {
      loading: false,
      saving: false,
      items: [],
      total: 0,
      query: { page: 1, limit: 20, keyword: '', enabled: null },
      dialogVisible: false,
      editing: null,
      editor: null,
      previousType: 'shell',
      form: empty(),
      rules: {
        name: [{ required: true, message: '请输入任务名称', trigger: 'blur' }],
        command: [{ required: true, validator: validateCommand, trigger: 'blur' }],
        content: [{ required: true, message: '请输入脚本内容', trigger: 'change' }]
      }
    }
  },
  created() { this.load() },
  beforeDestroy() {
    if (this.editor) this.editor.toTextArea()
  },
  methods: {
    load() {
      this.loading = true
      getTasks({ page: this.query.page, page_size: this.query.limit, keyword: this.query.keyword, enabled: this.query.enabled }).then(res => {
        this.items = res.data.items || []
        this.total = res.data.total || 0
      }).finally(() => { this.loading = false })
    },
    search() {
      this.query.page = 1
      this.load()
    },
    openCreate() {
      this.editing = null
      this.form = empty()
      this.previousType = this.form.type
      this.dialogVisible = true
    },
    openEdit(row) {
      this.editing = row.id
      this.form = { ...empty(), ...row, command: row.command || defaultCommand(row.type) }
      this.previousType = this.form.type
      this.dialogVisible = true
    },
    initEditor() {
      this.$nextTick(() => {
        if (!this.editor) {
          this.editor = CodeMirror.fromTextArea(this.$refs.scriptEditor, {
            lineNumbers: true,
            indentUnit: 4,
            tabSize: 4,
            indentWithTabs: false,
            lineWrapping: false,
            theme: 'material',
            mode: this.editorMode(this.form.type)
          })
          this.editor.on('change', editor => { this.form.content = editor.getValue() })
        }
        this.editor.setOption('mode', this.editorMode(this.form.type))
        this.editor.setValue(this.form.content || '')
        this.editor.refresh()
      })
    },
    changeTaskType(type) {
      if (!this.form.command || this.form.command === defaultCommand(this.previousType)) this.form.command = defaultCommand(type)
      this.previousType = type
      if (this.editor) this.editor.setOption('mode', this.editorMode(type))
    },
    editorMode(type) { return type === 'python' ? 'python' : 'shell' },
    resetForm() {
      this.form = empty()
      if (this.$refs.form) this.$refs.form.clearValidate()
    },
    submit() {
      if (this.editor) this.form.content = this.editor.getValue()
      this.$refs.form.validate(valid => {
        if (!valid) return
        if (!this.form.content.trim()) return this.$message.warning('请输入脚本内容')
        this.saving = true
        const request = this.editing ? updateTask(this.editing, this.form) : createTask(this.form)
        request.then(() => {
          this.$message.success('已保存')
          this.dialogVisible = false
          this.load()
        }).finally(() => { this.saving = false })
      })
    },
    run(row) {
      this.$confirm(`立即执行任务 ${row.name}？`, '确认执行').then(() => runTask(row.id)).then(() => {
        this.$message.success('任务已开始执行')
        this.load()
      }).catch(() => {})
    },
    remove(row) {
      this.$confirm(`删除任务 ${row.name}？`, '确认删除', { type: 'warning' }).then(() => deleteTask(row.id)).then(() => {
        this.$message.success('已删除')
        this.load()
      }).catch(() => {})
    },
    typeLabel(type) { return type === 'shell' ? 'Shell' : 'Python' },
    statusType(status) { return status === 'success' ? 'success' : status === 'running' ? 'warning' : status === 'failed' || status === 'timeout' ? 'danger' : 'info' }
  }
}
</script>

<style lang="scss" scoped>
.task-form ::v-deep .el-form-item { margin-bottom: 18px; }
.task-form ::v-deep .el-form-item__label { padding-bottom: 8px; color: #4e5b73; font-weight: 600; line-height: 20px; }
.task-type-field { margin-bottom: 16px !important; }
.script-content-field { margin-bottom: 18px !important; }
.command-help { margin-top: 7px; color: #8590a6; font-size: 12px; line-height: 18px; }
.script-content-field ::v-deep .CodeMirror { height: clamp(300px, 42vh, 480px); border: 1px solid #303030; border-radius: 4px; font-family: Consolas, 'Courier New', monospace; font-size: 13px; line-height: 1.6; }
.task-dialog ::v-deep .el-dialog__body { padding: 20px 28px 8px; }
</style>
