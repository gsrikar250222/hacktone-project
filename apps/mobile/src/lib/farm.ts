// Farmer's own records (expenses, harvest plans, profit, performance) with offline support:
// writes go through the sync queue; reads come from one ETag-cached bundle so a 2G refresh is cheap.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useCallback, useEffect, useState } from 'react'
import { ApiError, api } from './api'
import { createQueue, type QueueItem, type QueueKind } from './syncQueue'

export const farmQueue = createQueue(AsyncStorage)
const BUNDLE = 'pm_farm_bundle_v1'

export type Profit = {
  actual: { label: string; salesGrossPaise: number; transportPaise: number; settledNetPaise: number; receivedPaise: number; stillOwedPaise: number
    soldKg: number; expensesPaise: number; profitPaise: number; netPerKgPaise: number | null; breakEvenPerKgPaise: number | null; marginPct: number | null }
  estimate: { label: string; netPaise: number; kg: number; loads: number; profitIfSettledPaise: number }
  expensesByCategory: { category: string; amountPaise: number }[]
  cases: { caseId: string; caseNo: string; crop: string; status: string; settledNetPaise: number; expensesPaise: number; profitPaise: number; soldKg: number }[]
}
export type Expense = { id: string; crop: string; category: string; amountPaise: number; spentOn: string; caseId: string | null; caseNo?: string | null; note: string | null }
export type Advice = {
  days: { date: string; othersPlannedKg: number; stuckLotsKg: number; knownDemandKg: number; pressureKg: number; demandKnown: boolean }[]
  recommended: { date: string; pressureKg: number; why: string[] } | null
  sellBy: { inShade: string; inSun: string; shadeHours: number; sunHours: number } | null
  mandiTrend: { market: string | null; direction: string; pctPerWeek?: number; points: number }
  otherPlans: number; basis: string
}
export type Harvest = { id: string; crop: string; expectedQtyKg: number; windowStart: string; windowEnd: string; status: string; advice: Advice | null; note: string | null }
export type Performance = {
  lots: { reported: number; rescued: number; decided: number; open: number; noPlan: number }
  earnings: { settledNetPaise: number; receivedPaise: number; kgSold: number; extraVsMandiPaise: number }
  listing: { weighedLots: number; avgGapPct: number | null; correctionsRequested: number }
  responsiveness: { avgHoursToAccept: number | null }
  participation: { activeMonthsLast6: number }
  score: { score: number | null; parts: { component: string; points: number; weight: number; contribution: number }[]; missing?: string[] }
  disclaimer: string
}
export type Bundle = { cases: unknown[]; expenses: Expense[]; harvests: Harvest[]; profit: Profit; performance: Performance
  prices: Record<string, { date: string; market: string; modalPrice: number }[]>; generatedAt: string; etag: string }

type Cached = { data: Bundle; savedAt: number }

export const rupees = (p: number | null | undefined) => (p == null ? '—' : '₹' + Math.round(p / 100).toLocaleString('en-IN'))

async function readBundle(): Promise<Cached | null> {
  const v = await AsyncStorage.getItem(BUNDLE)
  return v ? JSON.parse(v) : null
}

/** Refresh the bundle (304 keeps the cached copy). Offline returns the cached copy and says so. */
export async function syncBundle(): Promise<{ data: Bundle | null; savedAt: number | null; fromCache: boolean; error?: string }> {
  const cached = await readBundle()
  try {
    const data = await api<Bundle>('/api/v1/farm/offline-bundle', { headers: cached ? { 'If-None-Match': cached.data.etag } : undefined })
    const fresh = { data, savedAt: Date.now() }
    await AsyncStorage.setItem(BUNDLE, JSON.stringify(fresh))
    return { ...fresh, fromCache: false }
  } catch (e) {
    if (e instanceof ApiError && e.status === 304 && cached) {
      const kept = { ...cached, savedAt: Date.now() }
      await AsyncStorage.setItem(BUNDLE, JSON.stringify(kept))
      return { ...kept, fromCache: false }
    }
    return { data: cached?.data ?? null, savedAt: cached?.savedAt ?? null, fromCache: true,
      error: e instanceof ApiError && e.status === 0 ? 'offline' : e instanceof Error ? e.message : String(e) }
  }
}

/** Send queued farm records (idempotent: each carries a clientId and an Idempotency-Key). */
export function flushFarmQueue() {
  return farmQueue.flush((path, body, key) =>
    api(path, { method: 'POST', body, idempotencyKey: key }).catch((e) => {
      throw { status: e instanceof ApiError ? e.status : 0, message: e instanceof Error ? e.message : String(e) }
    }))
}

/** Queue a record, then try to send it at once. Returns true when it reached the server now. */
export async function saveFarmRecord(kind: QueueKind, path: string, body: Record<string, unknown>, label: string): Promise<boolean> {
  const item = await farmQueue.add(kind, path, body, label)
  const r = await flushFarmQueue()
  return r.sent.includes(item.clientId)
}

export function useFarm() {
  const [state, setState] = useState<{ data: Bundle | null; savedAt: number | null; fromCache: boolean; error?: string; loading: boolean }>(
    { data: null, savedAt: null, fromCache: false, loading: true })
  const [queue, setQueue] = useState<QueueItem[]>([])
  const reload = useCallback(async () => {
    setState((s) => ({ ...s, loading: true }))
    await flushFarmQueue().catch(() => {})
    const r = await syncBundle()
    setQueue(await farmQueue.all())
    setState({ ...r, loading: false })
  }, [])
  useEffect(() => { reload() }, [reload])
  return { ...state, queue, reload }
}
