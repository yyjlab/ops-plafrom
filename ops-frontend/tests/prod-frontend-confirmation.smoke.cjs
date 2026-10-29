// No network or Vue mount: exercise the page's confirmation flow with mocked APIs.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const source = fs.readFileSync(path.join(__dirname, '../src/views/applications/ProdDeployments.vue'), 'utf8')
const code = source.split('<script>')[1].split('</script>')[0].replace(/^import .+$/gm, '').replace('export default', 'return')
const preview = { data: { items: [
  { name: 'old', ok: true, publish_mode: 'legacy' },
  { name: 'sync', ok: true, publish_mode: 'preprod' },
  { name: 'build', ok: true, publish_mode: 'build' },
  { name: 'failed', ok: false, publish_mode: 'preprod' }
] } }

function makePage(createRelease) {
  const component = new Function('Pagination', 'precheckProdRelease', 'createProdRelease', code)(
    {}, () => Promise.resolve(preview), createRelease)
  const page = component.data()
  Object.entries(component.methods).forEach(([key, method]) => { page[key] = method.bind(page) })
  Object.entries(component.computed).forEach(([key, getter]) => { Object.defineProperty(page, key, { get: getter.bind(page) }) })
  page.$message = { success() {}, warning() {} }
  page.load = () => {}
  page.form = { release_type: 'frontend', branch: 'approved-branch', interval_seconds: 0, jobs_content: 'old\nsync\nbuild\nfailed', build_jobs: ['build'] }
  return page
}

async function run() {
  const sent = []
  const page = makePage(payload => { sent.push(payload); return Promise.resolve({ msg: 'created' }) })
  await page.runPrecheck(true)
  assert.deepEqual(page.pendingReleasePayload.confirmed_frontend_modes, { old: 'legacy', sync: 'preprod', build: 'build' })
  // Form changes while the confirmation is open must not alter approved inputs or modes.
  page.form.branch = 'unconfirmed-branch'
  page.form.build_jobs.push('sync')
  page.form.jobs_content = 'different-service'
  await page.confirmPrecheckRelease()
  assert.equal(sent.length, 1)
  assert.equal(sent[0].branch, 'approved-branch')
  assert.deepEqual(sent[0].build_jobs, ['build'])
  assert.deepEqual(sent[0].confirmed_frontend_modes, { old: 'legacy', sync: 'preprod', build: 'build' })
  assert.equal(sent[0].skip_failed_precheck, true)

  let attempts = 0
  const rejected = makePage(() => { attempts++; return Promise.reject(new Error('mode changed; recheck required')) })
  await rejected.runPrecheck(true)
  await rejected.confirmPrecheckRelease()
  assert.equal(rejected.precheckVisible, false)
  assert.equal(rejected.pendingReleasePayload, null)
  assert.equal(rejected.submitting, false)
  assert.equal(rejected.form.jobs_content, 'old\nsync\nbuild\nfailed')
  await rejected.confirmPrecheckRelease()
  assert.equal(attempts, 1, 'rejected confirmation cannot be reused')
  await rejected.runPrecheck(true)
  assert.equal(rejected.precheckVisible, true, 'a new precheck allows confirmation again')

  const backend = makePage(() => Promise.resolve({}))
  backend.form.release_type = 'backend'
  await backend.runPrecheck(true)
  assert.deepEqual(backend.pendingReleasePayload.confirmed_frontend_modes, {})
  console.log('Production frontend confirmation smoke checks passed')
}

run().catch(error => { console.error(error); process.exitCode = 1 })
