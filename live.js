/* live.js – stahování dat přímo v zařízení (bez vlastního serveru).
 * Android aplikace: HTTP jde přes nativní most NativeHttp (obchází CORS).
 * Docker / PC: HTTP jde přes /api/proxy na vlastním serveru (jen pro online.atletika.cz).
 * Obsahuje: kalendář + čtení propozic (port z atletika_tool.py), seznam oddílů, výsledky dne.
 * Nic z výsledků se neukládá na disk – drží se jen v paměti stránky. Propozice proběhlých závodů se z cache mažou. */
(function () {
"use strict";
const BASE = "https://online.atletika.cz";
const DAYS_AHEAD = 62, CACHE_DAYS = 3, PV = 4;
const KRAJE = {1:"Pražský",2:"Středočeský",3:"Jihočeský",4:"Plzeňský",5:"Karlovarský",6:"Ústecký",7:"Liberecký",8:"Královéhradecký",9:"Pardubický",10:"Vysočina",11:"Jihomoravský",12:"Olomoucký",13:"Moravskoslezský",14:"Zlínský"};

/* ---------- úložiště (jen drobnosti, vše v try/catch) ---------- */
const lsGet = k => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} };
const lsDel = k => { try { localStorage.removeItem(k); } catch (e) {} };
const hs = t => { let h = 0; for (let i = 0; i < t.length; i++) h = (h * 31 + t.charCodeAt(i)) | 0; return h + ":" + t.length; };
const pad = n => String(n).padStart(2, "0");
const isoOf = d => d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());

