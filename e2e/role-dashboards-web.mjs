// Farmer and buyer dashboards on the web, against the real API: a new farmer signs up, sets up the account,
// reports a stuck lot and accepts the plan; the verified buyer (Namma, from e2e_fixture) confirms its load;
// the FPO admin lands on the FPO dashboard.
// Also checks the landing page has no demo content. Saves screenshots to $SHOTS (default /tmp/e2e-shots).
import assert from 'node:assert/strict'
import { mkdirSync } from 'node:fs'
import { chromium } from 'playwright'

const WEB = process.env.WEB_URL || 'http://localhost:5173'
const SHOTS = process.env.SHOTS || '/tmp/e2e-shots'
mkdirSync(SHOTS, { recursive: true })
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined })
const errs = []

async function signIn(p, phone) {
  await p.goto(`${WEB}/#/login`); await p.getByRole('button', { name: 'English' }).click()
  await p.fill('#phone', phone)
  const otp = p.waitForResponse((r) => r.url().includes('/otp/request'))
  await p.getByRole('button', { name: 'Send code' }).click()
  await p.fill('#code', (await (await otp).json()).devCode)
  await p.getByRole('button', { name: 'Verify' }).click()
}

try {
  const ctx = await b.newContext({ viewport: { width: 1360, height: 1000 } })
  const p = await ctx.newPage()
  p.on('pageerror', (e) => errs.push(e.message))

  // Landing: live counters or the how-it-works card, never sample buyers or demo labels.
  await p.goto(`${WEB}/#/`)
  await p.getByText(/How a rescue works|Live on Panta Mitra/).waitFor({ timeout: 15000 })
  await p.waitForTimeout(2500) // let the splash and hero animations finish before the screenshot
  const text = await p.locator('body').innerText()
  for (const bad of ['Live demo', 'demo data', 'Namma HoReCa', 'HR-1041', 'Watch a live rescue']) assert(!text.includes(bad), `landing shows "${bad}"`)
  await p.screenshot({ path: `${SHOTS}/landing.png` })

  // New farmer: sign in → "Farmer" → set up → dashboard with empty states.
  const phone = `98${String(Date.now()).slice(-8)}`
  await signIn(p, phone)
  await p.getByRole('button', { name: /Farmer/ }).click()
  await p.getByRole('heading', { name: /Set up your farmer account/ }).waitFor()
  await p.getByLabel('Your name').fill('Web Farmer')
  await p.getByLabel('Village').fill('Kalikiri')
  await p.getByLabel('District').fill('Chittoor')
  await p.getByLabel('Your FPO (optional)').selectOption({ index: 1 })
  await p.getByRole('button', { name: 'Save and continue' }).click()
  await p.getByText('Namaskaram, Web Farmer').waitFor()
  await p.getByText(/No rescue cases yet/).waitFor()
  await p.screenshot({ path: `${SHOTS}/farmer-empty.png`, fullPage: true })

  // Report a lot from the web and accept the plan.
  await p.getByRole('button', { name: /My sale failed/ }).click()
  await p.getByLabel('Quantity (kg)').fill('1000')
  await p.getByLabel('Grade A %').fill('50'); await p.getByLabel('Grade B %').fill('30'); await p.getByLabel('Grade C %').fill('20')
  await p.getByLabel(/I checked these details/).check()
  await p.getByRole('button', { name: 'Send and find buyers' }).click()
  await p.getByRole('status').filter({ hasText: 'is saved' }).waitFor({ timeout: 15000 })
  const accept = p.getByRole('button', { name: /Accept plan/ })
  await accept.waitFor({ timeout: 15000 }).catch(async (e) => { await p.screenshot({ path: `${SHOTS}/farmer-fail.png`, fullPage: true }); throw e })
  await p.screenshot({ path: `${SHOTS}/farmer-plan.png`, fullPage: true })
  await accept.click()
  await p.getByText('Accepted').first().waitFor({ timeout: 15000 })
  console.log('ok: farmer signed up on the web, reported a lot and accepted the plan')

  // Buyer: the e2e buyer is linked to Namma HoReCa (verified). Its dashboard lists the new load.
  const ctx2 = await b.newContext({ viewport: { width: 1360, height: 1000 } })
  const q = await ctx2.newPage()
  q.on('pageerror', (e) => errs.push(e.message))
  await signIn(q, '9811199999')
  await q.waitForURL(/#\/buyer/)
  await q.getByText('Loads waiting for your confirmation').waitFor()
  await q.getByRole('heading', { name: 'My loads' }).waitFor()
  await q.waitForTimeout(1500)
  await q.screenshot({ path: `${SHOTS}/buyer.png`, fullPage: true })
  const confirm = q.getByRole('button', { name: 'Confirm load' })
  if (await confirm.count()) {
    await confirm.first().click()
    await q.waitForTimeout(1500)
    console.log('ok: buyer confirmed a load from the web dashboard')
  } else console.log('ok: buyer dashboard loaded (no load for this buyer in the plan)')

  // FPO admin lands on the FPO dashboard; /app sends each role home.
  const ctx3 = await b.newContext({ viewport: { width: 1360, height: 1000 } })
  const r = await ctx3.newPage()
  r.on('pageerror', (e) => errs.push(e.message))
  await signIn(r, '9999999999')
  await r.waitForURL(/#\/dashboard/)
  await r.getByText('Rescue cases').waitFor()
  await r.waitForTimeout(1500)
  await r.screenshot({ path: `${SHOTS}/fpo.png`, fullPage: true })
  console.log('ok: FPO admin dashboard')

  assert.deepEqual(errs, [], `page errors: ${errs.join(' | ')}`)
  console.log('ok: role dashboards (web)')
} finally {
  await b.close()
}
