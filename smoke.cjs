// Optional isolated regression. Run via browser_test.py so this cannot edit live data.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const { pathToFileURL } = require('node:url')
const path = require('node:path')

const base = process.env.LABELLENS_BASE_URL
const downloads = process.env.LABELLENS_DOWNLOADS
assert.equal(process.env.LABELLENS_TEMP_TEST, '1', 'Run python browser_test.py')
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/)
assert.ok(downloads)
const errors = []
const fileUrl = name => pathToFileURL(path.join(__dirname, name)).href

async function page(browser, { noScript = false, staticPreview = false } = {}) {
  // Each new page gets its own browser context, including a clean sessionStorage.
  const p = await browser.newPage({
    viewport: { width: 1440, height: 990 }, javaScriptEnabled: !noScript,
    acceptDownloads: true, serviceWorkers: 'block',
  })
  p.setDefaultTimeout(7500)
  p.on('pageerror', e => { console.error(e); errors.push(e.message) })
  await p.route(/^https?:\/\//, route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin !== base) {
      errors.push('Unexpected request outside test service: ' + url.origin)
      return route.abort()
    }
    if (staticPreview) {
      if (request.method() === 'GET' && url.pathname === '/preview/index.html') {
        return route.fulfill({ path: path.join(__dirname, 'index.html'), contentType: 'text/html; charset=utf-8' })
      }
      if (request.method() !== 'GET') errors.push('Static preview leaked a write: ' + url.pathname)
      return route.fulfill({ status: 404, body: 'Not found' })
    }
    return route.continue()
  })
  return p
}

async function ready(p, mode) {
  await p.locator('#status').filter({ hasText: mode }).waitFor()
  await p.locator('#list .task').first().waitFor()
  assert.ok(await p.locator('#work').isVisible())
  assert.ok(!(await p.locator('#boot-help').isVisible()))
}

async function verifyWidth(p, width) {
  await p.setViewportSize({ width, height: 960 })
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Overflow at ' + width)
}

async function verifyFallbacks(browser) {
  // A stripped style tag used to leave a page of unresponsive default controls.
  const stripped = await page(browser)
  const standalone = require('node:fs').readFileSync(path.join(__dirname,'index.html'),'utf8')
  await stripped.setContent(standalone.replace(/<style>[^]*?<\/style>/,''))
  await stripped.locator('#boot-message').filter({ hasText: '样式' }).waitFor()
  assert.ok(!(await stripped.locator('#app-root').isVisible()))
  await stripped.close()
  for (const url of [fileUrl('index.html'), base + '/']) {
    const p = await page(browser, { noScript: true })
    await p.goto(url)
    await p.locator('#boot-help').waitFor()
    assert.match(await p.locator('#boot-help').innerText(), /JavaScript|脚本|浏览器|预览/)
    for (const selector of ['#work', '#sopbar', '#metrics', '#importBtn']) {
      assert.ok(!(await p.locator(selector).isVisible()), 'Unexpected inactive UI ' + selector)
    }
    await p.close()
  }
  for (const [url, staticPreview] of [[fileUrl('layout.html'), false], [base + '/preview/index.html', true]]) {
    const p = await page(browser, { staticPreview })
    await p.goto(url)
    await ready(p, '独立版')
    await p.click('#sopbar button')
    await p.locator('#guideLabels').waitFor()
    await p.click('nav [data-page=work]')
    await p.click('#importBtn')
    await p.locator('#raw').waitFor()
    await p.click('#close')
    await p.click('[data-label=delivery]')
    await p.fill('#note', '入口复核')
    await p.click('#save')
    await waitCount(p, 'pending', 9)
    await p.close()
  }
}