/* ---------- HTTP vrstva ---------- */
let _id = 0; const _cb = {};
window.__nhCb = function (id, st, txt) {
  const c = _cb[id]; if (!c) return; delete _cb[id];
  clearTimeout(c.tm);
  (st >= 200 && st < 400) ? c.ok(txt) : c.err(new Error("HTTP " + st));
};
const native = typeof window.NativeHttp !== "undefined" && window.NativeHttp && typeof window.NativeHttp.request === "function";
function checkUrl(u) { if (!/^https:\/\/online\.atletika\.cz\//.test(u)) throw new Error("adresa není povolená"); }
function http(method, url, body) {
  checkUrl(url);
  if (ATL.transport) return ATL.transport(method, url, body);
  if (native) {
    return new Promise((ok, err) => {
      const id = ++_id;
      _cb[id] = { ok, err, tm: setTimeout(() => { delete _cb[id]; err(new Error("časový limit")); }, 45000) };
      try { window.NativeHttp.request(id, method, url, body || ""); } catch (e) { clearTimeout(_cb[id].tm); delete _cb[id]; err(e); }
    });
  }
  if (location.origin === BASE) {
    return fetch(url, { method, body: method === "POST" ? body : undefined, credentials: "omit", headers: method === "POST" ? { "Content-Type": "application/x-www-form-urlencoded" } : undefined })
      .then(r => { if (!r.ok) throw new Error("HTTP " + r.status); return r.text(); });
  }
  return fetch("api/proxy?u=" + encodeURIComponent(url), { method, body: method === "POST" ? body : undefined, headers: method === "POST" ? { "Content-Type": "application/x-www-form-urlencoded" } : undefined })
    .then(r => { if (!r.ok) throw new Error("HTTP " + r.status); return r.text(); });
}
async function httpRetry(m, u, b) { try { return await http(m, u, b); } catch (e) { await new Promise(r => setTimeout(r, 700)); return http(m, u, b); } }
async function pool(items, n, fn) {
  let i = 0; const out = new Array(items.length);
  await Promise.all(Array.from({ length: Math.min(n, items.length) }, async () => {
    while (i < items.length) { const k = i++; try { out[k] = await fn(items[k], k); } catch (e) { out[k] = undefined; } }
  }));
  return out;
}
const parse = h => new DOMParser().parseFromString(h, "text/html");

/* ---------- Python regex -> JS (unicode \w a \b) ---------- */
const WC = "\\p{L}\\p{N}_";
function rx(src, flags) {
  let o = "", cls = false;
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if (c === "\\") {
      const n = src[++i];
      if (n === "w") o += cls ? WC : "[" + WC + "]";
      else if (n === "b" && !cls) o += "(?:(?<=[" + WC + "])(?![" + WC + "])|(?<![" + WC + "])(?=[" + WC + "]))";
      else o += "\\" + n;
      continue;
    }
    if (c === "[" && !cls) cls = true; else if (c === "]" && cls) cls = false;
    o += c;
  }
  return new RegExp(o, flags || "u");
}
const R_ = String.raw;
const CATS = [
  ["Přípravka", R_`přípravk|minipřípravk`], ["Mladší žactvo", R_`mladší\w*\s+žá|ml\.\s*žá|mladšího\s+žactva|mladší\s+žactvo`],
  ["Starší žactvo", R_`starší\w*\s+žá|st\.\s*žá|staršího\s+žactva|starší\s+žactvo`], ["Dorost", R_`dorost`],
  ["Junioři", R_`junior`], ["Dospělí", R_`\bmuži\b|\bženy\b|dospěl`]].map(([n, r]) => [n, rx(r)]);
const CATC = { "Přípravka": "P", "Mladší žactvo": "MZ", "Starší žactvo": "SZ", "Dorost": "D", "Junioři": "J", "Dospělí": "M" };
const NB = R_`(?<![\d,.:x×])`;
const DS = [];
for (const n of [30, 50, 60, 100, 150, 200, 300, 400]) DS.push(["Sprinty:" + n + " m", NB + n + R_`\s*m(?![\w])(?!\s*(př|přek|p\b))`]);
for (const n of [50, 60, 100, 110, 400]) DS.push(["Překážky:" + n + " m překážek", NB + n + R_`\s*m\s*(př|p(?![a-zěščřžýáíéúů]))|překážky\s*` + n + R_`\s*m`]);
for (const n of [500, 600, 650, 800, 1000, 1500, 2000, 3000]) DS.push(["Střední tratě:" + n + " m", NB + n + R_`\s*m(?![\w])`]);
DS.push(
  ["Dlouhé běhy:5000 m", NB + R_`5000\s*m(?![\w])|\b5\s*km`], ["Dlouhé běhy:10 km", NB + R_`10000\s*m|\b10\s*km`],
  ["Dlouhé běhy:Půlmaraton / maraton", R_`maraton|maratón`],
  ["Štafety:", R_`štafet|\b[3-6]\s*[x×]\s*(50|60|100|200|300|400|800|1000|1500)\s*m`],
  ["Skoky:Skok vysoký", R_`skok\w*\s+vysok|\blatk|laťk|\bvýšk\w*\b(?!\s*překáž)`], ["Skoky:Skok o tyči", R_`skok\w*\s+o\s+tyč|\btyčk|\btyč\b`],
  ["Skoky:Skok daleký", R_`skok\w*\s+dalek|\bdálk[aouy]\b`], ["Skoky:Trojskok", R_`trojskok|trojžabák`], ["Skoky:Skok z místa", R_`z\s+místa`],
  ["Vrhy a hody:Vrh koulí", R_`vrh\w*\s+koul|\bkoul`], ["Vrhy a hody:Hod oštěpem", R_`oštěp`], ["Vrhy a hody:Hod diskem", R_`\bdisk`],
  ["Vrhy a hody:Hod kladivem", R_`kladiv`], ["Vrhy a hody:Hod míčkem", R_`míček|míčk|kriket|tenisák`], ["Vrhy a hody:Medicinbal", R_`medic\w*|plným\s+míč|plný\s+míč`],
  ["Víceboj:Čtyřboj", R_`čtyřboj`], ["Víceboj:Trojboj", R_`trojboj`], ["Víceboj:Pěti- a šestiboj", R_`pětiboj|šestiboj`], ["Víceboj:", R_`víceboj|sedmiboj|desetiboj`],
  ["Dětské disciplíny:Člunkový běh", R_`člun`], ["Dětské disciplíny:Šplh", R_`šplh`], ["Dětské disciplíny:Švihadlo", R_`švihadl`],
  ["Dětské disciplíny:Překážková dráha", R_`opičí|překážkov\w+\s+(dráha|běh)`], ["Dětské disciplíny:Ostatní", R_`výdrž|raketk|snožmo|žebřík`],
  ["Sprinty:", R_`\bsprint`], ["Střední tratě:", R_`\b(333|666)\s*m`], ["Dlouhé běhy:", R_`12\s*minut`], ["Chůze:", R_`\bchůz`], ["Přespolní běh:", R_`přespol|\bkros`]);
const DISCS = DS.map(([k, r]) => [k, rx(r)]);
const NOT_RACE = rx(R_`školení|workshop|seminář|konference|prolonga|rozhodč|výcvikov|trenérsk|diagnostik|kurz\b|licenc|valná hromada|konzultac`, "iu");
const CLOSED = /uzavřen/i;
const RE_FULL = /^(\d{1,2})\.\s*(?:-\s*(\d{1,2})\.\s*)?(\d{1,2})\.\s*(\d{4})$/;
const RE_X1 = /^(\d{1,2})\.\s*(\d{1,2})\.\s*-\s*(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})$/;
const RE_X2 = /^(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})\s*-\s*(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})$/;
const CHUZE = rx(R_`chůz\w*(\s*\d+\s*m?\s*,?)+`, "gu");
const RX_ROCNIK = rx(R_`ročníky?\s+[\d\s\-–]+`, "gu");
const RX_ZAVR = rx(R_`uzavřen|pouze (pro )?(členy|oddíl)|jen pro (členy|oddíl)`, "iu");
const CC = {
  P: rx(R_`přípravk|minipř`), MZ: rx(R_`ml\.\s*žá|mladší`), SZ: rx(R_`st\.\s*žá|starší`), SZ0: rx(R_`^\s*(žáci|žákyně|žactvo)\s*$`),
  D: /dorost/, J: /junior/, M: rx(R_`muži|ženy|dospěl|\bmuž\b|\bžena\b`)
};

