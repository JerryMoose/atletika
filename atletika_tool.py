#!/usr/bin/env python3
"""
Atletický kalendář pro trenéra – lokální nástroj (jen standardní knihovna Pythonu 3.8+).

Co dělá:
  1) stáhne kalendář z online.atletika.cz/kalendar na ~2 měsíce dopředu
  2) u každého závodu otevře veřejné propozice a z textu vyčte kategorie a disciplíny
  3) zapíše site/data/races.json, ze kterého čte stránka site/index.html (ta se už negeneruje)
  4) ručně ověřené závody bere z data/overrides.json (mají přednost před automatickým čtením)

Spuštění:   python atletika_tool.py
Pomoc:      python atletika_tool.py --inspect   (vypíše pole formuláře kalendáře)

Denní spouštění: Windows = Plánovač úloh, Mac/Linux = cron (viz návod v chatu).
"""
import html, json, os, re, sys, time, urllib.request, urllib.parse
from datetime import date, timedelta
from html.parser import HTMLParser

# ---------------- NASTAVENÍ ----------------
BASE = "https://online.atletika.cz"
# Sem vlož adresu z prohlížeče po nastavení Od/Do na webu svazu (viz návod).
# Když zůstane výchozí, stáhne se jen výchozí rozsah kalendáře (cca 1 měsíc).
CAL_URL = os.environ.get("CAL_URL") or "https://online.atletika.cz/kalendar"
DAYS_AHEAD = 62                  # kolik dní dopředu
CACHE_DAYS = 3                   # po kolika dnech znovu číst propozice
HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(HERE, "data"))
SITE_DIR = os.environ.get("SITE_DIR", os.path.join(HERE, "site"))
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(SITE_DIR, exist_ok=True)
CACHE = os.path.join(DATA_DIR, "propozice_cache4.json")
PV = 4   # verze čtení propozic: po změně pravidel se propozice načtou znovu
OUT = os.path.join(SITE_DIR, "data", "races.json")
OVR = os.path.join(DATA_DIR, "overrides.json")
os.makedirs(os.path.dirname(OUT), exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (atletika-tool; osobni pouziti)"}

# Regiony podle místa konání (upravuj dle potřeby)
UK = r"(Most|Rumburk|Krupka|Louny|Klášterec|Děčín|Bílina|Chomutov|Teplice|Ústí nad Labem|Litoměřice|Žatec|Počerady|Lovosice|Roudnice|Kadaň|Jirkov|Varnsdorf|Šluknov|Podbořany|Duchcov|Litvínov)"
PR = r"(Praha|Kladno|Nehvizdy|Český Brod|Nové Strašecí|Mladá Boleslav|Beroun|Slaný|Sedlčany|Říčany|Čelákovice|Líbeznice|Černošice|Benešov|Poděbrady|Nymburk|Kolín|Veletov|Neratovice|Mělník|Kralupy|Brandýs|Mníšek|Jesenice|Úvaly|Kostelec nad Černými)"

CATS = [
    ("Přípravka", r"přípravk|minipřípravk"),
    ("Mladší žactvo", r"mladší\w*\s+žá|ml\.\s*žá|mladšího\s+žactva|mladší\s+žactvo"),
    ("Starší žactvo", r"starší\w*\s+žá|st\.\s*žá|staršího\s+žactva|starší\s+žactvo"),
    ("Dorost", r"dorost"),
    ("Junioři", r"junior"),
    ("Dospělí", r"\bmuži\b|\bženy\b|dospěl"),
]
CATC = {"Přípravka": "P", "Mladší žactvo": "MZ", "Starší žactvo": "SZ", "Dorost": "D", "Junioři": "J", "Dospělí": "M"}
NB = r"(?<![\d,.:x×])"
DISCS = []
for n in (30, 50, 60, 100, 150, 200, 300, 400):
    DISCS.append(("Sprinty:%d m" % n, NB + r"%d\s*m(?![\w])(?!\s*(př|přek|p\b))" % n))
for n in (50, 60, 100, 110, 400):
    DISCS.append(("Překážky:%d m překážek" % n, NB + r"%d\s*m\s*(př|p(?![a-zěščřžýáíéúů]))|překážky\s*%d\s*m" % (n, n)))
for n in (500, 600, 650, 800, 1000, 1500, 2000, 3000):
    DISCS.append(("Střední tratě:%d m" % n, NB + r"%d\s*m(?![\w])" % n))
DISCS += [
    ("Dlouhé běhy:5000 m", NB + r"5000\s*m(?![\w])|\b5\s*km"),
    ("Dlouhé běhy:10 km", NB + r"10000\s*m|\b10\s*km"),
    ("Dlouhé běhy:Půlmaraton / maraton", r"maraton|maratón"),
    ("Štafety:", r"štafet|\b[3-6]\s*[x×]\s*(50|60|100|200|300|400|800|1000|1500)\s*m"),
    ("Skoky:Skok vysoký", r"skok\w*\s+vysok|\blatk|laťk|\bvýšk\w*\b(?!\s*překáž)"),
    ("Skoky:Skok o tyči", r"skok\w*\s+o\s+tyč|\btyčk|\btyč\b"),
    ("Skoky:Skok daleký", r"skok\w*\s+dalek|\bdálk[aouy]\b"),
    ("Skoky:Trojskok", r"trojskok|trojžabák"),
    ("Skoky:Skok z místa", r"z\s+místa"),
    ("Vrhy a hody:Vrh koulí", r"vrh\w*\s+koul|\bkoul"),
    ("Vrhy a hody:Hod oštěpem", r"oštěp"),
    ("Vrhy a hody:Hod diskem", r"\bdisk"),
    ("Vrhy a hody:Hod kladivem", r"kladiv"),
    ("Vrhy a hody:Hod míčkem", r"míček|míčk|kriket|tenisák"),
    ("Vrhy a hody:Medicinbal", r"medic\w*|plným\s+míč|plný\s+míč"),
    ("Víceboj:Čtyřboj", r"čtyřboj"),
    ("Víceboj:Trojboj", r"trojboj"),
    ("Víceboj:Pěti- a šestiboj", r"pětiboj|šestiboj"),
    ("Víceboj:", r"víceboj|sedmiboj|desetiboj"),
    ("Dětské disciplíny:Člunkový běh", r"člun"),
    ("Dětské disciplíny:Šplh", r"šplh"),
    ("Dětské disciplíny:Švihadlo", r"švihadl"),
    ("Dětské disciplíny:Překážková dráha", r"opičí|překážkov\w+\s+(dráha|běh)"),
    ("Dětské disciplíny:Ostatní", r"výdrž|raketk|snožmo|žebřík"),
    ("Sprinty:", r"\bsprint"),
    ("Střední tratě:", r"\b(333|666)\s*m"),
    ("Dlouhé běhy:", r"12\s*minut"),
    ("Chůze:", r"\bchůz"),
    ("Přespolní běh:", r"přespol|\bkros"),
]
NOT_RACE = re.compile(r"školení|workshop|seminář|konference|prolonga|rozhodč|výcvikov|trenérsk|diagnostik|kurz\b|licenc|valná hromada|konzultac", re.I)
CLOSED = re.compile(r"uzavřen", re.I)
DATE_RE = re.compile(r"^(\d{1,2})\.\s*(?:-\s*\d{1,2}\.\s*)?(?:(\d{1,2})\.\s*)?(?:-\s*(\d{1,2})\.\s*(\d{1,2})\.\s*)?(\d{4})$")
DATE_FULL = re.compile(r"^(\d{1,2})\.\s*(?:-\s*(\d{1,2})\.\s*)?(\d{1,2})\.\s*(\d{4})$")
DATE_X1 = re.compile(r"^(\d{1,2})\.\s*(\d{1,2})\.\s*-\s*(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})$")
DATE_X2 = re.compile(r"^(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})\s*-\s*(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})$")


def get(url, data=None):
    req = urllib.request.Request(url, data=data, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
        enc = r.headers.get_content_charset() or "utf-8"
    return raw.decode(enc, errors="replace")


class Flat(HTMLParser):
    """Rozloží HTML na tokeny: text a odkazy (LINK:href)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tok = []
        self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.tok.append("LINK:" + href)
    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
    def handle_data(self, d):
        if not self.skip:
            t = " ".join(d.split())
            if t:
                self.tok.append(t)


def to_text(markup):
    p = Flat()
    p.feed(markup)
    return " ".join(t for t in p.tok if not t.startswith("LINK:"))


def parse_calendar(markup):
    p = Flat()
    p.feed(markup)
    toks = p.tok
    events, cur = [], None
    for t in toks:
        m = DATE_FULL.match(t)
        a = b = None
        if m:
            d1, d2, mo, yr = m.group(1), m.group(2), m.group(3), m.group(4)
            a = f"{int(yr):04d}-{int(mo):02d}-{int(d1):02d}"
            b = f"{int(yr):04d}-{int(mo):02d}-{int(d2 or d1):02d}"
        else:
            m = DATE_X1.match(t)
            if m:
                d1, m1, d2, m2, yr = [int(x) for x in m.groups()]
                a = f"{yr:04d}-{m1:02d}-{d1:02d}"
                b = f"{yr + (1 if m2 < m1 else 0):04d}-{m2:02d}-{d2:02d}"
            else:
                m = DATE_X2.match(t)
                if m:
                    d1, m1, y1, d2, m2, y2 = [int(x) for x in m.groups()]
                    a = f"{y1:04d}-{m1:02d}-{d1:02d}"
                    b = f"{y2:04d}-{m2:02d}-{d2:02d}"
        if a:
            if cur:
                events.append(cur)
            cur = {"date": a, "date_to": b, "name": None, "place": "", "links": []}
            continue
        if cur is None:
            continue
        if t.startswith("LINK:"):
            cur["links"].append(urllib.parse.urljoin(BASE, t[5:]))
        elif cur["name"] is None:
            cur["name"] = t
        elif not cur["place"]:
            cur["place"] = t
    if cur:
        events.append(cur)
    out = []
    LABELS = {"od", "do", "typ", "datum", "kategorie", "disciplíny", "hledaný text"}
    for e in events:
        if not e["name"] or e["name"].strip().lower() in LABELS:
            continue
        prop = next((l for l in e["links"] if "/Propozice/propozice/" in l), "")
        reg = next((l for l in e["links"] if "Registrations" in l or "seznam-prihlasek" in l), "")
        out.append({"date": e["date"], "date_to": e["date_to"], "name": e["name"],
                    "place": e["place"], "prop": prop, "reg": reg})
    return out


def shift_dates(url, start, end):
    """Přepíše data v zkopírované adrese na dnešek .. dnešek+DAYS_AHEAD."""
    def rep_dmy(m):
        return m.group(0)
    seen = {"n": 0}
    def sub_iso(m):
        seen["n"] += 1
        return (start if seen["n"] == 1 else end).isoformat()
    def sub_dmy(m):
        seen["n"] += 1
        d = start if seen["n"] == 1 else end
        sep = m.group(2)
        return f"{d.day}{sep}{d.month}{sep}{d.year}"
    u = urllib.parse.unquote(url)
    u2 = re.sub(r"\d{4}-\d{2}-\d{2}", sub_iso, u)
    if seen["n"] == 0:
        u2 = re.sub(r"(\d{1,2})(\.)\d{1,2}\.\d{4}", sub_dmy, u)
    if seen["n"] == 0:
        return url, False
    return u2.replace(" ", "%20"), True


class FormParser(HTMLParser):
    """Najde formuláře a jejich pole (včetně výchozích hodnot selectů)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms, self.cur, self.sel, self.opt = [], None, None, None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.cur = {"action": a.get("action", ""), "method": (a.get("method") or "get").lower(), "fields": [], "selects": {}}
            self.forms.append(self.cur)
        elif self.cur is not None:
            if tag == "input":
                typ = (a.get("type") or "text").lower()
                if a.get("name") and typ not in ("submit", "button", "image", "reset", "file") and not (typ in ("checkbox", "radio") and "checked" not in a):
                    self.cur["fields"].append([a["name"], a.get("value", "")])
            elif tag == "select" and a.get("name"):
                self.sel = {"name": a["name"], "opts": [], "selected": None}
            elif tag == "option" and self.sel is not None:
                self.opt = {"value": a.get("value"), "text": ""}
                self.sel["opts"].append(self.opt)
                if "selected" in a:
                    self.sel["selected"] = self.opt
    def handle_data(self, d):
        if self.opt is not None:
            self.opt["text"] += d
    def handle_endtag(self, tag):
        if tag == "option":
            self.opt = None
        elif tag == "select" and self.sel is not None and self.cur is not None:
            o = self.sel["selected"] or (self.sel["opts"][0] if self.sel["opts"] else None)
            val = "" if o is None else (o["value"] if o["value"] is not None else o["text"].strip())
            self.cur["fields"].append([self.sel["name"], val])
            self.cur["selects"][self.sel["name"]] = [(x["value"], x["text"].strip()) for x in self.sel["opts"]]
            self.sel = None
        elif tag == "form":
            self.cur = None


def fetch_calendar(start, end, inspect=False):
    """GET stránku kalendáře, najde formulář s DateFrom/DateTo a odešle ho s našimi daty."""
    import http.cookiejar
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = list(UA.items())
    page = op.open(CAL_URL, timeout=30).read().decode("utf-8", errors="replace")
    fp = FormParser()
    fp.feed(page)
    form = next((f for f in fp.forms if any(n == "DateFrom" for n, _ in f["fields"])), None)
    if not form:
        print("! Formulář s DateFrom nenalezen, používám jen výchozí rozsah.")
        return page
    fields = []
    for n, v in form["fields"]:
        if n == "DateFrom":
            v = f"{start.isoformat()}T00:00:00Z"
        elif n == "DateTo":
            v = f"{end.isoformat()}T23:59:59Z"
        fields.append((n, v))
    if inspect:
        for n, opts in form["selects"].items():
            print("SELECT", n, opts[:12], "..." if len(opts) > 12 else "")
        print("ODESÍLÁM:", fields)
    data = urllib.parse.urlencode(fields).encode()
    url = urllib.parse.urljoin(CAL_URL, form["action"] or "/kalendar/")
    req = urllib.request.Request(url, data=data, headers={**UA, "Referer": CAL_URL, "Content-Type": "application/x-www-form-urlencoded"})
    return op.open(req, timeout=60).read().decode("utf-8", errors="replace")


class SoutezeParser(HTMLParser):
    """V propozicích je nadpis <h2>Soutěže</h2> a pod ním tabulka: kategorie | disciplíny."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.on = False; self.h2 = False; self.h2t = ""; self.cell = None; self.row = None; self.rows = []
    def handle_starttag(self, tag, attrs):
        if tag == "h2":
            self.h2 = True; self.h2t = ""
        elif self.on and tag == "tr":
            self.row = []
        elif self.on and tag in ("td", "th") and self.row is not None:
            self.cell = ""
    def handle_endtag(self, tag):
        if tag == "h2":
            self.h2 = False
            self.on = self.h2t.strip().lower() == "soutěže"
        elif self.on and tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join(self.cell.split())); self.cell = None
        elif self.on and tag == "tr" and self.row is not None:
            if len(self.row) >= 2 and self.row[0] and self.row[1]:
                self.rows.append((self.row[0], self.row[1]))
            self.row = None
    def handle_data(self, d):
        if self.h2:
            self.h2t += d
        if self.cell is not None:
            self.cell += d


def h2_sections(markup):
    parts = re.split(r"<h2[^>]*>(.*?)</h2>", markup, flags=re.S | re.I)
    out = {}
    for i in range(1, len(parts) - 1, 2):
        out[to_text(parts[i]).strip().lower()] = parts[i + 1]
    return out


def soutez_rows(markup):
    p = SoutezeParser()
    p.feed(markup)
    return p.rows


def cat_codes(label):
    l = label.lower()
    out = []
    if re.search(r"přípravk|minipř", l): out.append("P")
    if re.search(r"ml\.\s*žá|mladší|ml\.\s*žá", l): out.append("MZ")
    elif re.search(r"st\.\s*žá|starší", l) or re.fullmatch(r"\s*(žáci|žákyně|žactvo)\s*", l): out.append("SZ")
    if "dorost" in l: out.append("D")
    if "junior" in l: out.append("J")
    if re.search(r"muži|ženy|dospěl|\bmuž\b|\bžena\b", l): out.append("M")
    return out


def classify(text):
    low = re.sub(r"chůz\w*(\s*\d+\s*m?\s*,?)+", " chůze ", text.lower())
    cats = [CATC[n] for n, rx in CATS if re.search(rx, low)]
    if re.search(r"žáci|žákyn|žactv", low) and "MZ" not in cats and "SZ" not in cats:
        cats += ["MZ", "SZ"]
    discs = [k for k, rx in DISCS if re.search(rx, low)]
    return cats, discs


def clean_old_caches():
    for fn in os.listdir(DATA_DIR):
        if fn.startswith("propozice_cache") and fn != os.path.basename(CACHE):
            try:
                os.remove(os.path.join(DATA_DIR, fn))
            except OSError:
                pass


def load_cache():
    clean_old_caches()
    try:
        with open(CACHE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def main():
    today = date.today()
    end = today + timedelta(days=DAYS_AHEAD)
    if "--inspect" in sys.argv:
        markup = fetch_calendar(today, end, inspect=True)
        ev = parse_calendar(markup)
        print("Nalezeno akcí:", len(ev))
        if ev:
            print("První:", ev[0]["date"], ev[0]["name"], "| Poslední:", ev[-1]["date"], ev[-1]["name"])
        return
    print("Stahuji kalendář", today, "až", end)
    events = parse_calendar(fetch_calendar(today, end))
    print("Nalezeno akcí:", len(events))
    if events:
        print("Rozsah:", min(e["date"] for e in events), "až", max(e["date"] for e in events))

    cache = load_cache()
    now = time.time()
    n_read = 0
    for e in events:
        e["race"] = not NOT_RACE.search(e["name"])
        e["closed"] = bool(CLOSED.search(e["name"]))
        e["cats"], e["discs"], e["source"] = [], [], "none"
        if not e["race"] or not e["prop"]:
            continue
        c = cache.get(e["prop"])
        if c and c.get("pv") == PV and now - c["t"] < CACHE_DAYS * 86400:
            e["cats"], e["discs"], e["source"] = c["cats"], c["discs"], ("propozice" if c.get("ver") else "none")
            e["ds"] = c.get("ds", "")
            e["closed"] = e["closed"] or c.get("closed", False)
            continue
        try:
            markup = get(e["prop"])
            text = to_text(markup)
            secs = h2_sections(markup)
            rows = soutez_rows(markup)
            tt = to_text(secs.get("časový pořad", ""))
            cats, discs = [], []
            for lab, dt in rows:
                for c in cat_codes(lab):
                    if c not in cats: cats.append(c)
            if not cats:
                for seg in re.split(r"ročníky?\s+[\d\s\-–]+", to_text(secs.get("startují", ""))):
                    for c in cat_codes(seg):
                        if c not in cats: cats.append(c)
            for blob in ([dt for _, dt in rows] or [tt]):
                for d in classify(blob)[1]:
                    if d not in discs: discs.append(d)
            ds = "; ".join(("%s: %s" % (l, d)) for l, d in rows)[:400] or tt[:300]
            rows = rows or ([("", tt)] if discs else [])
            sec = ds
            ztxt = " ".join(to_text(secs.get(k, "")) for k in ("přihlášky", "další informace", "startují"))
            closed = bool(re.search(r"uzavřen|pouze (pro )?(členy|oddíl)|jen pro (členy|oddíl)", ztxt, re.I))
            cache[e["prop"]] = {"t": now, "cats": cats, "discs": discs, "closed": closed, "ver": bool(rows), "ds": ds, "pv": PV}
            e["cats"], e["discs"], e["source"] = cats, discs, "propozice" if rows else "none"
            e["ds"] = ds
            e["closed"] = e["closed"] or closed
            n_read += 1
            if n_read % 10 == 0:
                print("  přečteno propozic:", n_read)
            time.sleep(0.4)
        except Exception as ex:
            print("  ! propozice se nepodařilo načíst:", e["prop"], ex)
    live = {e["prop"] for e in events if e["prop"]}
    cache = {k: v for k, v in cache.items() if k in live}          # propozice proběhlých závodů se mažou
    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)

    try:
        with open(OVR, encoding="utf-8") as f:
            ovr = json.load(f)
    except Exception:
        ovr = {}
    races = []
    for e in events:
        if (e.get("date_to") or e["date"]) < today.isoformat():
            continue                                                  # proběhlé závody se nezapisují
        if not e["race"] or re.search(r"uzavřen", e["name"], re.I):
            continue
        mid = re.search(r"/propozice/(\d+)", e["prop"] or "")
        eid = mid.group(1) if mid else ""
        first, _, club = (e["place"] or "").partition(" , ")      # "Město[, hala] , Pořadatel"
        town, _, venue = first.partition(", ")
        if " - " in town:
            town, _, v2 = town.partition(" - ")
            venue = venue or v2
        town = town.strip(); venue = (venue or club).strip()
        c, t, ds, pr, cl = [], [], e.get("ds", ""), e["source"] == "propozice", e["closed"]
        if e["source"] == "propozice":
            c, t = e["cats"], e["discs"]
        if not c and not t:
            c, t = guess_from_name(e["name"])
            pr = False
        o = ovr.get(eid)
        if o:
            c, t, ds, pr, cl = o.get("c", c), o.get("t", t), o.get("ds", ds), True, o.get("cl", cl)
        races.append({"d": e["date"], "n": e["name"], "p": town, "id": eid, "c": c, "t": t, "pr": pr, "v": venue, "ds": ds, "cl": cl})
    payload = {"at": time.strftime("%Y-%m-%d %H:%M"), "races": races}
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, OUT)
    print("Hotovo. Zapsáno", len(races), "závodů do", OUT)


def guess_from_name(name):
    n = name.lower(); c = []; t = []
    if re.search(r"přípravk|přípravek", n): c.append("P")
    if re.search(r"mladší|ml\. žactv", n): c.append("MZ")
    if re.search(r"starší|st\. žactv", n): c.append("SZ")
    if re.search(r"žactv|žáky|žáků", n) and not ("MZ" in c or "SZ" in c): c += ["MZ", "SZ"]
    if "dorost" in n: c.append("D")
    if "junior" in n: c.append("J")
    if re.search(r"dospěl|muži", n): c.append("M")
    for k, rx in DISCS:
        if k.split(":")[1] == "" or k.startswith(("Skoky", "Vrhy", "Přespolní", "Chůze", "Štafety")):
            if re.search(rx, n): t.append(k)
    return c, t


if __name__ == "__main__":
    main()
