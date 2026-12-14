// All names, prices and numbers here are DEMO DATA for the hackathon.
// Replace with: AGMARKNET / data.gov.in mandi prices, real buyer sign-ups, transporter quotes.

export const PLACES = {
  Madanapalle: { lat: 13.55, lng: 78.50 },
  Tirupati: { lat: 13.63, lng: 79.42 },
  Chittoor: { lat: 13.22, lng: 79.10 },
  Bengaluru: { lat: 12.97, lng: 77.59 },
  Palamaner: { lat: 13.20, lng: 78.75 },
  Kurnool: { lat: 15.83, lng: 78.04 },
  Punganur: { lat: 13.37, lng: 78.58 },
  Kalikiri: { lat: 13.63, lng: 78.78 },
  Gurramkonda: { lat: 13.78, lng: 78.58 },
  Anantapur: { lat: 14.68, lng: 77.60 },
}

export const BUYER_TYPES = {
  retail: { label: 'Retail chain', emoji: '🛒', color: 'bg-sky-100 text-sky-800' },
  processor: { label: 'Processor', emoji: '🏭', color: 'bg-violet-100 text-violet-800' },
  hotel: { label: 'Hotels & caterers', emoji: '🍽️', color: 'bg-amber-100 text-amber-800' },
  storage: { label: 'Cold storage', emoji: '❄️', color: 'bg-cyan-100 text-cyan-800' },
  mandi: { label: 'Local mandi', emoji: '⚖️', color: 'bg-stone-200 text-stone-700' },
}

export const INITIAL_BUYERS = [
  { id: 'b1', name: 'FreshMart Retail', city: 'Tirupati', type: 'retail', location: PLACES.Tirupati, prices: { A: 12 }, capacityKg: 500, receiveHours: 2, status: 'confirmed', rating: 4.6 },
  { id: 'b2', name: 'Sri Balaji Tomato Pulp Unit', city: 'Chittoor', type: 'processor', location: PLACES.Chittoor, prices: { B: 8, C: 6.5 }, capacityKg: 600, receiveHours: 3, status: 'confirmed', rating: 4.4 },
  { id: 'b3', name: 'Namma HoReCa Supply', city: 'Bengaluru', type: 'hotel', location: PLACES.Bengaluru, prices: { A: 13, B: 10 }, capacityKg: 300, receiveHours: 3, status: 'confirmed', rating: 4.8 },
  { id: 'b4', name: 'Palamaner Cold Storage', city: 'Palamaner', type: 'storage', location: PLACES.Palamaner, prices: { A: 8, B: 7 }, capacityKg: 800, receiveHours: 1, status: 'confirmed', rating: 4.2 },
  { id: 'b5', name: 'Rayalaseema Ketchup Works', city: 'Kurnool', type: 'processor', location: PLACES.Kurnool, prices: { C: 7 }, capacityKg: 2000, receiveHours: 30, status: 'confirmed', rating: 3.9 },
  { id: 'b6', name: 'Madanapalle Tomato Market', city: 'Madanapalle', type: 'mandi', location: { lat: 13.56, lng: 78.51 }, prices: { A: 4, B: 4, C: 4 }, capacityKg: 100000, receiveHours: 1, status: 'confirmed', rating: 4.0 },
]

export const BASELINE_PRICE = 3 // ₹/kg net if everything is dumped at the local mandi

export const DEFAULT_LOT = {
  crop: 'Tomato',
  qtyKg: 1000,
  gradeSplit: { A: 50, B: 30, C: 20 },
  location: PLACES.Madanapalle,
  village: 'Madanapalle',
  hoursLeft: 36,
}

export const CROPS = [
  { id: 'Tomato', emoji: '🍅', te: 'టమాటా' },
  { id: 'Onion', emoji: '🧅', te: 'ఉల్లిపాయ' },
  { id: 'Mango', emoji: '🥭', te: 'మామిడి' },
  { id: 'Banana', emoji: '🍌', te: 'అరటి' },
  { id: 'Chilli', emoji: '🌶️', te: 'మిరప' },
]

// 7-day tomato prices (₹/kg, demo). Shape mirrors AGMARKNET daily records.
export const MANDI_PRICES = [
  { market: 'Madanapalle', crop: 'Tomato', today: 4, trend: [11, 10, 8, 7, 6, 5, 4] },
  { market: 'Kolar', crop: 'Tomato', today: 6, trend: [12, 11, 10, 9, 8, 7, 6] },
  { market: 'Chittoor', crop: 'Tomato', today: 7, trend: [10, 10, 9, 9, 8, 7, 7] },
  { market: 'Bengaluru (wholesale)', crop: 'Tomato', today: 11, trend: [16, 15, 14, 13, 12, 12, 11] },
  { market: 'Kurnool', crop: 'Onion', today: 5, trend: [14, 12, 10, 8, 7, 6, 5] },
  { market: 'Chittoor', crop: 'Mango', today: 6, trend: [9, 9, 8, 7, 7, 6, 6] },
]

export const INITIAL_CASES = [
  { id: 'HR-1041', farmer: 'Ramesh Reddy', village: 'Madanapalle', crop: 'Tomato', kg: 1000, status: 'Live', reason: 'Buyer cancelled', baseline: 3000, recovered: 0, hoursLeft: 36, createdMin: 4 },
  { id: 'HR-1040', farmer: 'Lakshmi Devi', village: 'Punganur', crop: 'Tomato', kg: 2400, status: 'Rescued', reason: 'Price crash', baseline: 7200, recovered: 16900, hoursLeft: 0, createdMin: 95 },
  { id: 'HR-1039', farmer: 'Venkatesh Naidu', village: 'Kalikiri', crop: 'Tomato', kg: 800, status: 'Rescued', reason: 'Truck breakdown', baseline: 2400, recovered: 5600, hoursLeft: 0, createdMin: 180 },
  { id: 'HR-1038', farmer: 'Sravani K', village: 'Gurramkonda', crop: 'Tomato', kg: 1500, status: 'In transit', reason: 'Unsold at mandi', baseline: 4500, recovered: 9800, hoursLeft: 14, createdMin: 260 },
  { id: 'HR-1037', farmer: 'Narasimhulu', village: 'Anantapur', crop: 'Tomato', kg: 3200, status: 'Rescued', reason: 'Price crash', baseline: 9600, recovered: 21400, hoursLeft: 0, createdMin: 410 },
  { id: 'HR-1036', farmer: 'Padma S', village: 'Chittoor', crop: 'Mango', kg: 5000, status: 'No feasible plan', reason: 'Processor queue full', baseline: 20000, recovered: 0, hoursLeft: 0, createdMin: 600 },
  { id: 'HR-1035', farmer: 'Siva Prasad', village: 'Kurnool', crop: 'Onion', kg: 4000, status: 'Rescued', reason: 'Export demand drop', baseline: 12000, recovered: 19500, hoursLeft: 0, createdMin: 900 },
]

export const WEEKLY_RECOVERY = [
  { day: 'Mon', baseline: 18, rescued: 41 },
  { day: 'Tue', baseline: 22, rescued: 47 },
  { day: 'Wed', baseline: 15, rescued: 39 },
  { day: 'Thu', baseline: 26, rescued: 62 },
  { day: 'Fri', baseline: 30, rescued: 71 },
  { day: 'Sat', baseline: 24, rescued: 58 },
  { day: 'Sun', baseline: 19, rescued: 44 },
] // ₹ thousand, demo

export const fmt = (n) => '₹' + Math.round(n).toLocaleString('en-IN')
