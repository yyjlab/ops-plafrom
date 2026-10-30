// Run against a local frontend; all API requests are fulfilled with synthetic data.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { chromium } = require('playwright')

const baseURL = process.env.WORKLOAD_PREVIEW_URL || 'http://127.0.0.1:9093'
assert.equal(new URL(baseURL).hostname, '127.0.0.1')
const digest = 'sha256:' + 'a'.repeat(64)
const oldImage = 'swr.example/prod/orders:pro12'
const targetImage = `swr.example/prod/orders:pro11@${digest}`
const workload = {
  deployment_name: 'orders-api', current_image: oldImage, health_status: 'healthy', health_detail: '副本已全部就绪',
  ready_replicas: 3, desired_replicas: 3, available_replicas: 3,
  containers: [{ name: 'api', image: oldImage }, { name: 'metrics', image: 'swr.example/prod/metrics:pro12' }]
}
const tags = [
  { tag: '202610201100', updated_at: '2026-10-20 11:00:00', digest, selectable: true, is_current: false },
  { tag: 'pro12', updated_at: '2026-10-19 11:00:00', digest, selectable: true, is_current: true },
  { tag: 'pro11', updated_at: '2026-10-18 11:00:00', digest, selectable: true, is_current: false }
]

async function verifyOperationDetail(page, rowIndex, title, expectedFields, absentFields = []) {
  await page.locator('.operation-table .el-table__fixed-right').getByRole('button', { name: '查看' }).nth(rowIndex).click()
  const dialog = page.getByRole('dialog', { name: title, exact: true })
  await dialog.waitFor({ state: 'visible' })
  const fields = await dialog.locator('.operation-detail').evaluate(element => Object.fromEntries(
    [...element.querySelectorAll('dt')].map(label => [label.textContent.trim(), label.nextElementSibling.textContent.trim()])
  ))
  for (const [label, value] of Object.entries(expectedFields)) assert.equal(fields[label], value, `${title}: ${label}`)
  for (const label of absentFields) assert.equal(fields[label], undefined, `${title} must not show ${label}`)
  assert(await dialog.evaluate(element => {
    const bounds = element.getBoundingClientRect()
    return bounds.left >= 0 && bounds.right <= window.innerWidth + 1 && element.scrollWidth <= element.clientWidth + 1
  }), `${title} must fit the viewport`)
  await dialog.getByRole('button', { name: '关闭', exact: true }).click()
  await dialog.waitFor({ state: 'hidden' })
}

async function verifyPolling() {
  const source = fs.readFileSync(path.join(__dirname, '../src/views/containers/WorkloadManagement.vue'), 'utf8')
  const code = source.split('<script>')[1].split('</script>')[0].replace(/^import .+$/gm, '').replace('export default', 'return')
  const make = (readOperations, timer, readVersions = () => {}) => {
    const component = new Function('getWorkloadOperations', 'getWorkloads', 'setTimeout', 'clearTimeout', 'getWorkloadImageVersions', 'Pagination', code)(
      readOperations, () => Promise.resolve({ data: { items: [] } }), timer, () => {}, readVersions, {})
    const page = component.data()
    Object.entries(component.methods).forEach(([key, method]) => { page[key] = method.bind(page) })
    return { page, component }
  }
  let resolve, timers = 0
  const { page, component } = make(() => new Promise(done => { resolve = done }), () => { timers++ })
  const request = page.loadAll()
  component.beforeDestroy.call(page)
  resolve({ data: { items: [{ status: 'running' }] } })
  await request
  assert.equal(timers, 0, 'destroyed pages must not recreate polling')
  const failed = make(() => Promise.reject(new Error('simulated timeout')), () => { timers++ })
  await failed.page.loadAll()
  assert.equal(timers, 1, 'read failure must schedule another poll')
  let resolveVersions
  const late = make(() => {}, () => {}, () => new Promise(done => { resolveVersions = done }))
  late.page.imageVisible = true
  late.page.selectedWorkload = workload
  const pendingVersions = late.page.loadImageVersions()
  late.page.closeImage()
  late.page.imageVisible = false
  resolveVersions({ data: { items: tags, container_name: 'api' } })
  await pendingVersions
  assert.deepEqual(late.page.versions, [], 'closed dialogs must ignore late version responses')
}