/* ---------- HTML -> tokeny / text ---------- */
function flat(root) {
  const out = [];
  (function w(n) {
    if (n.nodeType === 3) { const t = n.nodeValue.split(/\s+/).filter(Boolean).join(" "); if (t) out.push(t); return; }
    if (n.nodeType !== 1) return;
    const tg = n.tagName; if (tg === "SCRIPT" || tg === "STYLE") return;
    if (tg === "A" && n.getAttribute("href")) out.push("LINK:" + n.getAttribute("href"));
    for (const c of n.childNodes) w(c);
  })(root);
  return out;
}
const toText = markup => flat(parse("<body>" + markup).body).filter(t => !t.startsWith("LINK:")).join(" ");
function h2Sections(markup) {
  const parts = markup.split(/<h2[^>]*>([\s\S]*?)<\/h2>/i), out = {};
  for (let i = 1; i < parts.length - 1; i += 2) out[toText(parts[i]).trim().toLowerCase()] = parts[i + 1];
  return out;
}
function soutezRows(markup) {
  const rows = [];
  parse("<body>" + markup).querySelectorAll("tr").forEach(tr => {
    const c = [...tr.querySelectorAll("td,th")].map(x => x.textContent.split(/\s+/).filter(Boolean).join(" "));
    if (c.length >= 2 && c[0] && c[1]) rows.push([c[0], c[1]]);
  });
  return rows;
}
function catCodes(label) {
  const l = label.toLowerCase(), out = [];
  if (CC.P.test(l)) out.push("P");
  if (CC.MZ.test(l)) out.push("MZ"); else if (CC.SZ.test(l) || CC.SZ0.test(l)) out.push("SZ");
  if (CC.D.test(l)) out.push("D"); if (CC.J.test(l)) out.push("J"); if (CC.M.test(l)) out.push("M");
  return out;
}
function classify(text) {
  const low = text.toLowerCase().replace(CHUZE, " chůze ");
  const cats = CATS.filter(([, r]) => r.test(low)).map(([n]) => CATC[n]);
  if (/žáci|žákyn|žactv/.test(low) && !cats.includes("MZ") && !cats.includes("SZ")) cats.push("MZ", "SZ");
  return [cats, DISCS.filter(([, r]) => r.test(low)).map(([k]) => k)];
}
function guessFromName(name) {
  const n = name.toLowerCase(), c = [], t = [];
  if (/přípravk|přípravek/.test(n)) c.push("P"); if (/mladší|ml\. žactv/.test(n)) c.push("MZ"); if (/starší|st\. žactv/.test(n)) c.push("SZ");
  if (/žactv|žáky|žáků/.test(n) && !(c.includes("MZ") || c.includes("SZ"))) c.push("MZ", "SZ");
  if (n.includes("dorost")) c.push("D"); if (n.includes("junior")) c.push("J"); if (/dospěl|muži/.test(n)) c.push("M");
  for (const [k, r] of DISCS) { const s = k.split(":")[1]; if (s === "" || /^(Skoky|Vrhy|Přespolní|Chůze|Štafety)/.test(k)) if (r.test(n)) t.push(k); }
  return [c, t];
}
/* čtení jedné propozice: vrací záznam do cache */
function readPropozice(markup) {
  const secs = h2Sections(markup), rows = soutezRows(secs["soutěže"] || ""), tt = toText(secs["časový pořad"] || "");
  const cats = [], discs = [];
  for (const [lab] of rows) for (const c of catCodes(lab)) if (!cats.includes(c)) cats.push(c);
  if (!cats.length) for (const seg of toText(secs["startují"] || "").split(RX_ROCNIK)) for (const c of catCodes(seg)) if (!cats.includes(c)) cats.push(c);
  for (const blob of (rows.length ? rows.map(r => r[1]) : [tt])) for (const d of classify(blob)[1]) if (!discs.includes(d)) discs.push(d);
  const ds = (rows.map(([l, d]) => l + ": " + d).join("; ")).slice(0, 400) || tt.slice(0, 300);
  const ztxt = ["přihlášky", "další informace", "startují"].map(k => toText(secs[k] || "")).join(" ");
  return { cats, discs, closed: RX_ZAVR.test(ztxt), ver: rows.length > 0 || discs.length > 0 && !!tt, ds, pv: PV };
}

