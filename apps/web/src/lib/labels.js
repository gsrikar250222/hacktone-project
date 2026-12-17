// Display labels shared by the dashboards. No sample data lives in the web app: every number comes from the API.

export const BUYER_TYPES = {
  retail: { label: 'Retail chain', emoji: '🛒' },
  processor: { label: 'Processor', emoji: '🏭' },
  hotel: { label: 'Hotels & caterers', emoji: '🍽️' },
  storage: { label: 'Cold storage', emoji: '❄️' },
  mandi: { label: 'Local mandi', emoji: '⚖️' },
  exporter: { label: 'Exporter', emoji: '🚢' },
}

export const CASE_STATUS = {
  draft: 'Draft', searching: 'Waiting for buyers', plan_ready: 'Plan ready', accepted: 'Accepted', in_transit: 'In transit',
  rescued: 'Rescued', no_feasible_plan: 'No buyer found', cancelled: 'Cancelled', expired: 'Expired',
}

export const CASE_REASON = {
  buyer_cancelled: 'Buyer cancelled', price_crash: 'Price crash', unsold: 'Unsold at mandi',
  truck_breakdown: 'Truck breakdown', other: 'Other',
}

export const SHIPMENT_STATUS = {
  proposed: 'Waiting for you', pending: 'Waiting for you', confirmed: 'Confirmed', booked: 'Truck booked',
  picked_up: 'Picked up', in_transit: 'In transit', delivered: 'Delivered', acknowledged: 'Received',
  cancelled: 'Cancelled', rejected: 'Rejected', disputed: 'Disputed',
}

export const fmt = (n) => '₹' + Math.round(n ?? 0).toLocaleString('en-IN')
export const fromPaise = (p) => (p ?? 0) / 100
export const when = (d) => (d ? new Date(d).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—')
export const day = (d) => (d ? new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : '—')
