<template>
  <div class="page-shell">
    <div class="page-heading"><div><h2>云服务器清单</h2><p>统一查询华为云云服务器资源</p></div><div><el-button :loading="syncing" icon="el-icon-refresh" @click="sync">同步华为云</el-button><el-button icon="el-icon-refresh" @click="load">刷新</el-button></div></div>
    <div class="page-toolbar"><el-input v-model="query.keyword" clearable placeholder="搜索名称或 IP" @keyup.enter.native="search" /><el-button type="primary" icon="el-icon-search" @click="search">查询</el-button></div>
    <el-table v-loading="loading" :data="items" class="data-table" empty-text="暂无资源数据">
      <el-table-column prop="name" label="主机名称" min-width="160" /><el-table-column prop="instance_id" label="实例 ID" min-width="180" show-overflow-tooltip /><el-table-column prop="private_ip" label="私网 IP" min-width="140" /><el-table-column prop="public_ip" label="公网 IP" min-width="120" /><el-table-column prop="status" label="状态" width="100" /><el-table-column prop="vcpu" label="CPU" width="80" /><el-table-column prop="memory_gb" label="内存(GB)" width="100" /><el-table-column prop="os_type" label="操作系统" min-width="180" show-overflow-tooltip />
    </el-table>
    <pagination v-show="total" :total="total" :page.sync="query.page" :limit.sync="query.limit" @pagination="load" />
  </div>
</template>
<script>
import Pagination from '@/components/Pagination'; import { getServers, syncServers } from '@/api/resource'
export default { components: { Pagination }, data() { return { loading: false, syncing: false, items: [], total: 0, query: { page: 1, limit: 20, keyword: '' }} }, created() { this.load() }, methods: { load() { this.loading = true; getServers({ page: this.query.page, page_size: this.query.limit, keyword: this.query.keyword }).then(res => { this.items = res.data.items || []; this.total = res.data.total || 0 }).finally(() => { this.loading = false }) }, search() { this.query.page = 1; this.load() }, sync() { this.syncing = true; syncServers().then(res => { this.$message.success(res.msg); setTimeout(() => this.load(), 1500) }).finally(() => { this.syncing = false }) } }}
</script>