/* ---------- kalendář ---------- */
function parseCalendar(doc) {
  const toks = flat(doc.body), events = []; let cur = null;
  for (const t of toks) {
    let a = null, b = null, m;
    if ((m = RE_FULL.exec(t))) { const [, d1, d2, mo, yr] = m; a = yr + "-" + pad(mo) + "-" + pad(d1); b = yr + "-" + pad(mo) + "-" + pad(d2 || d1); }
    else if ((m = RE_X1.exec(t))) { const [d1, m1, d2, m2, yr] = m.slice(1).map(Number); a = yr + "-" + pad(m1) + "-" + pad(d1); b = (yr + (m2 < m1 ? 1 : 0)) + "-" + pad(m2) + "-" + pad(d2); }
    else if ((m = RE_X2.exec(t))) { const [d1, m1, y1, d2, m2, y2] = m.slice(1).map(Number); a = y1 + "-" + pad(m1) + "-" + pad(d1); b = y2 + "-" + pad(m2) + "-" + pad(d2); }
    if (a) { if (cur) events.push(cur); cur = { date: a, date_to: b, name: null, place: "", links: [] }; continue; }
    if (!cur) continue;
    if (t.startsWith("LINK:")) cur.links.push(new URL(t.slice(5), BASE + "/kalendar").href);
    else if (cur.name === null) cur.name = t;
    else if (!cur.place) cur.place = t;
  }
  if (cur) events.push(cur);
  const LAB = new Set(["od", "do", "typ", "datum", "kategorie", "disciplíny", "hledaný text"]), out = [];
  for (const e of events) {
    if (!e.name || LAB.has(e.name.trim().toLowerCase())) continue;
    const prop = e.links.find(l => l.includes("/Propozice/propozice/")) || "";
    const resL = e.links.find(l => /\/vysledky\/\d+/.test(l)) || "";
    const id = ((prop.match(/\/propozice\/(\d+)/i) || resL.match(/\/vysledky\/(\d+)/) || [])[1]) || "";
    out.push({ date: e.date, date_to: e.date_to, name: e.name, place: e.place, prop, id, res: !!resL });
  }
  return out;
}
async function fetchCalendar(from, to) {
  const page = await httpRetry("GET", BASE + "/kalendar");
  const doc = parse(page), form = [...doc.forms].find(f => f.querySelector('[name="DateFrom"]'));
  if (!form) return doc;
  const fields = [];
  form.querySelectorAll("input,select,textarea").forEach(e => {
    const n = e.getAttribute("name"); if (!n) return;
    const tg = e.tagName; let v = "";
    if (tg === "INPUT") {
      const ty = (e.getAttribute("type") || "text").toLowerCase();
      if (/^(submit|button|image|reset|file)$/.test(ty)) return;
      if ((ty === "checkbox" || ty === "radio") && !e.hasAttribute("checked")) return;
      v = e.getAttribute("value") || "";
    } else if (tg === "SELECT") {
      const o = [...e.options].find(x => x.hasAttribute("selected")) || e.options[0];
      v = o ? (o.hasAttribute("value") ? o.getAttribute("value") : o.textContent.trim()) : "";
    } else v = e.textContent || "";
    if (n === "DateFrom") v = from + "T00:00:00Z"; else if (n === "DateTo") v = to + "T23:59:59Z";
    fields.push([n, v]);
  });
  const url = new URL(form.getAttribute("action") || "/kalendar/", BASE + "/kalendar").href;
  return parse(await httpRetry("POST", url, new URLSearchParams(fields).toString()));
}

