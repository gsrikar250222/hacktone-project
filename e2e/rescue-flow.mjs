// Two phones: a farmer reports a failed sale, accepts the plan; a buyer cancels; the farmer gets a new
// plan version within 5 seconds. Needs the API (seeded + scripts.e2e_fixture) and the mobile web build.
import assert from 'node:assert/strict'
import { chromium, devices } from 'playwright'

const MOBILE = process.env.MOBILE_URL || 'http://localhost:8081'
const PHOTO = new URL('./fixtures/lot.jpg', import.meta.url).pathname
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined })
const errs = []
try {
  const ctx = await b.newContext({ ...devices['Pixel 7'], geolocation: { latitude: 13.55, longitude: 78.5 }, permissions: ['geolocation'] })
  const p = await ctx.newPage()
  p.on('pageerror', (e) => errs.push('farmer: ' + e.message))
  const tap = async (name) => { await p.getByRole('button', { name }).first().click(); await p.waitForTimeout(600) }

  await p.goto(MOBILE); await tap('English')
  await p.getByLabel('Mobile number').fill('98765' + String(Date.now()).slice(-5))
  const otp = p.waitForResponse((r) => r.url().includes('/otp/request'))
  await tap('Send code')
  await p.getByLabel(/Enter the 6-digit code/).fill((await (await otp).json()).devCode)
  await tap('Verify'); await p.waitForTimeout(1000)
  await p.getByRole('button', { name: /^Farmer/ }).click(); await p.waitForTimeout(800)
  await p.getByLabel('Your name').fill('E2E Farmer')
  await tap(/Use my location/); await p.waitForTimeout(1000)
  await p.getByLabel('Village').fill('Madanapalle')
  await p.getByLabel('District').fill('Annamayya')
  await p.getByRole('radio', { name: /Madanapalle Tomato Growers/ }).click()
  await p.getByRole('button', { name: 'Save' }).last().click(); await p.waitForTimeout(2000)

  await p.getByRole('button', { name: /My sale failed/ }).click(); await p.waitForTimeout(800)
  await p.getByLabel(/What you said/).fill('Buyer cancelled my 1000 kg tomato order')
  // voice → fields: only what was said is filled, marked "from your voice"
  const ext = p.waitForResponse((r) => r.url().includes('/api/v1/extract'))
  await tap(/Fill the form from what I said/)
  const ex = await (await ext).json()
  assert.deepEqual(Object.keys(ex.fields).sort(), ['crop', 'qtyKg', 'reason'])
  await p.getByText(/Filled 3 details/).waitFor()
  await tap('Next')
  await p.getByText(/How much\? \(kg\) · 🎙️ from your voice/).waitFor()
  await tap('Next')
  const chooser = p.waitForEvent('filechooser')
  await p.getByRole('button', { name: 'Choose photo' }).first().click()
  const up = p.waitForResponse((r) => r.url().includes('/uploads/photo'))
  await (await chooser).setFiles(PHOTO)
  assert.equal((await up).status(), 201, 'photo upload')
  await p.waitForTimeout(800)
  await tap('Next')
  await p.getByText('Check and confirm').first().waitFor()
  await p.getByText('1,000 kg').first().waitFor()
  const created = p.waitForResponse((r) => r.url().endsWith('/api/v1/cases') && r.request().method() === 'POST')
  await tap(/Confirm and send/)
  const kase = await (await created).json()
  assert.equal(kase.photos.length, 1, 'photo attached to the case')
  assert.equal(kase.photoMeta[0].kind, 'full_lot')
  assert.ok(kase.confirmedAt && kase.verification.status === 'pending')
  assert.equal(kase.extraction.fields.qtyKg.evidence, '1000 kg')
  await p.getByText('₹7,836').first().waitFor({ timeout: 10000 })
  assert.match(await p.locator('body').innerText(), /₹3,000/, 'mandi baseline shown')
  await tap(/Accept plan/); await p.waitForTimeout(1500)

  const q = await (await b.newContext({ ...devices['Pixel 7'] })).newPage()
  q.on('pageerror', (e) => errs.push('buyer: ' + e.message))
  await q.goto(MOBILE); await q.getByRole('button', { name: 'English' }).click(); await q.waitForTimeout(600)
  await q.getByLabel('Mobile number').fill('9811199999')
  const otp2 = q.waitForResponse((r) => r.url().includes('/otp/request'))
  await q.getByRole('button', { name: 'Send code' }).click()
  await q.getByLabel(/Enter the 6-digit code/).fill((await (await otp2).json()).devCode)
  await q.getByRole('button', { name: 'Verify' }).click(); await q.waitForTimeout(2000)
  await q.getByText(/300 kg/).first().click(); await q.waitForTimeout(1200)
  await q.getByRole('button', { name: 'Cancel load' }).last().click(); await q.waitForTimeout(400)
  await q.getByLabel('Why are you cancelling?').fill('Kitchen closed today')
  const t0 = Date.now()
  await q.getByRole('button', { name: 'Cancel load' }).last().click()
  await p.getByText(/A buyer cancelled/).first().waitFor({ timeout: 5000 })
  const ms = Date.now() - t0
  await p.getByText('₹7,440').first().waitFor({ timeout: 3000 })
  console.log(`ok: re-plan reached the farmer in ${ms} ms, new plan ₹7,440`)
  assert.ok(ms < 5000)
  assert.deepEqual(errs, [])
} finally {
  await b.close()
}