async function verifyResume(browser) {
  const p = await page(browser)
  await p.goto(fileUrl('index.html'))
  await ready(p,'独立版')
  await p.screenshot({path:'standalone.png',fullPage:true})
  await p.click('#stepImport')
  await p.fill('#raw','编号,语言,评论,标签\nD1,中文,请问还有优惠吗,商品属性\nD2,中文,请问还有优惠吗？,优惠')
  await p.click('#check')
  await p.click('#confirmImport')
  await waitCount(p,'pending',2)
  await p.click('#save')
  await p.locator('#formError').filter({hasText:'最终标签'}).waitFor()
  await p.click('[data-label=promo]')
  await p.fill('#note','询问优惠资格')
  await p.locator('#list .task').nth(1).click()
  await p.locator('#list .task').first().click()
  assert.equal(await p.inputValue('#note'),'询问优惠资格')
  assert.equal(await p.getAttribute('[data-label=promo]', 'aria-pressed'),'true')
  await p.press('#note','Control+Enter')
  await waitCount(p,'pending',1)
  await p.click('[data-label=product]')
  await p.fill('#note','待统一口径')
  await p.click('#save')
  await waitCount(p,'done',2)
  await p.click('#stepExport')
  assert.ok(await p.isDisabled('[data-mode=final]'))
  await p.click('#close')
  const [dl]=await Promise.all([p.waitForEvent('download'),p.click('#backup')])
  const checkpoint=path.join(downloads,'session.llprogress.json')
  await dl.saveAs(checkpoint)
  await p.close()
  const restored=await page(browser)
  await restored.goto(fileUrl('layout.html'))
  await ready(restored,'独立版')
  await restored.click('#restore')
  await restored.setInputFiles('#progressFile',checkpoint)
  await restored.click('#resume')
  await waitCount(restored,'done',2)
  await restored.click('#sopbar [data-page=insight]')
  await restored.locator('#conflicts button').first().waitFor()
  assert.equal(await restored.locator('#conflicts button').count(),2)
  await restored.click('#insight [data-queue=inconsistent]')
  await waitCount(restored,'inconsistent',2)
  await restored.locator('#list .task').last().click()
  await restored.locator('details').filter({hasText:'待统一口径'}).waitFor()
  await restored.click('[data-label=promo]')
  await restored.fill('#note','确认两条评论均在咨询活动')
  await restored.click('#save')
  await restored.click('#stepExport')
  assert.ok(await restored.isEnabled('[data-mode=final]'))
  await restored.close()
}

async function waitCount(p, tab, count) {
  await p.waitForFunction(([key, n]) => {
    const button = document.querySelector('#tabs [data-tab="' + key + '"]')
    return button && Number(button.textContent.match(/\d+/)?.[0]) === n
  }, [tab, count])
}

async function exerciseSeed(p) {
  const click = selector => p.click(selector)
  await click('#sopbar button')
  await p.locator('#guideLabels').waitFor()
  await click('nav [data-page=work]')
  await click('#planBtn')
  await click('#apply')
  await click('#clearPlan')
  await click('[data-label=delivery]')
  await p.fill('#note', '用户询问发货')
  await click('#save')
  await waitCount(p, 'pending', 9)
  await click('#tabs [data-tab=done]')
  await click('.task')
  await click('#reopen')
  // An empty explanation must not mutate the completed decision.
  await waitCount(p, 'pending', 9)
  await p.fill('#note', '再确认')
  await click('#reopen')
  await waitCount(p, 'pending', 10)
  await click('#tabs [data-tab=pending]')
  await p.fill('#note', '需要订单上下文')
  await click('#escalate')
  await waitCount(p, 'escalated', 1)
  await click('#tabs [data-tab=escalated]')
  await click('[data-label=delivery]')
  await p.fill('#note', '确认发货')
  await click('#save')
  await waitCount(p, 'escalated', 0)
  await click('nav [data-page=insight]')
  await p.locator('.statline').first().waitFor()
  await verifyWidth(p, 375)
  await verifyWidth(p, 1440)
  await click('#auditGroups button:not(:disabled)')
  await p.fill('#basis', '扩大抽查')
  await click('#recall')
  await p.locator('.task .hot').first().waitFor()
  await click('nav [data-page=insight]')
  await p.locator('.statline').first().waitFor()
  await click('[data-filter=conflict]')
  await click('[data-peer="0"]')
}

