<template>
  <div class="page-shell"><div class="page-heading"><div><h2>角色管理</h2><p>当前平台固定启用系统管理员和普通用户两种角色</p></div></div><el-table v-loading="loading" :data="items" class="data-table"><el-table-column label="角色" min-width="160"><template slot-scope="{ row }">{{ roleLabel(row.name) }}</template></el-table-column><el-table-column prop="description" label="说明" min-width="260" /><el-table-column label="访问权限" min-width="300"><template slot-scope="{ row }"><el-tag v-for="permission in row.permissions" :key="permission" size="mini" class="role-tag">{{ permission }}</el-tag></template></el-table-column><el-table-column prop="user_count" label="用户数" width="100" /></el-table></div>
</template>
<script>
import { getRoles } from '@/api/user'
export default { data() { return { loading: false, items: [] } }, created() { this.loading = true; getRoles().then(res => { this.items = res.data || [] }).finally(() => { this.loading = false }) }, methods: { roleLabel(name) { return name === 'system_admin' ? '系统管理员' : '普通用户' } }}
</script>
