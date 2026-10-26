// Local UI regression only: every API is mocked and external requests are blocked.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { chromium, webkit, devices } = require('playwright')

const baseURL = process.env.RELEASE_PREVIEW_URL || 'http://127.0.0.1:9095'
assert.equal(new URL(baseURL).hostname, '127.0.0.1')
const service = 'recovery-partner-manage'
const longService = 'recovery-' + 'long-service-name-'.repeat(6) + 'frontend'
const names = [service, longService, ...Array.from({ length: 30 }, (_, index) => `example-service-${index}`)]
const scenarios = [
  { engine: 'webkit', width: 390, height: 844, mobile: true },
  { engine: 'webkit', width: 320, height: 568, mobile: true },
  { engine: 'webkit', width: 430, height: 932, mobile: true },
  { engine: 'webkit', width: 440, height: 956, mobile: true },
  { engine: 'webkit', width: 844, height: 390, mobile: true },
  { engine: 'webkit', width: 956, height: 440, mobile: true },
  { engine: 'webkit', width: 1440, height: 1000, mobile: false },
  { engine: 'chromium', width: 390, height: 844, mobile: true },
  { engine: 'chromium', width: 1440, height: 1000, mobile: false }
]

async function verifyLabels(dialog) {
  const columns = await dialog.locator('.service-picker-list').evaluate(element => getComputedStyle(element).gridTemplateColumns.split(' ').length)
  if (await dialog.evaluate(() => window.innerWidth <= 600)) assert.equal(columns, 1, 'phone service choices must use one column')
  const results = await dialog.locator('.service-picker-list .el-checkbox').evaluateAll(items => items.map(item => {
    const label = item.querySelector('.el-checkbox__label')
    const range = document.createRange()
    range.selectNodeContents(label)
    const bounds = item.getBoundingClientRect()
    return { name: label.textContent.trim(), width: bounds.width,
      fits: [...range.getClientRects()].every(rect => rect.left >= bounds.left - 1 && rect.right <= bounds.right + 1 && rect.bottom <= bounds.bottom + 1) }
  }))
  assert(results.length > 0, 'service choices must exist')
  for (const item of results) assert(item.width > 80 && item.fits, `service name is clipped: ${JSON.stringify(item)}`)
  assert(await dialog.evaluate(element => element.scrollWidth <= element.clientWidth + 1), 'dialog must not overflow horizontally')
}

async function run() {
  const auth = fs.readFileSync(path.join(__dirname, '../src/utils/auth.js'), 'utf8').match(/^const TokenKey = '([^']+)'/m)[1]
  for (const scenario of scenarios) {
    const browser = await (scenario.engine === 'webkit' ? webkit.launch({ headless: true }) : chromium.launch({ headless: true, channel: 'msedge' }))
    try {
      const context = await browser.newContext({ ...(scenario.mobile ? devices['iPhone 13'] : {}), viewport: { width: scenario.width, height: scenario.height } })
      context.setDefaultTimeout(10000)
      await context.addCookies([{ name: auth, value: 'synthetic-local-session', url: baseURL }])
      const writes = [], errors = []
      await context.route('**/*', async route => {
        const request = route.request(), url = new URL(request.url())
        if (url.origin !== baseURL) return route.abort()
        if (!url.pathname.includes('/api/')) return route.continue()
        if (request.method() !== 'GET') { writes.push(url.pathname); return route.abort() }
        let data
        if (url.pathname.endsWith('/auth/profile')) data = { id: 1, username: 'local-review', roles: ['system_admin'] }
        else if (url.pathname.endsWith('/release-service-templates')) data = ['frontend', 'backend'].flatMap(release_type => names.map(service_name => ({ release_type, service_name })))
        else if (url.pathname.endsWith('/defaults')) data = { branch: 'origin/master', frontend_interval_seconds: 60, backend_interval_seconds: 20, namespace: 'default' }
        else if (/\/(pre|prod)-releases$/.test(url.pathname)) data = { items: [], total: 0 }
        else { errors.push('Unexpected API: ' + url.pathname); return route.abort() }
        await route.fulfill({ json: { code: '0000', msg: 'success', data } })
      })
      const page = await context.newPage()
      page.on('pageerror', error => errors.push(error.message))
      for (const environment of ['pre', 'prod']) {
        await page.goto(`${baseURL}/applications/${environment}`)
        await page.getByText('前端发布', { exact: true }).click()
        try {
          await page.locator('.template-actions button').filter({ hasText: '选择服务' }).click({ timeout: 10000 })
        } catch (error) {
          console.error('Picker diagnostics:', page.url(), errors, (await page.locator('body').innerText()).slice(0, 2000))
          if (process.env.RELEASE_SCREENSHOT_DIR) {
            fs.mkdirSync(process.env.RELEASE_SCREENSHOT_DIR, { recursive: true })
            await page.screenshot({ path: path.join(process.env.RELEASE_SCREENSHOT_DIR, 'picker-error.png'), fullPage: true })
          }
          throw error
        }
        const dialog = page.getByRole('dialog', { name: '选择前端服务', exact: true })
        await dialog.locator('.el-checkbox').first().waitFor({ state: 'visible' })
        const search = dialog.getByPlaceholder('搜索服务名称')
        await search.fill(service)
        await page.waitForFunction(() => document.querySelectorAll('.service-picker-list .el-checkbox').length === 1)
        await verifyLabels(dialog)
        await dialog.getByText(service, { exact: true }).click()
        const directory = process.env.RELEASE_SCREENSHOT_DIR
        if (directory) {
          fs.mkdirSync(directory, { recursive: true })
          await page.screenshot({ path: path.join(directory, `${scenario.engine}-${scenario.width}-${environment}.png`), fullPage: true })
        }
        await dialog.getByRole('button', { name: '覆盖输入框' }).click()
        assert.equal(await page.locator('.release-form textarea').inputValue(), service)
        await page.locator('.template-actions button').filter({ hasText: '选择服务' }).click()
        await dialog.getByText(service, { exact: true }).waitFor({ state: 'visible' })
        assert(await dialog.getByRole('checkbox', { name: service, exact: true }).isChecked())
        await verifyLabels(dialog)
        await dialog.getByText(longService, { exact: true }).click()
        await search.fill(longService)
        await page.waitForFunction(() => document.querySelectorAll('.service-picker-list .el-checkbox').length === 1)
        await verifyLabels(dialog)
        await dialog.getByRole('button', { name: '追加到输入框' }).click()
        assert.equal(await page.locator('.release-form textarea').inputValue(), `${service}\n${longService}`)
        await page.locator('.template-actions button').filter({ hasText: '选择服务' }).click()
        await search.fill('no-matching-service')
        await page.waitForFunction(() => document.querySelectorAll('.service-picker-list .el-checkbox').length === 0)
        await search.fill(service)
        await dialog.getByText(service, { exact: true }).waitFor({ state: 'visible' })
        await verifyLabels(dialog)
        await dialog.getByRole('button', { name: 'Close', exact: true }).click()
        assert.deepEqual(writes, [], 'choosing services must never publish or create templates')
        assert.deepEqual(errors, [])
        console.log(`${scenario.engine} ${scenario.width}x${scenario.height} ${environment}: service labels and selection passed`)
      }
      await context.close()
    } finally { await browser.close() }
  }
}

run().catch(error => { console.error(error); process.exitCode = 1 })