async function reviewAndDeliver(p, mode, source) {
  const csv = source === 'csv'
  const text = csv ? '请问,什么时候发货？' : '退款进度怎么样'
  const label = csv ? 'delivery' : 'refund'
  const count = csv ? 2 : 1
  const note = csv ? '询问发货时间' : '询问退款进度'
  await p.click('#importBtn')
  if (csv) {
    const data = '\uFEFF编号,语言,评论,标签\r\nL-02,中文,"请问,什么时候发货？",优惠\r\nL-03,英语,I need a refund,售后\r\n'
    await p.setInputFiles('#file', { name: '批次-客服.csv', mimeType: 'text/csv', buffer: Buffer.from(data, 'utf8') })
    await p.waitForFunction(() => document.querySelector('#raw').value.includes('L-03'))
  } else {
    await p.fill('#raw', '编号\t语言\t评论\t标签\n01\t中文\t退款进度怎么样\t物流')
  }
  await p.fill('#sample', '0')
  await p.click('#check')
  await p.locator('#preview').filter({ hasText: text }).waitFor()
  await p.click('#confirmImport')
  await p.locator('.task').filter({ hasText: text }).waitFor()
  await waitCount(p, 'pending', 1)
  assert.equal(await p.locator('#metrics strong').first().innerText(), String(count))
  await p.click('#exportBtn')
  assert.ok(await p.isDisabled('[data-mode=final]'), 'Pending rows must block final delivery')
  await p.click('#modal [data-queue=pending]')
  await p.locator('#modal').waitFor({state:'hidden'})
  await p.click('[data-label=' + label + ']')
  await p.fill('#note', note)
  await p.click('#save')
  await waitCount(p, 'done', count)
  await p.reload()
  await ready(p, mode === 'file' ? '独立版' : '本机服务')
  await waitCount(p, 'pending', 0)
  await waitCount(p, 'done', count)
  await p.click('#tabs [data-tab=done]')
  await p.locator('.task').filter({ hasText: text }).click()
  await p.locator('#detail details').filter({ hasText: note }).waitFor()
  await p.click('#exportBtn')
  const [dl] = await Promise.all([p.waitForEvent('download'), p.click('[data-mode=final]')])
  assert.match(dl.suggestedFilename(), /^LabelLens-[a-f0-9]{20}-final\.zip$/i)
  await dl.saveAs(path.join(downloads, mode + '-' + source + '.zip'))
  assert.equal(await dl.failure(), null)
  if (await p.locator('#modal').isVisible()) await p.click('#close')
}

async function main() {
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  try {
    await verifyFallbacks(browser)
    await verifyResume(browser)
    for (const mode of ['file', 'service']) {
      const p = await page(browser)
      await p.goto(mode === 'file' ? fileUrl('index.html') : base + '/')
      await ready(p, mode === 'file' ? '独立版' : '本机服务')
      assert.equal(await p.locator('.task').count(), 6)
      for (const width of [320,375,768,1024,1440]) await verifyWidth(p, width)
      if (mode === 'service') {
        await p.screenshot({ path: 'desktop.png', fullPage: true })
        await verifyWidth(p, 390)
        await p.screenshot({ path: 'mobile.png', fullPage: true })
        await verifyWidth(p, 1440)
      }
      await exerciseSeed(p)
      await reviewAndDeliver(p, mode, 'paste')
      await reviewAndDeliver(p, mode, 'csv')
      await p.close()
    }
    assert.deepEqual(errors, [])
    console.log('Passed: no-script, legacy entry, static host, file and service review/import/download')
  } finally {
    await browser.close()
  }
}
main().catch(e => { console.error(e); process.exitCode = 1 })
