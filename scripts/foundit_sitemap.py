#!/usr/bin/env python3
"""Foundit (Monster India) job sitemaps -> data/foundit.json (aggregates + latest listings). Sitemap only, no page fetches."""
import gzip, json, re, sys, time, datetime, collections, os, csv
import xml.etree.ElementTree as ET
import requests

BASE = "https://www.foundit.in"
INDEX = BASE + "/xmlsitemap/sitemap-index.xml"
TODAY = BASE + "/xmlsitemap/todays-jobs-sitemap.xml"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept": "application/xml,text/xml,*/*"}
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
WINDOW_DAYS = 30
CITIES = set("""navi-mumbai greater-noida new-delhi gurgaon gurugram noida delhi mumbai pune bangalore bengaluru hyderabad chennai kolkata ahmedabad
jaipur lucknow chandigarh indore bhopal nagpur coimbatore kochi surat vadodara faridabad ghaziabad thane visakhapatnam patna ludhiana kanpur nashik
mysore mangalore thiruvananthapuram bhubaneswar ranchi dehradun raipur guwahati vijayawada madurai jodhpur udaipur agra amritsar vapi rajkot
pimpri-chinchwad kolhapur aurangabad jamshedpur goa panaji chhatrapati-sambhajinagar nanded ahmednagar durgapur howrah haldia alibag dombivli vasai virar kalyan hosur salem trichy tiruchirappalli secunderabad remote hybrid work-from-home
ernakulam varanasi erode jalandhar panipat gandhinagar gwalior calicut cuttack mohali thrissur siliguri karnal mundra trivandrum tuni jamnagar kota jabalpur meerut itanagar jammu hubli shirpur sriperumbudur bhavnagar patiala kakinada kottayam ajmer baddi srinagar guntur sanand dahej rajahmundry
australia canada singapore dubai uae uk germany""".split())
ENDONLY = {"remote", "hybrid", "work-from-home"}
ALIAS = {"bangalore": "bengaluru", "gurgaon": "gurugram", "new-delhi": "delhi", "secunderabad": "hyderabad", "navi-mumbai": "mumbai", "calicut": "kozhikode", "trivandrum": "thiruvananthapuram", "ernakulam": "kochi", "pimpri-chinchwad": "pune"}
STOP = set("in for the and of with to at hiring urgent opening openings required vacancy upto k hand lpa mnc top a an or on by from job jobs pvt ltd private limited llp inc corp co india".split())
IDRE = re.compile(r"^(?P<body>.+)-(?P<id>\d{6,})$")
TAILW = ("all", "areas", "area", "telangana", "karnataka", "maharashtra", "haryana", "tamil", "nadu", "gujarat", "uttar", "pradesh", "west", "bengal", "kerala", "rajasthan", "delhi-ncr", "ncr")

def parse(loc, lastmod, fallback):
    if "/job/" not in loc: return None
    slug = loc.split("/job/", 1)[1].strip("/")
    m = IDRE.match(slug)
    if not m: return None
    try:
        d = datetime.datetime.fromisoformat(lastmod.replace("Z", "+00:00")).astimezone(IST).date() if lastmod else fallback
    except ValueError:
        d = fallback
    toks = m["body"].split("-"); city = None; j = len(toks)
    if toks[-1] == "india" and len(toks) > 2: city = "all-india"; toks.pop(); j -= 1
    while j > 1 and toks[j - 1] in TAILW: j -= 1
    while j > 1:
        for k in (2, 1):
            w = "-".join(toks[j - k:j]) if j - k >= 0 else ""
            if w in CITIES:
                city = city or w; j -= k; break
        else: break
    if city: toks = toks[:j]
    if city: city = ALIAS.get(city, city)
    return {"slug": slug, "words": toks, "co": "", "city": (city or "other").replace("-", " ").title(), "lo": None, "hi": None, "date": d.isoformat()}

GENERIC = set("""solutions solution technologies technology consultancy consultants consultant consulting services service systems system group india indian private limited pvt ltd
enterprises enterprise industries industry infotech software global international placement placements recruitment recruiters hr human resources manpower staffing agency associates
and the co corp corporation company inc llp lab labs digital tech info infosystems network networks education institute school college hospital bank finance financial foundation trust
solutions services pvt ltd opc""".split())

FRESH = {"intern", "interns", "internship", "trainee", "trainees", "fresher", "freshers", "graduate", "graduates", "apprentice", "apprenticeship", "entry", "junior", "jr"}
LEGAL = {"india", "limited", "ltd", "pvt", "private", "llp", "inc", "opc"}

def infer_companies(rows):
    """Foundit slugs are title-company-city with no separator. A company repeats across many listings
    while titles vary, so the trailing word-sequence that repeats is the company. Rows whose company
    does not repeat (fewer than 3 listings) are left blank rather than guessed."""
    def core_split(w):
        t = 0
        while t < len(w) - 1 and w[-1 - t] in GENERIC: t += 1
        return (w[:len(w) - t], w[len(w) - t:]) if t else (w, [])
    cnt = collections.Counter()
    parts = []
    for r in rows:
        head, tail = core_split(r["words"]); parts.append((head, tail))
        for k in range(1, min(6, len(head)) + 1): cnt[tuple(head[-k:])] += 1
    for r, (head, tail) in zip(rows, parts):
        if not head or cnt[tuple(head[-1:])] < 3: continue
        k = 1
        while k < min(6, len(head)) and cnt[tuple(head[-k - 1:])] >= 0.6 * cnt[tuple(head[-k:])] and cnt[tuple(head[-k - 1:])] >= 3: k += 1
        co = head[-k:] + tail
        if len(head) - k < 1 and len(r["words"]) > 1: continue
        while len(co) > 1 and co[-1] in LEGAL: co.pop()
        r["words"] = head[:-k]; r["co"] = " ".join(co)

def fetch(url, tries=3):
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=120); r.raise_for_status()
            b = r.content
            return gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b
        except Exception as e:
            print("retry", url, e, file=sys.stderr); time.sleep(3 * (i + 1))
    return None

def locs(data):
    return [e.text.strip() for e in ET.fromstring(data).iter() if e.tag.split("}")[-1] == "loc" and e.text]

def band(lo):
    if lo is None: return "Not stated"
    return "0-1 yrs" if lo < 1 else "1-3 yrs" if lo < 3 else "3-5 yrs" if lo < 5 else "5-8 yrs" if lo < 8 else "8+ yrs"

def phrases_of(r):
    w = [t for t in r["words"] if not any(ch.isdigit() for ch in t) and t not in STOP and len(t) > 1]
    out = set()
    for n in (2, 3):
        for i in range(len(w) - n + 1): out.add(" ".join(w[i:i + n]))
    return out

def aggregate(rows, today=None):
    if today is None:
        lim = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        ds = [r["date"] for r in rows if r["date"] <= lim]
        today = datetime.date.fromisoformat(max(ds)) if ds else datetime.date.today()
    cut = (today - datetime.timedelta(days=WINDOW_DAYS - 1)).isoformat()
    rows = [r for r in rows if cut <= r["date"] <= today.isoformat()]
    days = [(today - datetime.timedelta(days=WINDOW_DAYS - 1 - i)).isoformat() for i in range(WINDOW_DAYS)]
    di = {d: i for i, d in enumerate(days)}
    cities = collections.Counter(r["city"] for r in rows); exp = collections.Counter(band(r["lo"]) for r in rows)
    daily = collections.Counter(r["date"] for r in rows)
    pc = collections.Counter(); pt = collections.Counter()
    for r in rows:
        for ph in phrases_of(r): pt[ph] += 1; pc[(ph, r["city"])] += 1
    topc = [c for c, _ in cities.most_common(40)]; topp = [p for p, _ in pt.most_common(300)]; tp = set(topp)
    sc = {c: [0] * WINDOW_DAYS for c in topc}; sp = {p: [0] * WINDOW_DAYS for p in topp}
    bands = ["0-1 yrs", "1-3 yrs", "3-5 yrs", "5-8 yrs", "8+ yrs", "Not stated"]; se = {b: [0] * WINDOW_DAYS for b in bands}
    for r in rows:
        k = di[r["date"]]
        if r["city"] in sc: sc[r["city"]][k] += 1
        se[band(r["lo"])][k] += 1
        for ph in phrases_of(r) & tp: sp[ph][k] += 1
    extra = {}
    if any(r["co"] for r in rows):
        cc = collections.Counter(r["co"] for r in rows if r["co"]); topco = [c for c, _ in cc.most_common(300)]
        sco = {c: [0] * WINDOW_DAYS for c in topco}
        first = {}; info = {}
        for r in rows:
            c = r["co"]
            if not c: continue
            if c in sco: sco[c][di[r["date"]]] += 1
            if c not in first or r["date"] < first[c]: first[c] = r["date"]
            i = info.setdefault(c, [collections.Counter(), collections.Counter()]); i[0][r["city"]] += 1; i[1][" ".join(r["words"][:4])] += 1
        lead_cut = days[0]
        leads = sorted(([c, cc[c], " | ".join(k for k, _ in info[c][0].most_common(3)), " | ".join(k for k, _ in info[c][1].most_common(3)), first[c]] for c in first), key=lambda x: -x[1])
        extra = {"companies": [[c, n] for c, n in cc.most_common(60)], "leads": [l for l in leads if l[4] > lead_cut][:20000]}
        extra["series_company"] = sco
    srt = sorted(rows, key=lambda r: r["date"], reverse=True); pool = {r["slug"]: r for r in srt[:3000]}
    cc2 = collections.Counter(); co2 = collections.Counter(); pp2 = collections.Counter(); sco = extra.get("series_company", {})
    for r in srt:
        if r["city"] in sc and cc2[r["city"]] < 60: cc2[r["city"]] += 1; pool[r["slug"]] = r
        if r["co"] in sco and co2[r["co"]] < 30: co2[r["co"]] += 1; pool[r["slug"]] = r
        for ph in phrases_of(r) & tp:
            if pp2[ph] < 15: pp2[ph] += 1; pool[r["slug"]] = r
    latest = sorted(pool.values(), key=lambda r: r["date"], reverse=True)[:20000]
    return {**extra, "latest_date": today.isoformat(), "total": len(rows), "window_days": WINDOW_DAYS, "days": days,
            "series": {"city": sc, "kw": sp, "exp": se, **({"company": extra["series_company"]} if extra else {})},
            "cities": cities.most_common(60), "exp": [[k, exp[k]] for k in bands],
            "daily": [[d, daily.get(d, 0)] for d in days],
            "phrases": [[p, c, n] for (p, c), n in pc.most_common(8000) if n >= 3],
            "phrase_totals": [[p, n] for p, n in pt.most_common(3000) if n >= 5],
            "latest": [{"t": " ".join(r["words"]), "co": r["co"], "c": r["city"], "e": ("" if r["lo"] is None else f'{r["lo"]}-{r["hi"]}'), "d": r["date"], "s": r["slug"]} for r in latest]}

def main():
    idx = fetch(INDEX)
    if not idx: sys.exit("could not fetch sitemap index (blocked?)")
    active = sorted(u for u in locs(idx) if "active-jobs-sitemap" in u)
    queue = [TODAY] + active; print(len(queue), "job sitemaps")
    rows = []; seen = set(); fb = datetime.datetime.now(IST).date()
    for u in queue:
        d = fetch(u)
        if not d: continue
        n = 0
        for e in ET.fromstring(d):
            loc = lm = None
            for c in e:
                t = c.tag.split("}")[-1]
                if t == "loc": loc = (c.text or "").strip()
                elif t == "lastmod": lm = (c.text or "").strip()
            if not loc: continue
            r = parse(loc, lm, fb)
            if r and r["slug"] not in seen: seen.add(r["slug"]); rows.append(r); n += 1
        print(u.rsplit("/", 1)[-1], n); time.sleep(2)
    infer_companies(rows)
    total_all = len(rows)
    rows = [r for r in rows if FRESH & set(r["words"])]  # Foundit URLs have no experience, so keep fresher/intern-type titles
    print("kept fresher-type titles:", len(rows), "of", total_all)
    os.makedirs("out", exist_ok=True)
    with gzip.open("out/foundit_all_listings.csv.gz", "wt", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["posted", "city", "company", "title", "url"])
        for r in rows: w.writerow([r["date"], r["city"], r["co"], " ".join(r["words"]), BASE + "/job/" + r["slug"]])
    out = aggregate(rows); out["generated"] = datetime.datetime.utcnow().isoformat() + "Z"; out["all_urls"] = len(rows); out["matched_companies"] = sum(1 for r in rows if r["co"])
    with open("data/foundit.json", "w", encoding="utf-8") as f: json.dump(out, f, separators=(",", ":"))
    print("saved", out["total"], "of", len(rows))

if __name__ == "__main__":
    main()
