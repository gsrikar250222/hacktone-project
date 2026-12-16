// Run: node --experimental-strip-types --test src/lib/syncQueue.test.ts   (npm test)
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { BASE_DELAY_MS, MAX_DELAY_MS, backoff, createQueue, newClientId, type KV, type Sender } from './syncQueue.ts'

const memory = (): KV => { const m = new Map<string, string>(); return { getItem: async (k) => m.get(k) ?? null, setItem: async (k, v) => { m.set(k, v) } } }
const clock = () => { let t = 1_000_000; return { now: () => t, tick: (ms: number) => { t += ms } } }

test('backoff doubles from 5 s and caps at 30 min', () => {
  assert.equal(backoff(1), BASE_DELAY_MS)
  assert.equal(backoff(2), 2 * BASE_DELAY_MS)
  assert.equal(backoff(30), MAX_DELAY_MS)
})

test('client ids are valid for the API pattern', () => {
  for (let i = 0; i < 50; i++) assert.match(newClientId(), /^[A-Za-z0-9_-]{8,64}$/)
})

test('add is idempotent on clientId and flush sends oldest first with an idempotency key', async () => {
  const c = clock()
  const q = createQueue(memory(), c.now)
  await q.add('expense', '/api/v1/farm/expenses', { amountPaise: 100, clientId: 'aaaaaaaa1' }, 'Seed')
  c.tick(1)
  await q.add('harvest', '/api/v1/farm/harvests', { expectedQtyKg: 5, clientId: 'bbbbbbbb2' }, 'Tomato')
  await q.add('expense', '/api/v1/farm/expenses', { amountPaise: 100, clientId: 'aaaaaaaa1' }, 'Seed again')
  assert.equal((await q.all()).length, 2)
  const calls: string[] = []
  const send: Sender = async (_p, body, key) => { calls.push(`${key}:${body.clientId}`) }
  const r = await q.flush(send)
  assert.deepEqual(calls, ['expense-aaaaaaaa1:aaaaaaaa1', 'harvest-bbbbbbbb2:bbbbbbbb2'])
  assert.deepEqual(r, { sent: ['aaaaaaaa1', 'bbbbbbbb2'], failed: [], offline: false, waiting: 0 })
})

test('offline stops the flush and keeps everything', async () => {
  const q = createQueue(memory())
  await q.add('expense', '/x', { clientId: 'cccccccc1' }, 'a')
  await q.add('expense', '/x', { clientId: 'cccccccc2' }, 'b')
  const r = await q.flush(async () => { throw { status: 0, message: 'offline' } })
  assert.equal(r.offline, true)
  assert.equal((await q.all()).length, 2)
  assert.equal((await q.all())[0].attempts, 0)
})

test('server errors back off; rejected items stay visible as failed until discarded', async () => {
  const c = clock()
  const q = createQueue(memory(), c.now)
  await q.add('expense', '/x', { clientId: 'dddddddd1' }, 'server error')
  await q.add('expense', '/x', { clientId: 'dddddddd2' }, 'bad date')
  const send: Sender = async (_p, body) => {
    if (body.clientId === 'dddddddd1') throw { status: 503, message: 'busy' }
    throw { status: 422, message: 'An expense cannot be in the future' }
  }
  const r = await q.flush(send)
  assert.deepEqual(r.failed, ['dddddddd2'])
  let items = await q.all()
  assert.equal(items.find((i) => i.clientId === 'dddddddd1')!.nextAt, c.now() + BASE_DELAY_MS)
  assert.equal(items.find((i) => i.clientId === 'dddddddd2')!.state, 'failed')
  assert.equal(items.find((i) => i.clientId === 'dddddddd2')!.lastError, 'An expense cannot be in the future')
  // not due yet → not sent again
  let n = 0
  await q.flush(async () => { n++ })
  assert.equal(n, 0)
  c.tick(BASE_DELAY_MS)
  await q.flush(async () => { n++ })
  assert.equal(n, 1) // only the transient one; the failed one waits for the farmer
  items = await q.all()
  assert.deepEqual(items.map((i) => i.clientId), ['dddddddd2'])
  await q.retryNow('dddddddd2')
  assert.equal((await q.all())[0].state, 'pending')
  await q.discard('dddddddd2')
  assert.deepEqual(await q.all(), [])
})
