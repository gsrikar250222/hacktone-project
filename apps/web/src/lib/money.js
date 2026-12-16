// Integer paise → display rupees. Money of record is always integer paise from the API.
export const rupees = (p) => (p == null ? '—' : '₹' + Math.round(p / 100).toLocaleString('en-IN'))
export const perKg = (p) => (p == null ? '—' : `₹${(p / 100).toFixed(2)}/kg`)