/* ---------- seznam závodů pro záložku Závody ---------- */
function buildRace(e, cache, ovr, today) {
  if ((e.date_to || e.date) < today) return null;                 // proběhlé závody se nezapisují
  if (NOT_RACE.test(e.name) || /uzavřen/i.test(e.name)) return null;
  const first = (e.place || "").split(" , ")[0], club = (e.place || "").includes(" , ") ? e.place.slice(e.place.indexOf(" , ") + 3) : "";
  let town = first, venue = "";
  const ci = first.indexOf(", "); if (ci >= 0) { town = first.slice(0, ci); venue = first.slice(ci + 2); }
  if (town.includes(" - ")) { const j = town.indexOf(" - "); venue = venue || town.slice(j + 3); town = town.slice(0, j); }
  town = town.trim(); venue = (venue || club).trim();
  const pc = e.prop ? cache[e.prop] : null;
  let c = [], t = [], ds = "", pr = false, cl = CLOSED.test(e.name);
  if (pc && pc.ver && (pc.cats.length || pc.discs.length)) { c = pc.cats; t = pc.discs; ds = pc.ds || ""; pr = true; }
  if (pc) { ds = ds || pc.ds || ""; cl = cl || !!pc.closed; }
  if (!c.length && !t.length) { [c, t] = guessFromName(e.name); pr = false; }
  const o = ovr[e.id];
  if (o) { c = o.c || c; t = o.t || t; ds = o.ds || ds; pr = true; cl = o.cl !== undefined ? o.cl : cl; }
  return { d: e.date, n: e.name, p: town, id: e.id, c, t, pr, v: venue, ds, cl };
}
let _busy = false;
async function liveRaces(onUpdate, onProg) {
  if (_busy) return null; _busy = true;
  try {
    const now = new Date(), today = isoOf(now), end = isoOf(new Date(now.getTime() + DAYS_AHEAD * 864e5));
    let ovr = {}; try { const r = await fetch("data/overrides.json"); if (r.ok) ovr = await r.json(); } catch (e) {}
    const events = parseCalendar(await fetchCalendar(today, end));
    if (!events.length) throw new Error("kalendář nevrátil žádné akce");
    let cache = lsGet("atl_pc" + PV) || {}; const t0 = Date.now();
    const stamp = () => new Date().getFullYear() + "-" + pad(new Date().getMonth() + 1) + "-" + pad(new Date().getDate()) + " " + pad(new Date().getHours()) + ":" + pad(new Date().getMinutes());
    let lastSig = (lsGet("atl_races_live") || {}).sig || ""; const emit = force => { const races = events.map(e => buildRace(e, cache, ovr, today)).filter(Boolean); const sig = hs(JSON.stringify(races)), j = { at: stamp(), races, sig }; if (force || sig !== lastSig) { lastSig = sig; onUpdate && onUpdate(j); } return j; };
    emit();                                                          // hned ukázat seznam (odhad podle názvu), pokud se liší od uloženého
    const todo = events.filter(e => e.prop && !NOT_RACE.test(e.name) && !(cache[e.prop] && cache[e.prop].pv === PV && t0 - cache[e.prop].t < CACHE_DAYS * 864e5));
    let done = 0;
    await pool(todo, 5, async e => {
      try { const h = await httpRetry("GET", e.prop); const rec = readPropozice(h); rec.t = Date.now(); cache[e.prop] = rec; } catch (err) {}
      done++; onProg && onProg({ done, total: todo.length });
    });
    const live = new Set(events.map(e => e.prop).filter(Boolean));
    for (const k of Object.keys(cache)) if (!live.has(k)) delete cache[k];      // propozice proběhlých závodů se mažou
    lsSet("atl_pc" + PV, cache);
    const j = emit(); lsSet("atl_races_live", j);
    onProg && onProg(null);
    return true;
  } finally { _busy = false; }
}
function cachedRaces() {
  const j = lsGet("atl_races_live"); if (!j || !Array.isArray(j.races)) return null;
  const today = isoOf(new Date()); j.races = j.races.filter(r => r.d >= today);   // proběhlé se z uložených dat vyhazují
  return j.races.length ? j : null;
}

