// What the farmer confirmed when listing: details, tagged photos, which values came from their voice.
const KIND = { full_lot: 'Whole lot', close_up: 'Close-up', damage: 'Damage', packaging: 'Packaging', scale: 'Scale', other: 'Other' }

export function ListingFacts({ c }) {
  const facts = [['Variety', c.variety], ['Harvested', c.harvestDate], ['Ready from', c.readyFrom], ['Packed in', c.packaging],
    ['Hopes for', c.expectedPricePerKg != null ? `₹${c.expectedPricePerKg}/kg` : null], ['Minimum (private)', c.minPricePerKg != null ? `₹${c.minPricePerKg}/kg` : null],
    ['Notes', c.notes]].filter(([, v]) => v)
  const voice = Object.keys(c.extraction?.fields || {})
  return (
    <div className="grid gap-2 text-sm">
      {facts.length > 0 && <dl className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">{facts.map(([k, v]) => <div key={k}><dt className="text-xs text-stone-500">{k}</dt><dd>{v}</dd></div>)}</dl>}
      {(c.photoMeta || []).length > 0 && <div className="flex flex-wrap gap-2">{c.photoMeta.map((p, i) => (
        <figure key={i} className="w-20"><img src={p.url} alt={`${KIND[p.kind] || p.kind} photo`} className="h-20 w-20 rounded-lg object-cover" /><figcaption className="text-xs text-stone-500">{KIND[p.kind] || p.kind}</figcaption></figure>))}</div>}
      {voice.length > 0 && <p className="text-xs text-stone-500">From the farmer's voice: {voice.join(', ')}. Confirmed by the farmer {c.confirmedAt ? new Date(c.confirmedAt).toLocaleString('en-IN') : ''}.</p>}
      {c.aiGrade && c.aiGrade.model !== 'fpo_grader' && <p className="text-xs text-stone-500">Grade is {c.aiGrade.model === 'farmer_manual' ? "the farmer's estimate" : 'an AI suggestion'}, not checked yet.</p>}
    </div>
  )
}

const VERIFY = { pending: 'Waiting for FPO check', approved: 'Checked by FPO', correction_requested: 'Sent back to farmer', rejected: 'Rejected by FPO' }

export function VerifyLabel({ v }) {
  return <>{VERIFY[v.status] || v.status}{v.reason ? `: ${v.reason}` : ''}</>
}
