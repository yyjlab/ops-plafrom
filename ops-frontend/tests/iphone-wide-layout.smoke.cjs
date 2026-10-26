// Local layout audit with synthetic responses. Every request is intercepted; no external write can escape.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { webkit, devices } = require('playwright')

const baseURL = 'http://127.0.0.1:9095'
const output = process.env.MOBILE_LAYOUT_SCREENSHOTS
const routes = [
  '/login', '/application-services/release-dashboard', '/applications/pre', '/applications/prod',
  '/applications/backend-status', '/containers/workloads', '/database/slow-queries',
  '/tools/mq-publish', '/system/config'
]
const service = 'recovery-partner-manage'

function sample(url) {
  const path = url.pathname
  if (path.endsWith('/auth/profile')) return { id: 1, username: 'local-review', roles: ['system_admin'] }
  if (path.endsWith('/release-service-templates')) return [{ service_name: service, release_type: 'frontend' }]
  if (path.endsWith('/defaults') && path.includes('releases')) return { branch: 'origin/master', frontend_interval_seconds: 60, backend_interval_seconds: 20, namespace: 'default' }
  if (path.endsWith('/release-dashboard')) return { items: [{ service_name: service, environment: 'prod', release_type: 'frontend', published_time: '2026-10-26 10:00:00', result_type: 'success', result_label: '已完成', publisher: 'example', batch_no: '123' }], total: 1, summary: { completed: 1, failed: 0, processing: 0, stopped: 0 } }
  if (path.endsWith('/backend-service-status')) return { items: [{ service_name: service, environment: 'prod', health_status: 'healthy', health_label: '运行中', health_type: 'success', health_detail: '运行正常', desired_replicas: 1, available_replicas: 1, ready_pods: 1, pod_count: 1, current_image: 'registry.example.com/example/recovery-partner-manage:123', published_time: '2026-10-26 10:00:00', check_time: '2026-10-26 10:01:00' }], total: 1 }
  if (path.endsWith('/backend-service-status/pods')) return { service_name: service, environment: 'prod', health_label: '运行中', health_detail: '运行正常', desired_replicas: 1, available_replicas: 1, ready_pods: 1, pod_count: 1, pods: [{ name: `${service}-pod`, ready: true, phase: 'Running', running_time: '1小时', restart_count: 0, image: 'registry.example.com/example/recovery-partner-manage:123', containers: ['app'] }] }
  if (path.endsWith('/containers/workloads')) return { items: [{ deployment_name: service, namespace: 'default', desired_replicas: 1, ready_replicas: 1, available_replicas: 1, health_status: 'healthy', current_image: 'registry.example.com/example/recovery-partner-manage:123', containers: [{ name: 'app', image: 'registry.example.com/example/recovery-partner-manage:123' }] }], max_replicas: 20 }
  if (path.endsWith('/containers/workloads/operations')) return { items: [] }
  if (path.endsWith('/image-versions')) return { deployment_uid: 'synthetic-deployment', resource_version: '1', container_name: 'app', containers: [{ name: 'app', image: 'registry.example.com/example/recovery-partner-manage:123' }], current_image: 'registry.example.com/example/recovery-partner-manage:123', repository: 'registry.example.com/example/recovery-partner-manage', items: [], has_more: false, next_offset: 0 }
  if (path.endsWith('/database/slow-queries/overview')) return {}
  if (path.endsWith('/database/slow-queries/trend')) return []
  if (path.endsWith('/database/slow-queries/governance-summary')) return { summary: {}, groups: [], owners: [], effects: [], effects_total: 0 }
  if (path.endsWith('/database/slow-queries/filters')) return { instances: [], databases: [], owners: [], project_groups: [] }
  if (path.endsWith('/database/slow-queries')) return { items: [], total: 0 }
  if (path.endsWith('/mq-publish/defaults')) return { configured: true, message: '本地模拟配置', exchange_name: 'amq.default', interval_seconds: 0.5, delivery_mode: 2 }
  if (path.endsWith('/mq-publish')) return { items: [{ id: 1, exchange_name: 'amq.default', routing_key: 'example.queue', headers_json: '{"trace":"example"}', total_count: 1, success_count: 1, failure_count: 0, status: 'success', interval_seconds: 0.5, created_name: 'example', create_time: '2026-10-26 10:00:00' }], total: 1 }
  if (path.endsWith('/mq-publish/1')) return { id: 1, exchange_name: 'amq.default', routing_key: 'example.queue', headers_json: '{"trace":"example"}', status: 'success', interval_seconds: 0.5, items: [{ sequence: 1, payload: '{"sample":true}', status: 'success', http_status: 200, routed: true, response_message: '已路由', finished_at: '2026-10-26 10:00:01' }] }
  if (path.endsWith('/system/config')) return { email: {}, dingtalk: {} }
  if (path.endsWith('/pre-releases') || path.endsWith('/prod-releases')) return { items: [], total: 0 }
  return {}
}