/* ---------- oddíly ---------- */
const norm = s => (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "");
async function clubs(force) {
  const c = lsGet("atl_clubs");
  if (c && !force && Date.now() - c.t < 30 * 864e5 && c.list && c.list.length > 100) return c.list;
  const url = BASE + "/clenska-sekce/oddily/adresar-oddilu/", map = new Map();
  let season = new Date().getFullYear();
  for (let tries = 0; tries < 2; tries++) {
    map.clear();
    await pool(Object.keys(KRAJE), 4, async k => {
      const doc = parse(await httpRetry("POST", url, "season=" + season + "&region=" + k + "&fulltext="));
      doc.querySelectorAll("table.dataTable tr").forEach(tr => {
        if (tr.querySelector("th") || !tr.cells || tr.cells.length < 3) return;
        const img = tr.cells[0].querySelector("img"), id = img ? ((img.getAttribute("src") || "").match(/\/c(\d+)\./) || [])[1] || "" : "";
        const ab = tr.cells[1].textContent.trim(), name = tr.cells[2].textContent.trim(); if (!name) return;
        map.set(id || ab, { id, ab, name, k: +k, kn: KRAJE[k] });
      });
    });
    if (map.size > 100) break; season--;
  }
  if (map.size < 20) throw new Error("seznam oddílů se nepodařilo načíst");
  const list = [...map.values()].sort((a, b) => a.name.localeCompare(b.name, "cs"));
  lsSet("atl_clubs", { t: Date.now(), list });
  return list;
}