async function run() {
  const browser = await chromium.launch({ headless: true, channel: process.env.PLAYWRIGHT_CHANNEL || 'msedge' })
  try {
    for (const viewport of [{ width: 1440, height: 1000 }, { width: 390, height: 1000 }, { width: 320, height: 900 }]) {
      const context = await browser.newContext({ viewport })
      const auth = fs.readFileSync(path.join(__dirname, '../src/utils/auth.js'), 'utf8').match(/^const TokenKey = '([^']+)'/m)[1]
      await context.addCookies([{ name: auth, value: 'synthetic-local-session', url: baseURL }])
      let operations = [], writes = []
      let workloadReads = 0
      let records = [workload, ...Array.from({ length: 44 }, (_, index) => ({ ...workload, deployment_name: `service-${String(index + 1).padStart(2, '0')}` }))]
      await context.route('**/*', async route => {
        const url = new URL(route.request().url())
        if (url.origin !== baseURL) return route.abort()
        if (!url.pathname.includes('/api/')) return route.continue()
        let data
        if (url.pathname.endsWith('/auth/profile')) data = { id: 1, username: 'local-review', display_name: '本地验证', roles: ['system_admin'] }
        else if (url.pathname.endsWith('/workloads')) { workloadReads++; data = { items: records, max_replicas: 20 } }
        else if (url.pathname.endsWith('/workloads/operations')) data = { items: operations }
        else if (url.pathname.endsWith('/image-versions')) {
          const container = url.searchParams.get('container_name') || ''
          data = { resource_version: '12', deployment_uid: 'uid', paused: false, containers: workload.containers,
            container_name: container, current_image: container ? oldImage : '', repository: 'swr.example/prod/orders',
            items: container ? tags.filter(tag => tag.tag.includes(url.searchParams.get('keyword') || '')) : [],
            has_more: false, next_offset: tags.length }
        } else if (url.pathname.endsWith('/image') && route.request().method() === 'POST') {
          writes.push(route.request().postDataJSON())
          data = { id: 1, deployment_name: 'orders-api', operation_type: 'image', status: 'success', container_name: 'api',
            previous_image: oldImage, target_image: targetImage, reason: '验证历史版本回退', previous_replicas: 3, target_replicas: null,
            namespace: 'default', expected_generation: 12, created_name: 'local-review', create_time: '2026-10-20 11:00:00',
            started_at: '2026-10-20 11:00:01', finished_at: '2026-10-20 11:00:05', message: '操作完成' }
          operations = [data]
        } else throw new Error('Unexpected API in isolated test: ' + url.pathname)
        await route.fulfill({ json: { code: '0000', msg: 'success', data } })
      })
      const page = await context.newPage()
      const errors = []
      page.on('pageerror', error => errors.push(error.message))
      await page.goto(baseURL + '/containers/workloads')
      const names = viewport.width > 900 ? '.workload-table > .el-table__body-wrapper tbody tr td:first-child .cell' : '.workload-mobile-item .workload-mobile-title strong'
      const expectPage = (count, first) => page.waitForFunction(({ names, count, first }) => {
        const items = document.querySelectorAll(names)
        return items.length === count && (!count || items[0].textContent.trim() === first)
      }, { names, count, first })
      const pagination = page.locator('.workload-pagination')
      await expectPage(20, 'orders-api')
      const readsBeforePaging = workloadReads
      await pagination.locator('.btn-next').click()
      await expectPage(20, 'service-20')
      await pagination.locator('.btn-next').click()
      await expectPage(5, 'service-40')
      assert.equal(workloadReads, readsBeforePaging, 'paging must not refetch or write workloads')
      const searchInput = page.locator('.page-toolbar input')
      await searchInput.fill('SERVICE-44')
      await expectPage(1, 'service-44')
      assert.equal(await pagination.locator('.number.active').innerText(), '1')
      await searchInput.fill('')
      await expectPage(20, 'orders-api')
      await pagination.locator('.btn-next').click()
      await expectPage(20, 'service-20')
      await pagination.locator('.btn-next').click()
      await expectPage(5, 'service-40')
      const refresh = async () => {
        const response = page.waitForResponse(res => new URL(res.url()).pathname.endsWith('/workloads'))
        await page.locator('.page-heading').getByRole('button', { name: '刷新' }).click()
        await response
      }
      await refresh()
      await expectPage(5, 'service-40')
      records = records.slice(0, 21)
      await refresh()
      await expectPage(1, 'service-20')
      assert.equal(await pagination.locator('.number.active').innerText(), '2')
      await searchInput.fill('no-such-workload')
      await expectPage(0)
      assert(await pagination.isHidden())
      await searchInput.fill('')
      await expectPage(20, 'orders-api')
      records = [workload, ...Array.from({ length: 144 }, (_, index) => ({ ...workload, deployment_name: `service-${index + 1}` }))]
      await refresh()
      await expectPage(20, 'orders-api')
      await page.waitForFunction(() => document.querySelector('.workload-pagination .el-pagination__total').textContent.includes('145'))
      const boundsOfPager = await pagination.boundingBox()
      assert(boundsOfPager.x >= 0 && boundsOfPager.x + boundsOfPager.width <= viewport.width, 'pagination must fit the viewport')
      assert(await pagination.evaluate(element => element.scrollWidth <= element.clientWidth), 'pagination controls must not overflow')
      assert(await pagination.evaluate(element => {
        const tops = [...element.querySelectorAll('.btn-prev, .el-pager, .btn-next')].map(item => item.getBoundingClientRect().top)
        return Math.max(...tops) - Math.min(...tops) < 1
      }), 'page navigation must stay on one row')
      if (process.env.WORKLOAD_SCREENSHOT_DIR) {
        fs.mkdirSync(process.env.WORKLOAD_SCREENSHOT_DIR, { recursive: true })
        await pagination.screenshot({ path: path.join(process.env.WORKLOAD_SCREENSHOT_DIR, `workload-pagination-${viewport.width}.png`) })
      }
      records = [workload]
      await refresh()
      await expectPage(1, 'orders-api')
      assert.equal(writes.length, 0, 'paging, searching and refreshing must be read-only')
      console.log(`Workload pagination, search and refresh checks passed at ${viewport.width}px`)
      const switchButton = viewport.width > 900 ? page.locator('.workload-table').getByRole('button', { name: '切换版本' }) : page.locator('.workload-mobile-list').getByRole('button', { name: '切换版本' })
      try { await switchButton.click({ timeout: 10000 }) } catch (error) {
        console.error('Preview diagnostics:', page.url(), errors, (await page.locator('body').innerText()).slice(0, 1500))
        throw error
      }
      const dialog = page.getByRole('dialog', { name: '切换生产镜像版本', exact: true })
      const confirm = dialog.getByRole('button', { name: '确认切换版本' })
      assert(await confirm.isDisabled())
      await dialog.locator('.el-select').first().click()
      await page.locator('.el-select-dropdown:visible').getByText('api', { exact: true }).click()
      await dialog.locator('.el-select').nth(1).click()
      await page.locator('.workload-version-options:visible .el-select-dropdown__item.is-disabled').getByText('pro12（当前版本）', { exact: true }).waitFor({ state: 'visible' })
      if (viewport.width === 1440) {
        const search = page.waitForResponse(response => response.url().includes('/image-versions') && response.url().includes('keyword=pro11'))
        await dialog.locator('.el-select').nth(1).locator('input').fill('pro11')
        await search
      }
      await page.locator('.workload-version-options:visible').getByText('pro11', { exact: true }).click()
      assert(await confirm.isDisabled(), 'reason must be required')
      assert.equal(await dialog.getByText(/请输入工作负载名称/).count(), 0, 'image switch must not require typing the workload name')
      await dialog.locator('textarea').fill('   ')
      assert(await confirm.isDisabled(), 'a blank reason must not enable submission')
      await dialog.locator('textarea').fill('验证历史版本回退')
      await page.waitForFunction(() => !document.querySelector('.workload-image-dialog .el-dialog__footer .el-button--danger').disabled)
      const bounds = await dialog.boundingBox()
      assert(bounds.x >= 0 && bounds.x + bounds.width <= viewport.width, 'dialog must fit viewport')
      const screenshots = process.env.WORKLOAD_SCREENSHOT_DIR
      if (screenshots) {
        fs.mkdirSync(screenshots, { recursive: true })
        await page.screenshot({ path: path.join(screenshots, `image-switch-${viewport.width}.png`), fullPage: true })
      }
      assert.equal(writes.length, 0, 'choosing a version must not trigger a write')
      const submission = page.waitForResponse(response => response.url().endsWith('/image') && response.request().method() === 'POST')
      await confirm.click()
      await submission
      assert.equal(writes.length, 1)
      assert.equal(writes[0].confirmation_name, workload.deployment_name)
      assert.equal(writes[0].container_name, 'api')
      assert.equal(writes[0].target_tag, 'pro11')
      assert.equal(writes[0].target_digest, digest)
      assert.equal(writes[0].expected_image, oldImage)
      await verifyOperationDetail(page, 0, '版本切换详情', {
        '操作编号': '1', '环境 / 命名空间': '生产 / default', '工作负载名称': 'orders-api', '操作类型': '版本切换',
        '操作时副本数': '3', '容器': 'api', '切换前镜像': oldImage, '目标镜像': targetImage, '操作原因': '验证历史版本回退',
        '目标 Deployment 版本代数': '12', '状态': '完成', '执行信息': '操作完成', '操作人': 'local-review',
        '发起时间': '2026-10-20 11:00:00', '开始时间': '2026-10-20 11:00:01', '完成时间': '2026-10-20 11:00:05'
      }, ['副本变化'])
      const common = { namespace: 'default', deployment_name: 'orders-api', created_name: 'local-review', create_time: '2026-10-20 11:01:00', started_at: '', finished_at: '', expected_generation: null }
      operations = [operations[0],
        { ...common, id: 2, operation_type: 'restart', status: 'interrupted', previous_replicas: 0, message: '后端重启，操作结果未确认' },
        { ...common, id: 3, operation_type: 'scale', status: 'failed', previous_replicas: 0, target_replicas: 2, message: '等待副本就绪超时' }
      ]
      await refresh()
      await page.waitForFunction(() => document.querySelectorAll('.operation-table .el-table__fixed-right tbody tr').length === 3)
      await verifyOperationDetail(page, 1, '滚动更新详情', {
        '操作编号': '2', '工作负载名称': 'orders-api', '操作类型': '滚动更新', '操作时副本数': '0',
        '状态': '已中断', '执行信息': '后端重启，操作结果未确认', '开始时间': '-', '完成时间': '-'
      }, ['副本变化', '容器', '切换前镜像', '目标镜像', '操作原因', '目标 Deployment 版本代数'])
      await verifyOperationDetail(page, 2, '扩缩容详情', {
        '操作编号': '3', '操作类型': '扩缩容', '副本变化': '0 → 2', '状态': '失败', '执行信息': '等待副本就绪超时'
      }, ['操作时副本数', '容器', '切换前镜像', '目标镜像', '操作原因'])
      assert.equal(writes.length, 1, 'viewing all operation details must not trigger additional writes')
      assert.deepEqual(errors, [])
      await context.close()
      console.log(`Isolated image switch and all operation details passed at ${viewport.width}px`)
    }
    await verifyPolling()
    console.log('Polling retry and page-destruction checks passed')
  } finally { await browser.close() }
}

run().catch(error => { console.error(error); process.exitCode = 1 })
