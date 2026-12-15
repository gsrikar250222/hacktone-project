import AsyncStorage from '@react-native-async-storage/async-storage'
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'

// Farmer-facing text in English + Telugu (shared wording with apps/web/src/lib/i18n.js).
// Have a native Telugu speaker proof-read before launch.
const en = {
  appName: 'Harvest Rescue', hello: 'Namaskaram', sos: 'My sale failed', sosSub: 'Tap for help: we find new buyers in minutes',
  todayPrices: "Today's mandi prices", myCases: 'My rescue cases', crop: 'Which crop?', qty: 'How much? (kg)',
  location: 'Where is it?', reason: 'What happened?', speak: 'Speak in Telugu', listening: 'Listening…',
  photo: 'Take a photo of the crop', grading: 'Checking quality…', gradeResult: 'Quality check', hoursLeft: 'hours before spoilage',
  findPlan: 'Find rescue plan', searching: 'Finding the best buyers…', youEarn: 'You earn (after costs)',
  mandiOnly: 'Local mandi only', extra: 'Extra money for you', accept: 'Accept plan', accepted: 'Plan accepted: trucks booked',
  buyerCancelled: 'A buyer cancelled!', replanning: 'Re-planning automatically…', newPlan: 'New plan ready',
  noPlan: 'No feasible recovery plan', noPlanSub: 'No buyer can take this in time. Selling at the local mandi is your best option today.',
  next: 'Next', back: 'Back', home: 'Home', prices: 'Prices', cases: 'Cases', profile: 'Profile', help: 'Help',
  why: 'Why these buyers?', notPicked: 'Not picked', language: 'Choose your language', phone: 'Mobile number',
  sendCode: 'Send code', enterCode: 'Enter the 6-digit code sent to', verify: 'Verify', changeNumber: 'Change number',
  resend: 'Resend code', whoAreYou: 'Who are you?', farmer: 'Farmer', farmerSub: 'My produce sale failed',
  buyer: 'Buyer', buyerSub: 'I buy produce in bulk', yourName: 'Your name', village: 'Village', mandal: 'Mandal',
  district: 'District', useGps: 'Use my location', gpsFound: 'Location saved', crops: 'Crops you grow', fpo: 'Your FPO',
  noFpo: 'Not a member', upi: 'UPI ID (for payments)', save: 'Save', continue: 'Continue', retry: 'Try again',
  offline: "You're offline. We'll send it when you're back online.", offlineShort: 'Offline',
  queued: 'Saved. It will be sent automatically when you are online.', errorTitle: 'Something went wrong',
  empty: 'Nothing here yet', loading: 'Loading…', record: 'Tap to record', stop: 'Tap to stop', transcript: 'What you said (edit if needed)',
  transcriptHint: 'We write down what you said. Check it and fix anything wrong.', transcribing: 'Writing down what you said…', noTranscript: 'Could not write it down. Please type a few words.', aiChecking: 'Checking the photo…', aiSuggested: 'Suggested from the photo by {model}, {pct}% sure. Change it if it is wrong.', aiNone: 'No automatic grade. Set the grade yourself.', uploadFailed: 'Upload failed. You can still send the report.', ripeness: 'How ripe?',
  ripe: { green: 'Green', turning: 'Turning', ripe: 'Ripe', overripe: 'Overripe' }, shade: 'Kept in shade',
  grade: 'Grade split (%)', gradeA: 'A · best', gradeB: 'B · good', gradeC: 'C · for processing', gradeSum: 'Must add up to 100',
  manualGrade: 'Adjust the grade if the check is wrong', takePhoto: 'Take photo', pickPhoto: 'Choose photo',
  reasons: { buyer_cancelled: 'Buyer cancelled', price_crash: 'Price crashed', unsold: 'Unsold at mandi', truck_breakdown: 'Truck broke down', other: 'Other' },
  status: { draft: 'Draft', searching: 'Searching', plan_ready: 'Plan ready', accepted: 'Accepted', in_transit: 'On the way', rescued: 'Rescued', no_feasible_plan: 'No plan', cancelled: 'Cancelled', expired: 'Expired' },
  kg: 'kg', perKg: '/kg', km: 'km', hours: 'h', vsMandi: 'vs mandi', transport: 'Transport', handling: 'Handling', gross: 'Sale value',
  deliveries: 'Deliveries', eta: 'ETA', pickup: 'Pickup', planVersion: 'Plan version', activeCase: 'Active rescue', open: 'Open',
  noCases: 'No rescue cases yet. Tap the red button if a sale fails.', pricesUpdated: 'Last updated', noPrices: 'No prices stored yet',
  logout: 'Sign out', callFpo: 'Call my FPO', faq: 'Common questions', tips: 'Tips', tip1: 'Keep harvested tomatoes in shade: they last up to 30% longer.',
  tip2: 'Sort before loading: Grade A fetches double the price of mixed lots.', whyBody: 'We picked the buyers that leave you the most money after transport and handling, and who can receive the load before it spoils.',
  netPerKg: 'net per kg', baselineFrom: 'Mandi price used', pendingSync: 'Waiting to send', caseNo: 'Case',
  locationDenied: 'Location permission denied. Your village location will be used.', cameraDenied: 'Camera permission denied.',

  // buyer app + notifications
  notifications: 'Notifications', noNotifications: 'No notifications yet', markAllRead: 'Mark all read',
  loads: 'Loads', surplus: 'Surplus', offers: 'My offers', payments: 'Payments', business: 'Business',
  incoming: 'Incoming loads', noLoads: 'No loads yet. Post your daily capacity so farmers can reach you.',
  confirm: 'Confirm load', cancelLoad: 'Cancel load', cancelReason: 'Why are you cancelling?', cancelWarn: 'The farmer gets a new plan automatically.',
  agreeReceipt: "Buyer's kg are right", reportProblem: 'Report a problem', problemNote: 'What is wrong? (e.g. our slip says 500 kg)',
  moneyReceived: 'Money received', moneyNotReceived: 'Not received yet', waitingPickup: 'Waiting for pickup and weighing',
  confirmBy: 'Confirm by',
  receive: 'Receive & check quality', receivedKg: 'Kg accepted', gradeOk: 'Quality as promised', deliveryNote: 'Note (e.g. 20 kg bruised)',
  qualityReport: 'Quality report', surplusNear: 'Surplus near me', noSurplus: 'No stuck lots near you right now.',
  makeOffer: 'Make an offer', pricePerKg: 'Price ₹/kg', capacity: 'Capacity (kg)', validFor: 'Valid for (hours)',
  postCapacity: 'Post daily capacity', pause: 'Pause', resume: 'Resume', close: 'Close', remaining: 'left',
  markPaid: 'Mark paid', reference: 'UPI / bank reference', paid: 'Paid', pending: 'Pending', businessName: 'Business name',
  businessType: 'Business type', city: 'City', gstin: 'GSTIN (optional)', fssai: 'FSSAI licence (optional)', grades: 'Grades you buy',
  types: { retail: 'Retail', hotel: 'Hotel', processor: 'Processor', storage: 'Cold storage', mandi: 'Mandi', exporter: 'Exporter' },
  verified: 'Verified by FPO', notVerified: 'Waiting for FPO verification', offerSent: 'Offer sent. The farmer sees an updated plan if it pays more.',
  planChanged: 'Your plan changed', away: 'away',
  receipt: 'Receipt', lotHistory: 'Lot history', reliability: 'Your reliability score', newBuyer: 'New buyer',
  amountReceived: 'Amount received',
  counterAsk: 'Farmer asks for a better price', acceptCounter: 'Accept price', declineCounter: 'Decline',
  urgentFirst: 'Urgent first', bigLots: '1,000+ kg', gradeAOnly: 'Mostly grade A', allLots: 'All',
  micDenied: 'Microphone permission denied.', notBuyer: 'Buyer app arrives in the next update.', pendingVerification: 'Thanks! Your FPO will verify your business before loads are sent to you.',
}
type Dict = typeof en
const te: Dict = {
  ...en,
  appName: 'హార్వెస్ట్ రెస్క్యూ', hello: 'నమస్కారం', sos: 'నా అమ్మకం విఫలమైంది', sosSub: 'సహాయం కోసం నొక్కండి — నిమిషాల్లో కొత్త కొనుగోలుదారులు',
  todayPrices: 'నేటి మండి ధరలు', myCases: 'నా కేసులు', crop: 'ఏ పంట?', qty: 'ఎంత? (కిలోలు)', location: 'ఎక్కడ ఉంది?',
  reason: 'ఏమి జరిగింది?', speak: 'తెలుగులో మాట్లాడండి', listening: 'వింటున్నాం…', photo: 'పంట ఫోటో తీయండి',
  grading: 'నాణ్యత తనిఖీ చేస్తోంది…', gradeResult: 'నాణ్యత తనిఖీ', hoursLeft: 'గంటల్లో పాడవుతుంది', findPlan: 'రక్షణ ప్రణాళిక కనుగొనండి',
  searching: 'ఉత్తమ కొనుగోలుదారులను వెతుకుతున్నాం…', youEarn: 'మీ ఆదాయం (ఖర్చుల తర్వాత)', mandiOnly: 'స్థానిక మండి మాత్రమే',
  extra: 'మీకు అదనపు డబ్బు', accept: 'ప్రణాళికను అంగీకరించండి', accepted: 'ప్రణాళిక అంగీకరించబడింది — లారీలు బుక్ అయ్యాయి',
  buyerCancelled: 'ఒక కొనుగోలుదారు రద్దు చేశారు!', replanning: 'ఆటోమేటిక్‌గా మళ్లీ ప్లాన్ చేస్తున్నాం…', newPlan: 'కొత్త ప్రణాళిక సిద్ధం',
  noPlan: 'సాధ్యమైన ప్రణాళిక లేదు', noPlanSub: 'సమయానికి ఏ కొనుగోలుదారూ తీసుకోలేరు. ఈరోజు స్థానిక మండిలో అమ్మడమే మంచిది.',
  next: 'తదుపరి', back: 'వెనుకకు', home: 'హోమ్', prices: 'ధరలు', cases: 'కేసులు', profile: 'ప్రొఫైల్', help: 'సహాయం',
  why: 'ఈ కొనుగోలుదారులు ఎందుకు?', notPicked: 'ఎంచుకోలేదు', language: 'మీ భాషను ఎంచుకోండి', phone: 'మొబైల్ నంబర్',
  sendCode: 'కోడ్ పంపండి', enterCode: 'పంపిన 6 అంకెల కోడ్ నమోదు చేయండి', verify: 'ధృవీకరించండి', changeNumber: 'నంబర్ మార్చండి',
  resend: 'కోడ్ మళ్ళీ పంపండి', whoAreYou: 'మీరు ఎవరు?', farmer: 'రైతు', farmerSub: 'నా పంట అమ్మకం విఫలమైంది', buyer: 'కొనుగోలుదారు',
  buyerSub: 'నేను పెద్ద మొత్తంలో కొంటాను', yourName: 'మీ పేరు', village: 'గ్రామం', mandal: 'మండలం', district: 'జిల్లా',
  useGps: 'నా స్థానం ఉపయోగించండి', gpsFound: 'స్థానం సేవ్ అయింది', crops: 'మీరు పండించే పంటలు', fpo: 'మీ FPO', noFpo: 'సభ్యుడు కాదు',
  upi: 'UPI ID (చెల్లింపుల కోసం)', save: 'సేవ్', continue: 'కొనసాగించండి', retry: 'మళ్ళీ ప్రయత్నించండి',
  offline: 'మీరు ఆఫ్‌లైన్‌లో ఉన్నారు. ఆన్‌లైన్‌కి వచ్చాక పంపుతాం.', offlineShort: 'ఆఫ్‌లైన్',
  queued: 'సేవ్ అయింది. ఆన్‌లైన్‌కి వచ్చాక ఆటోమేటిక్‌గా పంపబడుతుంది.', errorTitle: 'ఏదో తప్పు జరిగింది', empty: 'ఇంకా ఏమీ లేదు',
  loading: 'లోడ్ అవుతోంది…', record: 'రికార్డ్ చేయడానికి నొక్కండి', stop: 'ఆపడానికి నొక్కండి', transcript: 'మీరు చెప్పింది (అవసరమైతే మార్చండి)',
  transcriptHint: 'మీరు చెప్పింది రాశాము. సరిచూసి తప్పులు దిద్దండి.', transcribing: 'మీరు చెప్పింది రాస్తున్నాం…', noTranscript: 'రాయలేకపోయాం. కొన్ని పదాలు టైప్ చేయండి.', aiChecking: 'ఫోటో చూస్తున్నాం…', aiSuggested: '{model} ఫోటో నుండి సూచించింది, {pct}% నమ్మకం. తప్పైతే మార్చండి.', aiNone: 'ఆటోమేటిక్ గ్రేడ్ లేదు. మీరే గ్రేడ్ పెట్టండి.', uploadFailed: 'అప్‌లోడ్ కాలేదు. అయినా రిపోర్ట్ పంపవచ్చు.', ripeness: 'ఎంత పండింది?',
  ripe: { green: 'పచ్చి', turning: 'మారుతోంది', ripe: 'పండింది', overripe: 'ఎక్కువ పండింది' }, shade: 'నీడలో ఉంచారు',
  grade: 'గ్రేడ్ విభజన (%)', gradeA: 'A · ఉత్తమం', gradeB: 'B · మంచిది', gradeC: 'C · ప్రాసెసింగ్‌కి', gradeSum: 'మొత్తం 100 కావాలి',
  manualGrade: 'తనిఖీ తప్పైతే గ్రేడ్ మార్చండి', takePhoto: 'ఫోటో తీయండి', pickPhoto: 'ఫోటో ఎంచుకోండి',
  reasons: { buyer_cancelled: 'కొనుగోలుదారు రద్దు చేశారు', price_crash: 'ధర పడిపోయింది', unsold: 'మండిలో అమ్ముడుపోలేదు', truck_breakdown: 'లారీ చెడిపోయింది', other: 'ఇతర' },
  status: { draft: 'డ్రాఫ్ట్', searching: 'వెతుకుతోంది', plan_ready: 'ప్రణాళిక సిద్ధం', accepted: 'అంగీకరించారు', in_transit: 'దారిలో ఉంది', rescued: 'రక్షించబడింది', no_feasible_plan: 'ప్రణాళిక లేదు', cancelled: 'రద్దు', expired: 'గడువు ముగిసింది' },
  kg: 'కిలోలు', vsMandi: 'మండితో పోలిస్తే', transport: 'రవాణా', handling: 'లోడింగ్', gross: 'అమ్మకం విలువ', deliveries: 'డెలివరీలు',
  planVersion: 'ప్రణాళిక వెర్షన్', activeCase: 'ప్రస్తుత కేసు', open: 'తెరవండి', noCases: 'ఇంకా కేసులు లేవు. అమ్మకం విఫలమైతే ఎరుపు బటన్ నొక్కండి.',
  pricesUpdated: 'చివరిగా నవీకరించబడింది', noPrices: 'ఇంకా ధరలు లేవు', logout: 'లాగ్ అవుట్', callFpo: 'నా FPOకి కాల్ చేయండి',
  faq: 'సాధారణ ప్రశ్నలు', tips: 'సూచనలు', tip1: 'కోసిన టమాటాలను నీడలో ఉంచండి: 30% ఎక్కువ కాలం ఉంటాయి.',
  tip2: 'లోడ్ చేసే ముందు వేరు చేయండి: A గ్రేడ్‌కి కలిపిన లాట్ కంటే రెట్టింపు ధర వస్తుంది.',
  whyBody: 'రవాణా, లోడింగ్ ఖర్చుల తర్వాత మీకు ఎక్కువ డబ్బు మిగిల్చే, పాడయ్యే ముందే తీసుకోగల కొనుగోలుదారులను ఎంచుకున్నాం.',
  netPerKg: 'కిలోకు నికరం', baselineFrom: 'ఉపయోగించిన మండి ధర', pendingSync: 'పంపడానికి వేచి ఉంది', caseNo: 'కేసు',

  notifications: 'నోటిఫికేషన్లు', noNotifications: 'ఇంకా నోటిఫికేషన్లు లేవు', markAllRead: 'అన్నీ చదివినట్లు గుర్తించండి',
  loads: 'లోడ్లు', surplus: 'మిగులు', offers: 'నా ఆఫర్లు', payments: 'చెల్లింపులు', business: 'వ్యాపారం',
  incoming: 'వస్తున్న లోడ్లు', confirm: 'లోడ్ నిర్ధారించండి', cancelLoad: 'లోడ్ రద్దు చేయండి', cancelReason: 'ఎందుకు రద్దు చేస్తున్నారు?',
  agreeReceipt: 'కొనుగోలుదారు కిలోలు సరైనవి', reportProblem: 'సమస్య తెలియజేయండి', problemNote: 'ఏమి తప్పు? (ఉదా. మా చీటీలో 500 కిలోలు)',
  moneyReceived: 'డబ్బు అందింది', moneyNotReceived: 'ఇంకా అందలేదు', waitingPickup: 'పికప్ మరియు తూకం కోసం వేచి ఉంది',
  confirmBy: 'నిర్ధారించాల్సిన సమయం',
  cancelWarn: 'రైతుకు ఆటోమేటిక్‌గా కొత్త ప్రణాళిక వస్తుంది.', receive: 'తీసుకుని నాణ్యత చూడండి', receivedKg: 'అంగీకరించిన కిలోలు',
  gradeOk: 'చెప్పిన నాణ్యత ఉంది', qualityReport: 'నాణ్యత నివేదిక', surplusNear: 'దగ్గరలో మిగులు', makeOffer: 'ఆఫర్ ఇవ్వండి',
  pricePerKg: 'ధర ₹/కిలో', capacity: 'సామర్థ్యం (కిలోలు)', postCapacity: 'రోజువారీ సామర్థ్యం పోస్ట్ చేయండి', markPaid: 'చెల్లించినట్లు గుర్తించండి',
  receipt: 'రసీదు', lotHistory: 'లాట్ చరిత్ర', reliability: 'మీ నమ్మకత్వ స్కోరు', newBuyer: 'కొత్త కొనుగోలుదారు',
  amountReceived: 'అందిన మొత్తం',
  counterAsk: 'రైతు మంచి ధర అడుగుతున్నారు', acceptCounter: 'ధర అంగీకరించండి', declineCounter: 'తిరస్కరించండి',
  urgentFirst: 'అత్యవసరం ముందు', bigLots: '1,000+ కిలోలు', gradeAOnly: 'ఎక్కువగా గ్రేడ్ A', allLots: 'అన్నీ',
  paid: 'చెల్లించారు', pending: 'పెండింగ్', planChanged: 'మీ ప్రణాళిక మారింది', verified: 'FPO ధృవీకరించింది', notVerified: 'FPO ధృవీకరణ కోసం వేచి ఉంది',
  locationDenied: 'స్థానం అనుమతి లేదు. మీ గ్రామ స్థానం ఉపయోగించబడుతుంది.', cameraDenied: 'కెమెరా అనుమతి లేదు.', micDenied: 'మైక్ అనుమతి లేదు.',
  notBuyer: 'కొనుగోలుదారు యాప్ తదుపరి అప్‌డేట్‌లో వస్తుంది.', pendingVerification: 'ధన్యవాదాలు! మీ వ్యాపారాన్ని FPO ధృవీకరించిన తర్వాత లోడ్లు పంపబడతాయి.',
}
export const STRINGS = { en, te }
export type Lang = keyof typeof STRINGS

const Ctx = createContext<{ lang: Lang | null; t: Dict; setLang: (l: Lang) => void; ready: boolean }>({
  lang: 'en', t: en, setLang: () => {}, ready: false,
})

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang | null>(null)
  const [ready, setReady] = useState(false)
  useEffect(() => {
    AsyncStorage.getItem('hr_lang').then((l) => { if (l === 'en' || l === 'te') setLangState(l) }).finally(() => setReady(true))
  }, [])
  const setLang = (l: Lang) => { setLangState(l); AsyncStorage.setItem('hr_lang', l) }
  return <Ctx.Provider value={{ lang, t: STRINGS[lang ?? 'en'], setLang, ready }}>{children}</Ctx.Provider>
}
export const useI18n = () => useContext(Ctx)