/* ---------- výsledky dne ---------- */
const PAGES = {};      // jen v paměti: iso -> { t, pages }
function parseResults(html, evId) {
  const doc = parse(html), out = { id: evId, title: "", groups: [] };
  let disc = "", date = "", time = "";
  doc.querySelectorAll("h2,table.phaseHeader,table.resulttable").forEach(n => {
    if (n.tagName === "H2") {
      const t = n.textContent.trim(); if (/^(Naše projekty|Zpravodajství|Organizace)$/i.test(t)) return;
      if (!out.title) out.title = t; else disc = t; return;
    }
    if (n.classList.contains("phaseHeader")) {
      const m = n.textContent.replace(/\s+/g, " ").match(/(\d{1,2})\.(\d{1,2})\.(\d{4})(?:\s*-\s*(\d{1,2}:\d{2}))?/);
      date = m ? m[3] + "-" + pad(m[2]) + "-" + pad(m[1]) : ""; time = (m && m[4]) || ""; return;
    }
    const hd = [...n.rows[0].cells].map(c => c.textContent.trim().toLowerCase());
    const ix = (re, d) => { const i = hd.findIndex(h => re.test(h)); return i >= 0 ? i : d; };
    const iN = ix(/^jméno/, 2), iY = ix(/^ročník/, 3), iC = ix(/oddíl/, 4), iP = ix(/^výkon/, 6), iW = ix(/^vítr/, -1);
    const rows = [];
    [...n.rows].slice(1).forEach(tr => {
      const c = tr.cells; if (c.length <= Math.max(iN, iP)) return;
      const a = c[iN].querySelector("a"), img = c[iC] && c[iC].querySelector("img");
      const cc = c[iN].cloneNode(true); cc.querySelectorAll(".athletepintname,.startlistnote").forEach(x => x.remove());
      const nm = (a ? a.textContent : cc.textContent).replace(/\s+/g, " ").trim(); if (!nm) return;
      const cn = c[iC] ? ((c[iC].querySelector(".noprint") || c[iC]).textContent.replace(/\s+/g, " ").trim()) : "";
      rows.push({
        rk: c[0].textContent.trim(), nm, yr: (c[iY] ? c[iY].textContent.trim() : ""), club: cn,
        cid: img ? ((img.getAttribute("src") || "").match(/\/c(\d+)\./) || [])[1] || "" : "",
        perf: c[iP].textContent.replace(/\s+/g, " ").trim(), wind: iW >= 0 && c[iW] ? c[iW].textContent.trim() : "",
        href: a && a.getAttribute("href") ? new URL(a.getAttribute("href"), BASE).href : ""
      });
    });
    out.groups.push({ disc, date, time, rows });
  });
  return out;
}
async function dayPages(iso, onProg) {
  const c = PAGES[iso], today = isoOf(new Date());
  if (c && (iso < today || Date.now() - c.t < 5 * 60e3)) return c.pages;
  const evs = parseCalendar(await fetchCalendar(iso, iso));
  const withRes = evs.filter(e => e.res), pages = []; let done = 0;
  onProg && onProg({ done: 0, total: withRes.length, events: evs.length });
  await pool(withRes, 5, async e => {
    try {
      const p = parseResults(await httpRetry("GET", BASE + "/vysledky/" + e.id + "/"), e.id);
      p.name = p.title || e.name; p.place = e.place; pages.push(p);
    } catch (err) { pages.push({ id: e.id, name: e.name, place: e.place, groups: [], err: true }); }
    done++; onProg && onProg({ done, total: withRes.length, events: evs.length });
  });
  const res = { events: evs.length, withRes: withRes.length, list: pages };
  PAGES[iso] = { t: Date.now(), pages: res };
  return res;
}
function forClub(res, club, iso) {
  const cn = norm(club.name), out = []; let athletes = 0;
  for (const p of res.list) {
    const gs = [];
    for (const g of p.groups) {
      if (g.date && g.date !== iso) continue;
      const rows = g.rows.filter(r => (club.id && r.cid === club.id) || (!r.cid && norm(r.club) === cn) || (!club.id && norm(r.club) === cn));
      if (rows.length) { gs.push({ disc: g.disc, time: g.time, rows }); athletes += rows.length; }
    }
    if (gs.length) out.push({ id: p.id, name: p.name, place: p.place, groups: gs });
  }
  return { events: out, athletes };
}
function dropPast() { const lim = isoOf(new Date(Date.now() - 20 * 864e5)); for (const k of Object.keys(PAGES)) if (k < lim) delete PAGES[k]; }

const ATL = window.ATL = {
  native, KRAJE, BASE, transport: null,
  netOk: () => native || location.origin === BASE || /^https?:$/.test(location.protocol),
  liveRaces, cachedRaces, clubs, dayPages, forClub, dropPast, norm, clearDay: iso => { delete PAGES[iso]; },
  _t: { classify, readPropozice, catCodes, parseCalendar, parseResults, guessFromName, buildRace, h2Sections, soutezRows, rx }
};
})();
