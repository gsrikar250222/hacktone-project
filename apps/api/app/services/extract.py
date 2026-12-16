"""Turn what a farmer said into form fields, without ever inventing a value.

Rule-based (free, offline, deterministic) for English and Telugu, in Telugu script or romanised. Every value it
returns carries `evidence`: the exact words in the transcript it came from. If the words aren't there, the field
stays empty and the app asks for it. It never sets a phone number, a grade or a GPS location.

Limits, stated plainly: it understands digits ("1000 kg", "₹12") and a few number words (veyyi/వెయ్యి = 1000,
"2 tonnes", "5 quintals"), common crop names, relative dates (today / tomorrow / yesterday) and a fixed set of
phrases. Anything else stays empty for the farmer to fill. An LLM provider can be added behind the same contract.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

CROPS = {
    "Tomato": ["tomato", "tomatoes", "tamata", "tamatalu", "tomatolu", "టమాటా", "టమాట", "టొమాటో", "టమోటా", "టమోటాలు", "టమాటాలు", "టమాటోలు"],
    "Onion": ["onion", "onions", "ullipaya", "ullipayalu", "ulli", "ఉల్లిపాయ", "ఉల్లిపాయలు", "ఉల్లి"],
    "Mango": ["mango", "mangoes", "mamidi", "mamidi pandlu", "మామిడి"],
    "Banana": ["banana", "bananas", "arati", "arati pandlu", "అరటి"],
    "Chilli": ["chilli", "chillies", "chili", "mirapa", "mirchi", "మిరప", "మిరపకాయలు"],
    "Brinjal": ["brinjal", "brinjals", "eggplant", "vankaya", "vankayalu", "వంకాయ", "వంకాయలు"],
}

REQUIRED = {"registration": ["name", "village", "district"], "listing": ["crop", "qtyKg", "reason"]}

PROMPTS = {
    "name": {"en": "What is your name?", "te": "మీ పేరు ఏమిటి?"},
    "village": {"en": "Which village are you from?", "te": "మీది ఏ ఊరు?"},
    "mandal": {"en": "Which mandal?", "te": "ఏ మండలం?"},
    "district": {"en": "Which district?", "te": "ఏ జిల్లా?"},
    "crop": {"en": "Which crop is it?", "te": "ఏ పంట?"},
    "qtyKg": {"en": "How many kilos do you have?", "te": "ఎన్ని కిలోలు ఉన్నాయి?"},
    "reason": {"en": "What went wrong with the sale?", "te": "అమ్మకంలో ఏమైంది?"},
}

UNIT_KG = [
    (r"(?:tonnes?|tons?|tannulu|tonnulu|tannu|టన్నులు|టన్నుల|టన్ను)", 1000.0),
    (r"(?:quintals?|quintallu|క్వింటాళ్లు|క్వింటాలు|క్వింటాల్)", 100.0),
    (r"(?:kilograms?|kilolu|kilos?|kgs?|కిలోలు|కిలో|కేజీలు|కేజీ)", 1.0),
]
THOUSAND = r"(?:veyyi|vela|velu|వెయ్యి|వేల|వేలు|thousand)"
RUPEE = r"(?:₹|rs\.?|rupees?|rupayalu|rupayi|రూపాయలు|రూపాయి|రూపాయల)"
PER_KG = r"(?:per\s*kg|per\s*kilo|a\s*kilo|/\s*kg|kilo\s*ki|కిలోకు|కిలోకి|కేజీకి)"

REASONS = [
    ("buyer_cancelled", r"(cancel\w*|backed out|did ?n[o']t come|rattu|రద్దు|రాలేదు|వెనక్కి)"),
    ("price_crash", r"(price (?:fell|crash\w*|dropped|is low)|rate (?:fell|dropped|is low)|dhara padipo\w*|ధర పడిపో\w*|ధర తగ్గి\w*|రేటు లేదు)"),
    ("truck_breakdown", r"(truck (?:broke|break\w*|failed)|lorry (?:broke|break\w*)|bandi chedipo\w*|లారీ చెడిపో\w*|బండి చెడిపో\w*)"),
    ("unsold", r"(unsold|nobody (?:bought|buys)|not sold|ammudu? ?kaledu|ammaledu|అమ్ముడు ?కాలేదు|అమ్మలేదు)"),
]

PACKAGING = [
    ("crates", r"(crates?|trays?|boxes|box|క్రేట్లు|క్రేట్|ట్రేలు|బాక్సులు|పెట్టెలు)"),
    ("bags", r"(bags?|sacks?|sanchulu|సంచులు|సంచి|బస్తాలు)"),
    ("loose", r"(loose|vidiga|విడిగా)"),
]


@dataclass
class Extracted:
    fields: dict[str, dict] = field(default_factory=dict)  # name -> {"value": ..., "evidence": "..."}

    def put(self, name: str, value, evidence: str) -> None:
        if value is not None and name not in self.fields:
            self.fields[name] = {"value": value, "evidence": evidence.strip()}


def _today() -> date:
    return datetime.now(IST).date()


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _title(s: str) -> str:
    s = s.strip(" .,!?")
    return " ".join(w[:1].upper() + w[1:] for w in s.split()) if re.match(r"[A-Za-z]", s) else s


WORD = r"[A-Za-z\u0C00-\u0C7F][A-Za-z\u0C00-\u0C7F'-]*"


def extract_registration(text: str, fpos: list[tuple[str, str]] | None = None) -> Extracted:
    out = Extracted()
    t = text.strip()
    for pat in (rf"(?:naa peru|na peru|నా పేరు)\s+({WORD}(?:\s+{WORD})?)",
                rf"(?:my name is|this is|i am|i'm)\s+({WORD}(?:\s+{WORD})?)",
                rf"(?:nenu|నేను)\s+({WORD})\b"):
        m = re.search(pat, t, re.I)
        if m:
            name = re.split(r"\s+(?:from|ma|maa|మా|lo|nundi|garu|గారు|and|,)\b", m.group(1), flags=re.I)[0]
            if name.lower() not in ("farmer", "a", "the", "rythu", "రైతు"):
                out.put("name", _title(name), m.group(0))
            break
    m = re.search(rf"({WORD})\s+(?:mandal|mandalam|మండలం|మండల్)", t, re.I)
    if m:
        out.put("mandal", _title(m.group(1)), m.group(0))
    m = re.search(rf"({WORD})\s+(?:district|jilla|జిల్లా)", t, re.I)
    if m:
        out.put("district", _title(m.group(1)), m.group(0))
    for pat in (rf"(?:maa ooru|ma ooru|maa uru|మా ఊరు|మాది)\s+({WORD})",
                rf"(?:from|village is|village)\s+({WORD})",
                rf"({WORD})\s+(?:village|gramam|గ్రామం|ఊరు)"):
        m = re.search(pat, t, re.I)
        if m and m.group(1).lower() not in ("the", "my", "a", "our"):
            v = _title(m.group(1))
            if v != out.fields.get("district", {}).get("value"):
                out.put("village", v, m.group(0))
                break
    for fid, fname in fpos or []:
        core = re.sub(r"\b(fpo|farmer producer organi[sz]ation|ltd|limited|company|pvt)\b", "", fname, flags=re.I).strip()
        if core and re.search(re.escape(core.split()[0]), t, re.I) and re.search(r"\b(fpo|sangham|సంఘం)\b", t, re.I):
            m = re.search(rf"{re.escape(core.split()[0])}[^.,]*?(?:fpo|sangham|సంఘం)", t, re.I)
            out.put("fpoId", fid, m.group(0) if m else core.split()[0])
            break
    return out


SMALL = {"okati": 1, "oka": 1, "ఒకటి": 1, "ఒక": 1, "one": 1, "rendu": 2, "రెండు": 2, "two": 2, "moodu": 3, "mudu": 3,
         "మూడు": 3, "three": 3, "nalugu": 4, "నాలుగు": 4, "four": 4, "aidu": 5, "ఐదు": 5, "five": 5, "aaru": 6,
         "ఆరు": 6, "six": 6, "edu": 7, "ఏడు": 7, "seven": 7, "enimidi": 8, "ఎనిమిది": 8, "eight": 8,
         "tommidi": 9, "తొమ్మిది": 9, "nine": 9, "padi": 10, "పది": 10, "ten": 10}
SMALL_RE = "|".join(sorted((re.escape(k) for k in SMALL), key=len, reverse=True))


def _qty(t: str) -> tuple[float, str] | None:
    for unit, mult in UNIT_KG:
        m = re.search(rf"(?<!\w)({SMALL_RE})\s*{unit}", t, re.I)
        if m and mult >= 100:  # "rendu tannulu" = 2 tonnes; small words before "kilos" are too ambiguous
            return SMALL[m.group(1).lower()] * mult, m.group(0)
        m = re.search(rf"(\d[\d,]*(?:\.\d+)?)\s*{unit}", t, re.I)
        if m:
            return _num(m.group(1)) * mult, m.group(0)
        m = re.search(rf"(\d+(?:\.\d+)?)?\s*{THOUSAND}\s*{unit}", t, re.I)
        if m:
            return (float(m.group(1)) if m.group(1) else 1.0) * 1000 * mult, m.group(0)
    return None


def _prices(t: str) -> list[tuple[float, str, int]]:
    found = []
    for m in re.finditer(rf"{RUPEE}\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*{RUPEE}", t, re.I):
        v = m.group(1) or m.group(2)
        found.append((float(v), m.group(0), m.start()))
    for m in re.finditer(rf"(\d+(?:\.\d+)?)\s*{PER_KG}", t, re.I):
        if not any(abs(m.start() - p[2]) < 15 for p in found):
            found.append((float(m.group(1)), m.group(0), m.start()))
    return sorted(found, key=lambda x: x[2])


def _date_near(t: str, cue: str) -> tuple[str, str] | None:
    words = {"today": 0, "ivala": 0, "ivvala": 0, "ఈరోజు": 0, "ఈ రోజు": 0, "నేడు": 0,
             "tomorrow": 1, "repu": 1, "రేపు": 1, "yesterday": -1, "ninna": -1, "నిన్న": -1,
             "day after tomorrow": 2, "ellundi": 2, "ఎల్లుండి": 2}
    for m in re.finditer(cue, t, re.I):
        # Look only inside the clause that holds the cue ("harvested yesterday, ready today").
        lo = max([0] + [i + 1 for i in (t.rfind(c, 0, m.start()) for c in ".,;!?\n") if i >= 0])
        nxt = [i for i in (t.find(c, m.end()) for c in ".,;!?\n") if i >= 0]
        hi = min(nxt) if nxt else len(t)
        window = t[lo:hi]
        hits = []  # the date word closest to the cue wins ("harvested yesterday, ready today")
        for w in sorted(words, key=len, reverse=True):
            for h in re.finditer(rf"(?<!\w){re.escape(w)}(?!\w)", window, re.I):
                if not any(h.start() < e and s < h.end() for s, e, _ in hits):
                    hits.append((h.start(), h.end(), w))
        if hits:
            cue_mid = (m.start() + m.end()) / 2 - lo
            s0, e0, w = min(hits, key=lambda x: abs((x[0] + x[1]) / 2 - cue_mid))
            a, b = min(s0, m.start() - lo), max(e0, m.end() - lo)
            return (_today() + timedelta(days=words[w])).isoformat(), window[a:b].strip()
        d = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", window)
        if d:
            day, mon = int(d.group(1)), int(d.group(2))
            yr = int(d.group(3)) if d.group(3) else _today().year
            yr = yr + 2000 if yr < 100 else yr
            try:
                return date(yr, mon, day).isoformat(), d.group(0)
            except ValueError:
                return None
    return None


def extract_listing(text: str) -> Extracted:
    out = Extracted()
    t = text.strip()
    for crop, names in CROPS.items():
        for n in sorted(names, key=len, reverse=True):
            m = re.search(rf"(?<!\w){re.escape(n)}(?!\w)", t, re.I)
            if m:
                out.put("crop", crop, m.group(0))
                break
        if "crop" in out.fields:
            break
    q = _qty(t)
    if q:
        out.put("qtyKg", round(q[0]), q[1])
    prices = _prices(t)
    for v, ev, pos in prices:
        before = t[max(0, pos - 30): pos].lower()
        if re.search(r"(minimum|at least|atleast|not less|kanisam|kaneesam|కనీసం|తక్కువ కాకుండా)", before):
            out.put("minPricePerKg", v, t[max(0, pos - 30): pos + len(ev)].strip())
        else:
            out.put("expectedPricePerKg", v, ev)
    for code, pat in REASONS:
        m = re.search(pat, t, re.I)
        if m:
            out.put("reason", code, m.group(0))
            break
    for code, pat in PACKAGING:
        m = re.search(rf"(?<!\w){pat}(?!\w)", t, re.I)
        if m:
            out.put("packaging", code, m.group(0))
            break
    m = re.search(rf"({WORD}(?:\s+{WORD})?)\s+(?:variety|rakam|రకం)", t, re.I) or \
        re.search(rf"(?:variety|rakam|రకం)\s+(?:is\s+)?({WORD})", t, re.I)
    if m:
        out.put("variety", _title(m.group(1)), m.group(0))
    h = _date_near(t, r"(harvest\w*|picked|plucked|kosam\w*|kosa\w*|కోశా\w*|కోసి\w*|కోత)")
    if h:
        out.put("harvestDate", h[0], h[1])
    r = _date_near(t, r"(pick ?up|ready|collect|teesuk\w*|తీసుకెళ్ల\w*|సిద్ధం|రెడీ)")
    if r:
        out.put("readyFrom", r[0], r[1])
    return out


def extract(form: str, text: str, fpos: list[tuple[str, str]] | None = None) -> dict:
    ex = extract_registration(text, fpos) if form == "registration" else extract_listing(text)
    # Belt and braces: a value whose evidence isn't literally in the transcript is dropped.
    low = text.lower()
    fields = {k: v for k, v in ex.fields.items() if v["evidence"] and v["evidence"].lower() in low}
    missing = [f for f in REQUIRED[form] if f not in fields]
    return {"provider": "rules-v1", "fields": fields, "missing": missing,
            "prompts": [{"field": f, **PROMPTS[f]} for f in missing]}