async function run() {
  const token = fs.readFileSync(path.join(__dirname, '../src/utils/auth.js'), 'utf8').match(/^const TokenKey = '([^']+)'/m)[1]
  const browser = await webkit.launch({ headless: true })
  try {
    for (const viewport of [{ width: 390, height: 844 }, { width: 440, height: 956 }, { width: 956, height: 440 }, { width: 1440, height: 1000 }].filter(value => !process.env.MOBILE_LAYOUT_WIDTH || value.width === Number(process.env.MOBILE_LAYOUT_WIDTH))) {
      for (const routePath of routes.filter(value => !process.env.MOBILE_LAYOUT_ROUTE || value === process.env.MOBILE_LAYOUT_ROUTE)) {
        if (routePath === '/login' && viewport.width === 1440) continue
        const context = await browser.newContext({ ...devices['iPhone 13'], viewport })
        const writes = [], errors = []
        if (routePath !== '/login') await context.addCookies([{ name: token, value: 'synthetic-local-session', url: baseURL }])
        await context.route('**/*', async route => {
          const request = route.request(), url = new URL(request.url())
          if (url.origin !== baseURL) return route.abort()
          if (!url.pathname.includes('/api/')) return route.continue()
          if (request.method() === 'POST' && url.pathname.endsWith('/mq-publish/preview')) {
            return route.fulfill({ json: { code: '0000', msg: 'success', data: { total_count: 1, preview: ['{"sample":true}'] } } })
          }
          if (request.method() !== 'GET') { writes.push(url.pathname); return route.abort() }
          await route.fulfill({ json: { code: '0000', msg: 'success', data: sample(url) } })
        })
        const page = await context.newPage()
        page.on('pageerror', error => errors.push(error.message))
        await page.goto(baseURL + routePath)
        await page.waitForTimeout(500)
        const result = await page.evaluate(() => {
          const root = document.querySelector('.page-shell, .login-container')
          const bounds = root && root.getBoundingClientRect()
          return {
            location: location.pathname,
            viewport: window.innerWidth,
            bodyWidth: document.body.scrollWidth,
            rootWidth: bounds && bounds.width,
            rootRight: bounds && bounds.right,
            title: document.querySelector('.page-heading h2, .login-panel h2')?.textContent,
            dialogs: [...document.querySelectorAll('.el-dialog')].map(el => ({ width: el.getBoundingClientRect().width, display: getComputedStyle(el).display }))
          }
        })
        console.log(`${viewport.width} ${routePath} ${JSON.stringify(result)} errors=${JSON.stringify(errors)}`)
        assert.equal(result.location, routePath)
        assert(result.rootWidth > 0 && result.rootRight <= viewport.width + 1, `${routePath} root exceeds viewport`)
        if (viewport.width <= 991 && routePath === '/application-services/release-dashboard') {
          assert(await page.locator('.dashboard-mobile-card').isVisible())
          assert(await page.locator('.dashboard-toolbar').evaluate(el => [...el.children].every(child => child.getBoundingClientRect().right <= el.getBoundingClientRect().right + 1)))
        }
        if (viewport.width <= 991 && routePath === '/applications/backend-status') {
          assert(await page.locator('.backend-mobile-card').isVisible())
          assert(await page.locator('.status-toolbar').evaluate(el => [...el.children].every(child => child.getBoundingClientRect().right <= el.getBoundingClientRect().right + 1)))
          await page.locator('.backend-mobile-card button').click()
          const dialog = page.locator('.backend-pod-dialog')
          await dialog.locator('.backend-mobile-pod-card').waitFor()
          assert((await dialog.boundingBox()).width <= viewport.width)
          assert(await dialog.locator('.backend-mobile-pod-card').isVisible())
          await dialog.locator('.backend-mobile-pod-card button').click()
          const logDialog = page.locator('.backend-log-dialog')
          await logDialog.getByPlaceholder('搜索日志内容').waitFor()
          assert((await logDialog.boundingBox()).width <= viewport.width)
        }
        if (viewport.width <= 900 && routePath === '/containers/workloads') {
          const actions = page.locator('.workload-mobile-item .workload-mobile-actions')
          for (const [button, title] of [['滚动更新', '确认滚动更新'], ['扩缩容', '确认扩缩容'], ['切换版本', '切换生产镜像版本']]) {
            await actions.getByRole('button', { name: button }).click()
            const dialog = page.getByRole('dialog', { name: title })
            await dialog.waitFor()
            assert((await dialog.boundingBox()).width <= viewport.width)
            await dialog.getByRole('button', { name: 'Close', exact: true }).click()
            await dialog.waitFor({ state: 'hidden' })
          }
        }
        if (viewport.width <= 900 && routePath === '/database/slow-queries') {
          assert(await page.locator('.filter-toolbar').evaluate(el => {
            const width = el.getBoundingClientRect().width
            const children = [...el.children].filter(child => getComputedStyle(child).display !== 'none')
            return children.every(child => child.getBoundingClientRect().right <= el.getBoundingClientRect().right + 1) &&
              children.filter(child => child.classList.contains('el-select')).every(child => {
                const input = child.querySelector('.el-input')
                return input && input.getBoundingClientRect().width >= width * 0.9
              })
          }))
          await page.getByRole('tab', { name: '治理成效' }).click()
          assert(await page.locator('.filter-toolbar').evaluate(el => [...el.querySelectorAll('.el-select .el-input')].every(child => child.getBoundingClientRect().width >= el.getBoundingClientRect().width * 0.9)))
        }
        if (viewport.width <= 991 && routePath === '/tools/mq-publish') {
          assert(await page.locator('.mq-mobile-card').isVisible())
          await page.locator('.publish-form textarea').last().fill('{"sample":true}')
          await page.getByRole('button', { name: '预览与校验' }).click()
          const preview = page.locator('.mq-preview-dialog')
          await preview.getByText('共 1 条消息', { exact: false }).waitFor()
          assert((await preview.boundingBox()).width <= viewport.width)
          await preview.getByRole('button', { name: '关闭' }).click()
          await preview.waitFor({ state: 'hidden' })
          await page.locator('.mq-mobile-card button').click()
          const dialog = page.locator('.mq-detail-dialog')
          await dialog.locator('.mq-mobile-detail-card').waitFor()
          assert((await dialog.boundingBox()).width <= viewport.width)
          assert(await dialog.locator('.mq-mobile-detail-card').isVisible())
        }
        assert.deepEqual(errors, [])
        await page.waitForTimeout(300)
        if (output) {
          fs.mkdirSync(output, { recursive: true })
          await page.screenshot({ path: path.join(output, `${viewport.width}-${routePath.replaceAll('/', '_')}.png`), fullPage: true })
        }
        assert.deepEqual(writes, [])
        await context.close()
      }
    }
  } finally { await browser.close() }
}

run().catch(error => { console.error(error); process.exitCode = 1 })
