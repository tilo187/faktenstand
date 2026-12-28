"""Baut die statische Seite aus content/*.yaml und data/*.json nach dist/."""
import json, os, re, html, shutil, datetime, math, sys
import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
CFG = yaml.safe_load(open(os.path.join(ROOT, "config.yaml"), encoding="utf-8"))
DIST = os.path.join(ROOT, "dist")
DATA = {}
TOPICS = []
for slug in CFG["themen"]:
    t = yaml.safe_load(open(os.path.join(ROOT, "content", slug + ".yaml"), encoding="utf-8"))
    TOPICS.append(t)
    for g in t["grafiken"]:
        fn = os.path.join(ROOT, "data", g["id"] + ".json")
        if os.path.exists(fn):
            DATA[g["id"]] = json.load(open(fn, encoding="utf-8"))

WEITERE = set(CFG.get("weitere_grafiken") or [])       # stehen am Seitenende unter "Weitere Grafiken", eingeklappt
LEIT = set(CFG.get("leitgrafiken") or [])             # offen je Kapitel (sonst die erste Grafik)
ZAEHLUNG = (CFG.get("zaehlung") or {}).get("goatcounter")   # Kürzel des GoatCounter-Kontos, leer = keine Zählung
_sf = os.path.join(ROOT, "content", "stichworte.yaml")
STICH = (yaml.safe_load(open(_sf, encoding="utf-8")) or {}) if os.path.exists(_sf) else {}

# ---------------- Zahlen und Platzhalter ----------------
def de_num(v, dec):
    s = f"{abs(v) + 1e-9:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("−" if v < 0 and round(abs(v), dec) != 0 else "") + s

def unit_txt(u):
    if not u or u.startswith("Index") or u == "Kinder je Frau": return ""
    if u == "€ je Monat": return " €"
    if u == "t je Einwohner": return " t"
    return " " + u

def is_quarter(p):
    if not isinstance(p, float): return False
    f = (p - int(p)) * 4
    return abs(f - round(f) - 0.004) < 1e-6
def period_txt(p):
    if is_quarter(p):   # Quartal als Dezimaljahr mit Kennung +0,001
        return f"{int(round((p - int(p)) * 4)) + 1}. Quartal {int(p)}"
    if isinstance(p, float):   # Monat als Dezimaljahr (Januar = ganze Zahl als float, Jahre sind int)
        jj = int(p); mm = int(round((p - jj) * 12)) + 1
        return ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"][mm - 1] + f" {jj}"
    m = re.match(r"^(\d{4})-S([12])$", str(p))
    if m: return f"{m.group(2)}. Halbjahr {m.group(1)}"
    m = re.match(r"^(\d{4})-(\d{2})$", str(p))
    mon = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
    return f"{mon[int(m.group(2)) - 1]} {m.group(1)}" if m else str(p)

class Err(Exception): pass

def code_of(d, c):
    if c.startswith("#"): return d["series"][int(c[1:])]["code"]
    codes = [s["code"] for s in d["series"]]
    if c not in codes: raise Err(f"Reihe {c} fehlt in {d['id']}")
    return c

def arr(d, c, mode=None):
    v = d["values"]
    m = {"n": "nominal", "r": "real", "a": "absolut"}.get(mode) if mode else ("real" if "real" in v else "nominal")
    return v[m][code_of(d, c)]

def year_idx(d, a, tok):
    Y = [str(y) for y in d["years"]]
    if tok == "L":
        for i in range(len(a) - 1, -1, -1):
            if a[i] is not None: return i
    if tok == "S": return Y.index(str(d["standardjahr"]))
    m = re.fullmatch(r"L-(\d+)", str(tok))
    if m:  # n Perioden vor dem letzten Wert (z. B. L-12 = Vorjahresmonat)
        return year_idx(d, a, "L") - int(m.group(1))
    if tok in ("max", "min"):
        pts = [(v, i) for i, v in enumerate(a) if v is not None]
        return (max if tok == "max" else min)(pts)[1]
    if str(tok) in Y: return Y.index(str(tok))
    raise Err(f"Jahr {tok} fehlt in {d['id']}")

def val(d, c, tok, mode=None):
    a = arr(d, c, mode); i = year_idx(d, a, tok)
    if a[i] is None: raise Err(f"kein Wert {d['id']} {c} {tok}")
    return a[i], d["years"][i]

DAT = {"Niederlande": "den Niederlanden", "Slowakei": "der Slowakei", "Schweiz": "der Schweiz", "Türkei": "der Türkei"}
NOM = {"Niederlande": "die Niederlande", "Slowakei": "die Slowakei", "Schweiz": "die Schweiz", "Türkei": "die Türkei"}
def art(name, flag):
    if flag == "in" and name.startswith("Lkr. "): return "im Landkreis " + name[5:]
    if flag == "in" and name.startswith("Kreis "): return "im Kreis " + name[6:]
    if flag == "in":
        for k, v in DAT.items():
            if name.startswith(k): return v + name[len(k):]
    if flag == "nom":
        for k, v in NOM.items():
            if name.startswith(k): return v + name[len(k):]
    return name

def names(items, flag=None):
    items = [art(x, flag) for x in items]
    if not items: return "keinem"
    if flag == "in" and not items[0].startswith("im "): items[0] = "in " + items[0]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " und " + items[-1]

def ranked(d, mode=None):
    i = [str(y) for y in d["years"]].index(str(d["standardjahr"]))
    ref = d.get("referenz")
    v = d["values"]["real" if "real" in d["values"] and mode != "n" else "nominal"]
    rows = [(v[s["code"]][i], s["code"], s["label"]) for s in d["series"] if s["code"] != ref and v[s["code"]][i] is not None]
    return sorted(rows, key=lambda r: -r[0])

def fmt_val(d, v, unit=None, dec=None):
    return de_num(v, d["dezimal"] if dec is None else dec) + unit_txt(d["einheit"] if unit is None else unit)

def ph(m):
    parts = m.group(1).split(":"); fn = parts[0]
    if fn == "preisjahr": return str(CFG["preisjahr"])
    d = DATA[parts[1]]
    if fn == "ytd":   # Summe der Monate des laufenden Jahres (letztes Jahr mit Daten)
        s, _, _ = ytd(d, parts[2]); return ytd_fmt(s)
    if fn == "zeitraum":   # "Januar bis Oktober" aus Titel oder Messgröße (KBA-Grafiken)
        m = re.search(r"Januar bis [A-ZÄÖÜ][a-zäöü]+", d["titel"] + " " + d.get("messgroesse", ""))
        if not m: raise Err("kein Zeitraum im Titel " + d["id"])
        if len(parts) > 2 and parts[2] == "kurz": return "Jan.–" + MONK[["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"].index(m.group(0).split()[-1])]
        return m.group(0)
    if fn == "w":
        mode = parts[4] if len(parts) > 4 else None
        v, _ = val(d, parts[2], parts[3], mode)
        if mode == "a": return fmt_val(d, v, d.get("einheit_absolut"), d.get("dezimal_absolut"))
        return fmt_val(d, v)
    if fn == "z": v, _ = val(d, parts[2], parts[3]); return de_num(v, d["dezimal"])
    if fn == "j": a = arr(d, parts[2]); return period_txt(d["years"][year_idx(d, a, parts[3] if len(parts) > 3 else "L")])
    if fn in ("d", "p", "a"):
        mode = parts[5] if len(parts) > 5 else None
        v1, _ = val(d, parts[2], parts[3], mode); v2, _ = val(d, parts[2], parts[4], mode)
        if fn == "d":
            c = (v2 / v1 - 1) * 100; return ("+" if c >= 0 else "") + de_num(c, 1 if abs(c) < 10 else 0) + " %"
        if fn == "p":
            x = v2 - v1; return ("+" if x >= 0 else "") + de_num(x, 1) + " Prozentpunkte"
        x = v2 - v1; return ("+" if x >= 0 else "") + fmt_val(d, x)
    if fn == "pabs":
        v1, _ = val(d, parts[2], parts[3]); v2, _ = val(d, parts[2], parts[4]); return de_num(abs(v2 - v1), 1) + " Prozentpunkte"
    if fn == "dabs":  # Betrag der prozentualen Veraenderung, ohne Vorzeichen
        md_ = parts[5] if len(parts) > 5 else None
        v1, _ = val(d, parts[2], parts[3], md_); v2, _ = val(d, parts[2], parts[4], md_); return de_num(abs((v2 / v1 - 1) * 100), 0) + " %"
    if fn == "r":
        rows = ranked(d); c = code_of(d, parts[2])
        return str([r[1] for r in rows].index(c) + 1)
    if fn == "n": return str(len(ranked(d)))
    if fn in ("top", "bottom"):
        rows = ranked(d); n = int(parts[2]); sel = rows[:n] if fn == "top" else rows[::-1][:n]
        flags = parts[3:]; withv = "ohne" not in flags
        flag = "in" if "in" in flags else ("nom" if "nom" in flags else None)
        return names([f"{r[2]} ({fmt_val(d, r[0])})" if withv else r[2] for r in sel], flag)
    if fn in ("ueber", "unter"):
        rows = ranked(d); c = code_of(d, parts[2]); base, _ = val(d, c, "S")
        sel = [r[2] for r in rows if (r[0] > base if fn == "ueber" else r[0] < base)]
        return names(sel, parts[3] if len(parts) > 3 else None)
    if fn == "wenn":
        a, _ = val(d, parts[2], parts[4])
        try: b = float(parts[3])
        except ValueError: b, _ = val(d, parts[3], parts[4])
        t = ":".join(parts[5:]).split("|")
        return t[0] if a > b else t[1]
    if fn == "trend":
        v1, _ = val(d, parts[2], parts[3]); v2, _ = val(d, parts[2], parts[4]); t = ":".join(parts[5:]).split("|")
        return t[0] if v2 > v1 else t[1]
    if fn == "seitgr":  # erstes Jahr der letzten durchgehenden Phase, in der B groesser als A ist
        A = arr(d, parts[2]); B = arr(d, parts[3]); last = None
        for i, (x, y) in enumerate(zip(A, B)):
            if x is not None and y is not None and y <= x: last = i
        return str(d["years"][0 if last is None else last + 1])
    if fn == "seitneg":
        a = arr(d, parts[2]); last = None
        for i, v in enumerate(a):
            if v is not None and v >= 0: last = i
        return str(d["years"][last + 1])
    if fn == "summe_g":  # Summe einer Knotengruppe (Sankey), optional ohne einen Code
        grp, excl, tok = parts[2], parts[3], parts[4]
        Y = [str(y) for y in d["years"]]; i = len(Y) - 1 if tok == "L" else Y.index(str(tok))
        tot = sum(d["values"]["nominal"][s["code"]][i] or 0 for s in d["series"] if s.get("gruppe") == grp and s["code"] != excl)
        return fmt_val(d, tot)
    if fn in ("anteil", "summe"):
        tok = parts[-1]; codes = [code_of(d, c) for c in parts[2].split("+")] if fn == "anteil" else None
        Y = [str(y) for y in d["years"]]
        i = Y.index(str(tok)) if tok not in ("L", "S") else (Y.index(str(d["standardjahr"])))
        v = d["values"]["nominal"]
        tot = sum(v[s["code"]][i] or 0 for s in d["series"])
        if fn == "summe": return fmt_val(d, tot)
        part = sum(v[c][i] or 0 for c in codes)
        return de_num(part / tot * 100, 0) + " %"
    raise Err("unbekannter Platzhalter " + fn)

def ytd(d, code):
    """Summe Januar bis letzter Monat des jüngsten Jahres, dazu dieselben Monate im Vorjahr (oder None) und der letzte Monat."""
    a = d["values"]["nominal"][code_of(d, code)]; Y = d["years"]
    i = max(k for k, v in enumerate(a) if v is not None); jahr = int(Y[i]); mon = int(round((Y[i] - jahr) * 12)) + 1
    def summe(j):
        w = [v for y, v in zip(Y, a) if int(y) == j and int(round((y - j) * 12)) + 1 <= mon]
        return sum(x for x in w if x is not None) if len(w) == mon and all(x is not None for x in w) else None
    return summe(jahr), summe(jahr - 1), (jahr, mon)
def ytd_fmt(s):
    return de_num(s / 1000, 1) + " Tsd." if s >= 10000 else de_num(s, 0)
MONK = ["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez."]

def bezug_txt(prev, cur):
    """Kurzer, sichtbarer Bezug einer Veränderung: zum Vorjahr, zum Vormonat, zum Vorquartal oder ggü. Periode."""
    try:
        if is_quarter(cur): return "zum Vorquartal" if abs(cur - prev - 0.25) < 0.01 else "ggü. " + short_period(prev)
        if isinstance(cur, float) and cur != int(cur): return "zum Vormonat" if abs(cur - prev - 1 / 12) < 0.01 else "ggü. " + short_period(prev)
        if re.match(r"^\d{4}-S[12]$", str(cur)): return "ggü. " + short_period(prev).replace("Halbjahr", "Hj.")
        if int(str(cur)[:4]) - int(str(prev)[:4]) == 1: return "zum Vorjahr"
    except Exception: pass
    return "ggü. " + short_period(prev)
def dl_span(txt, bez):
    return f'<span class="dl">{E(txt)}<small> {E(bez)}</small></span>'

KD = re.compile(r"^\{(w|z):([^:{}]+):([^:{}]+):(L|S|\d{4}(?:-S[12])?)\}(.*)$")
def kdelta(wert, bezug=None):
    """Veränderung zur Vorperiode für eine Kennzahl-Kachel, mit sichtbarem Bezug (zum Vorjahr, zum Vormonat ...)."""
    m = KD.match(wert.strip())
    my = re.match(r"^\{ytd:([^:{}]+):([^:{}]+)\}$", wert.strip())
    if my:
        try:
            s, s0, _ = ytd(DATA[my.group(1)], my.group(2))
        except Exception: return ""
        if not s0: return ""
        x = (s / s0 - 1) * 100
        return dl_span((("+" if x >= 0 else "") + de_num(x, 1) + " %").replace("+−", "−"), bezug or "zum Vorjahreszeitraum")
    md2 = re.match(r"^\{d:([^:{}]+):([^:{}]+):[^:{}]+:(L|S|\d{4})(?::([nra]))?\}$", wert.strip())
    if md2:  # Veränderung seit Basisjahr: hier Veränderung der Reihe zum Vorjahr in %
        try:
            d = DATA[md2.group(1)]; a = arr(d, md2.group(2), md2.group(4)); i = year_idx(d, a, md2.group(3))
        except Exception: return ""
        j = i - 1
        while j >= 0 and a[j] is None: j -= 1
        if j < 0 or not a[j]: return ""
        x = (a[i] / a[j] - 1) * 100; txt = ("+" if x >= 0 else "") + de_num(x, 1) + " %"
        return dl_span(txt.replace("+−", "−"), bezug or bezug_txt(d["years"][j], d["years"][i]))
    ma = re.match(r"^\{anteil:([^:{}]+):([^:{}]+):(L|S)\}$", wert.strip())
    if ma:  # Anteil: Veränderung in Prozentpunkten
        d = DATA[ma.group(1)]; v = d["values"]["nominal"]; i = [str(y) for y in d["years"]].index(str(d["standardjahr"]))
        def sh(k):
            tot = sum(v[s["code"]][k] or 0 for s in d["series"]); part = sum(v[c][k] or 0 for c in ma.group(2).split("+"))
            return part / tot * 100 if tot else None
        if i < 1 or sh(i - 1) is None: return ""
        x = sh(i) - sh(i - 1); txt = ("+" if x >= 0 else "") + de_num(x, 1) + " Pp."
        return dl_span(txt.replace("+−", "−"), bezug or bezug_txt(d["years"][i - 1], d["years"][i]))
    if not m: return ""
    fn, gid, code, tok, rest = m.groups()
    try:
        d = DATA[gid]; a = arr(d, code); i = year_idx(d, a, tok)
    except Exception: return ""
    j = i - 1
    while j >= 0 and a[j] is None: j -= 1
    if j < 0 or a[i] is None: return ""
    x, u, dec = a[i] - a[j], d.get("einheit") or "", d["dezimal"]
    if u.startswith("%"):
        txt = ("+" if x >= 0 else "") + de_num(x, max(1, dec)) + " Pp."
    else:
        unit = unit_txt(u) if fn == "w" else rest
        txt = ("+" if x >= 0 else "") + de_num(x, dec) + unit
    txt = txt.replace("+−", "−")
    if re.fullmatch(r"[+−]?0(,0+)?( .*)?", txt.split(" ")[0] + " "): txt = "±" + txt.lstrip("+−")
    return dl_span(txt, bezug or bezug_txt(d["years"][j], d["years"][i]))

PROBLEMS = []
def fill(text):
    def rep(m):
        try: return ph(m)
        except Exception as e:
            PROBLEMS.append(f"{m.group(0)}: {e}"); return "[?]"
    out = re.sub(r"\{([a-z_]+(?::[^{}]*)?)\}", rep, text)
    return re.sub(r"(Mio|Tsd|Hj)\.\.", r"\1.", out)

def md(text):
    t = html.escape(fill(text.strip()), quote=False)
    t = re.sub(r"\[([^\]]+)\]\(([a-z0-9-]+\.html(?:#[a-z0-9-]+)?)\)", r'<a href="\2">\1</a>', t)   # interne Links [Text](seite.html#id)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)


# ---------------- Glossar: Erklärung an der ersten Fundstelle je Seite ----------------
GLOSSAR = [  # (Begriff, Suchmuster, Erklärung)
    ("Prozentpunkte", r"Prozentpunkte[n]?|Pp\.", "Differenz zweier Prozentwerte. Steigt eine Quote von 4 % auf 5 %, ist das ein Plus von 1 Prozentpunkt (Pp.), aber von 25 Prozent."),
    ("BIP", r"Bruttoinlandsprodukts?|BIP", "Bruttoinlandsprodukt: Wert aller Waren und Dienstleistungen, die in einem Jahr im Inland hergestellt werden, abzüglich der Vorleistungen."),
    ("preisbereinigt", r"preisbereinigt(?:e[nmrs]?)?", "Um die Preisentwicklung herausgerechnet. Die Zahl zeigt die Veränderung der Menge, nicht des Geldwerts."),
    ("real", r"(?<![\w-])real(?:e[nmrs]?)?(?![\w-])", "Um die Inflation bereinigt, ausgedrückt in Preisen eines Basisjahres. So lassen sich Geldbeträge aus verschiedenen Jahren vergleichen."),
    ("nominal", r"(?<![\w-])nominal(?:e[nmrs]?)?(?![\w-])", "In Preisen des jeweiligen Jahres, ohne Bereinigung um die Inflation."),
    ("HVPI", r"HVPI|Harmonisierte[nr]? Verbraucherpreisindex", "Harmonisierter Verbraucherpreisindex: EU-weit einheitlich berechneter Preisindex. Er weicht leicht vom nationalen Verbraucherpreisindex (VPI) ab, vor allem beim selbst genutzten Wohneigentum."),
    ("Inflationsrate", r"Inflationsrate", "Veränderung des Preisniveaus gegenüber dem Vorjahreszeitraum in Prozent."),
    ("saisonbereinigt", r"saisonbereinigt(?:e[nmrs]?)?", "Um regelmäßige Schwankungen im Jahresverlauf bereinigt, etwa Winterarbeitslosigkeit oder Ferienzeiten. So lassen sich aufeinanderfolgende Monate vergleichen."),
    ("ILO-Konzept", r"ILO-Konzept|Erwerbslosenquote", "Erwerbslos ist nach Definition der Internationalen Arbeitsorganisation (ILO), wer keine Arbeit hat, aktiv sucht und sofort verfügbar ist. Die Quote liegt deshalb unter der Arbeitslosenquote der Bundesagentur für Arbeit."),
    ("Erwerbstätigenquote", r"Erwerbstätigenquote", "Anteil der Erwerbstätigen an der Bevölkerung einer Altersgruppe, meist 20 bis 64 Jahre."),
    ("Kaufkraftstandards", r"Kaufkraftstandards?|KKS", "Kunstwährung von Eurostat, die Preisunterschiede zwischen Ländern ausgleicht. 115 heißt: 15 % über dem EU-Durchschnitt (EU-27 = 100)."),
    ("EU-27", r"EU-27", "Die 27 Mitgliedstaaten der Europäischen Union seit dem Austritt des Vereinigten Königreichs 2020, auch für frühere Jahre in dieser Abgrenzung."),
    ("Median", r"Median(?:s|einkommen)?", "Der mittlere Wert: Die Hälfte liegt darüber, die Hälfte darunter. Anders als der Durchschnitt verschieben ihn einzelne sehr hohe Werte nicht."),
    ("Armutsgefährdung", r"[Aa]rmutsgefährde(?:t|te[nr]?|ungsquote)", "Armutsgefährdet ist, wessen Einkommen unter 60 % des mittleren Einkommens (Median) liegt, gewichtet nach Haushaltsgröße. Die Quote misst relative Armut, nicht Bedürftigkeit."),
    ("Altenquotient", r"Altenquotient(?:en)?", "Menschen ab 65 Jahren je 100 Menschen im Alter von 15 bis 64 Jahren."),
    ("Schuldenquote", r"Schuldenquote", "Bruttoschulden des Staates (Bund, Länder, Gemeinden, Sozialversicherung) in Prozent des BIP, abgegrenzt nach dem Maastricht-Vertrag."),
    ("Index", r"Index (?=\d{4} = 100)|Index \(\d{4} = 100\)", "Ein Index setzt den Wert eines Basisjahres auf 100. 110 heißt: 10 % mehr als im Basisjahr."),
    ("Einlagensatz", r"Einlagensatz", "Zins, den Banken für Guthaben bei der Europäischen Zentralbank erhalten. Er ist derzeit der maßgebliche Leitzins der EZB."),
    ("Euribor", r"Euribor", "Zins, zu dem sich Banken im Euroraum untereinander Geld leihen, hier für drei oder zwölf Monate. Er ist Basis vieler variabler Kredite."),
    ("unbereinigt", r"unbereinigte[nr]?", "Der unbereinigte Verdienstabstand vergleicht die Durchschnittsverdienste aller Frauen und Männer, ohne Unterschiede bei Beruf, Branche oder Arbeitszeit herauszurechnen."),
]
GL_RX = [(k, re.compile(r"(?<![\w>])(" + p + r")"), x) for k, p, x in GLOSSAR]
GL_SEEN = set()
def glossar(h):
    """Markiert die erste Fundstelle eines Begriffs je Seite (Tooltip per Hover und Fokus). Nur in Textteilen, nicht in Tags oder Links."""
    teile = re.split(r"(<a\b[^>]*>.*?</a>|<[^>]+>)", h)
    for n, t in enumerate(teile):
        if not t or t.startswith("<"): continue
        for k, rx, x in GL_RX:
            if k in GL_SEEN: continue
            m = rx.search(t)
            if not m: continue
            GL_SEEN.add(k)
            t = t[:m.start()] + f'<span class="gl" tabindex="0">{m.group(1)}<span class="gt" role="tooltip">{E(x)}</span></span>' + t[m.end():]
            teile[n] = t
            break
        # weitere Begriffe im selben Textteil: erneut prüfen (höchstens fünf je Absatz)
    out = "".join(teile)
    return out
def glossar_p(h):
    for _ in range(5):
        neu = glossar(h)
        if neu == h: break
        h = neu
    return h

# ---------------- HTML ----------------
def fdate(iso):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    if m: return f"{m.group(3)}.{m.group(2)}.{m.group(1)}"
    return iso or "–"


# Themen-Symbole (eigene Strichzeichnungen, 24x24) und Akzentfarbe je Thema
ICONS = {
    "zinsen": ("--t-teal", '<circle cx="7.5" cy="7.5" r="2.5"/><circle cx="16.5" cy="16.5" r="2.5"/><path d="M18.5 5.5l-13 13"/>'),
    "digitalisierung": ("--s1", '<rect x="3" y="4.5" width="18" height="12" rx="1.5"/><path d="M8.5 20h7M12 16.5V20"/><path d="M8 11.5l2-2 2 2 2-2 2 2"/>'),
    "forschung": ("--t-olive", '<path d="M9.5 3.5h5M10.5 3.5v6L5 18.5a1.3 1.3 0 0 0 1.1 2h11.8a1.3 1.3 0 0 0 1.1-2l-5.5-9v-6"/><path d="M7.5 14.5h9"/>'),
    "umwelt": ("--s6", '<path d="M5 19c0-8 5-13.5 14.5-14.5C19 13.5 13.5 19 5 19z"/><path d="M5 19c3-4 6-6.5 9.5-8.5"/>'),
    "gleichstellung": ("--s5", '<circle cx="8" cy="8.5" r="3.5"/><path d="M8 12v8M5.5 17h5"/><circle cx="16.5" cy="13" r="3.5"/><path d="M19 10.5l2.5-2.5M18.5 8h3v3"/>'),
    "wirtschaft": ("--t-brown", '<path d="M4 20V10M9.3 20V6M14.6 20v-7M20 20V4"/><path d="M3 20h18"/>'),
    "soziales": ("--s6", '<path d="M3 12.5a9 9 0 0 1 18 0z"/><path d="M12 12.5v5.5a2 2 0 0 1-4 0"/><path d="M12 3.5v-1"/>'),
    "rente": ("--t-plum", '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.2 2"/>'),
    "gesundheit": ("--s8", '<path d="M12 20s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7.3 4.3 4.3 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z"/><path d="M8.5 12h2l1-2 1.5 4 1-2h1.5"/>'),
    "bildung": ("--s7", '<path d="M2.5 9 12 4.5 21.5 9 12 13.5z"/><path d="M6.5 11v4.5c1.5 1.6 3.4 2.5 5.5 2.5s4-.9 5.5-2.5V11"/><path d="M21.5 9v5"/>'),
    "mobilitaet": ("--t-cyan", '<path d="M5 16.5V12l1.8-4.6A1.5 1.5 0 0 1 8.2 6.5h7.6a1.5 1.5 0 0 1 1.4.9L19 12v4.5"/><path d="M4 12h16v4.5H4z"/><circle cx="7.5" cy="18.5" r="1.5"/><circle cx="16.5" cy="18.5" r="1.5"/>'),
    "bevoelkerung": ("--s1", '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><circle cx="17" cy="9" r="2.6"/><path d="M16.5 14.2c2.6.4 4.5 2.7 4.5 5.8"/>'),
    "wohnen": ("--s2", '<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 9.8V20h13V9.8"/><path d="M10 20v-5.5h4V20"/>'),
    "arbeit-und-einkommen": ("--s3", '<rect x="3" y="7.5" width="18" height="12" rx="2"/><path d="M9 7.5V5.6c0-.9.7-1.6 1.6-1.6h2.8c.9 0 1.6.7 1.6 1.6v1.9"/><path d="M3 12.5h18"/><path d="M11 12.5v1.8h2v-1.8"/>'),
    "staatsfinanzen": ("--s7", '<path d="M3 9.5 12 4l9 5.5z"/><path d="M4 20h16"/><path d="M6 11.5v6M10 11.5v6M14 11.5v6M18 11.5v6"/>'),
    "energie-und-klima": ("--s4", '<path d="M13.5 3 5.5 13.5h6L10.5 21l8-10.5h-6z"/>'),
    "kriminalitaet": ("--t-slate", '<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.2 7.5 9.5 4.4-1.3 7.5-4.9 7.5-9.5V6z"/><path d="M9 12l2.2 2.2L15.5 10"/>'),
    "preise": ("--s5", '<path d="M3.5 12.2V4.5a1 1 0 0 1 1-1h7.7l8.3 8.3a1.5 1.5 0 0 1 0 2.1l-6.6 6.6a1.5 1.5 0 0 1-2.1 0z"/><circle cx="8" cy="8" r="1.6"/>'),
    "armut": ("--s6", '<path d="M12 4v16M8 20h8M5 7h14"/><path d="M5 7 2.5 13a2.5 2.5 0 0 0 5 0z"/><path d="M19 7l-2.5 6a2.5 2.5 0 0 0 5 0z"/>'),
    "migration": ("--t-teal", '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.4 2.4 3.6 5.2 3.6 8.5s-1.2 6.1-3.6 8.5c-2.4-2.4-3.6-5.2-3.6-8.5s1.2-6.1 3.6-8.5z"/>'),
}
def icon(slug, size=24, cls="ticon"):
    col, paths = ICONS.get(slug, ("--s1", ""))
    return (f'<span class="{cls}" style="--tc:var({col})" aria-hidden="true"><svg viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" '
            f'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{paths}</svg></span>')

TODAY = datetime.date.today().strftime("%d.%m.%Y")
E = lambda s: html.escape(str(s))

import hashlib
VER = {f: hashlib.md5(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", f), "rb").read()).hexdigest()[:8] for f in ("style.css", "charts.js")}   # Cache-Schutz: neue Datei, neuer Link
BRAND = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "logo-brand.html"), encoding="utf-8").read().strip()

def page(title, body, active=None, desc="", datei=None):
    nav = "".join(f'<a href="{t["slug"]}.html"{" aria-current=page" if active == t["slug"] else ""}>{icon(t["slug"], 16, "nicon")}{E(t.get("kurztitel", t["titel"]))}</a>' for t in TOPICS)
    nav += f'<a href="{"" if datei == "index" else "index.html"}#neueste">Neueste</a>'
    nav += f'<a href="alle-grafiken.html"{" aria-current=page" if active == "alle" else ""}>Alle Grafiken</a>'
    nav += f'<a href="ueber.html"{" aria-current=page" if active == "ueber" else ""}>Über</a>'
    cur = next((t for t in TOPICS if t["slug"] == active), None)
    grid = "".join(f'<a href="{t["slug"]}.html"{" aria-current=page" if active == t["slug"] else ""}>{icon(t["slug"], 18, "nicon")}{E(t.get("kurztitel", t["titel"]))}</a>' for t in TOPICS)
    lab = f'{icon(cur["slug"], 16, "nicon")}{E(cur.get("kurztitel", cur["titel"]))}' if cur else "Themen"
    menu = (f'<div class="menu"><details class="tdrop"><summary{" class=on" if cur else ""}>{lab}<svg class="caret" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M3 4.5 6 7.5 9 4.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></summary>'
            f'<div class="tgrid" role="menu" aria-label="Themen">{grid}</div></details>'
            f'<a href="{"" if active is None and datei == "index" else "index.html"}#neueste">Neueste</a>'
            f'<a href="alle-grafiken.html"{" aria-current=page" if active == "alle" else ""}>Alle Grafiken</a>'
            f'<a href="ueber.html"{" aria-current=page" if active == "ueber" else ""}>Über</a></div>')
    voll = f"{CFG['name']} – {CFG.get('zusatz', 'Deutschland in Zahlen')}" if title is None else f"{title} · {CFG['name']}"
    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(voll)}</title><meta name="description" content="{E(desc)}">
{og_meta(voll, desc, datei)}
<link rel="icon" type="image/svg+xml" href="assets/favicon.svg"><link rel="stylesheet" href="assets/style.css?v={VER['style.css']}"></head>
<body{' class="start"' if datei == "index" else ''}>
<a class="skip" href="#inhalt">Zum Inhalt springen</a>
<header class="top"><div class="top-in">
{BRAND}
{menu}
<div class="suche" role="search"><input type="search" id="suche" placeholder="Grafik suchen" aria-label="Grafiken durchsuchen" autocomplete="off" aria-controls="suche-liste" aria-expanded="false"><ul id="suche-liste" class="suche-liste" role="listbox" hidden></ul></div>
<nav class="nav" aria-label="Themen">{nav}</nav>
<div class="theme" role="group" aria-label="Farbschema"><button data-theme-set="auto" aria-pressed="true">Auto</button><button data-theme-set="light" aria-pressed="false">Hell</button><button data-theme-set="dark" aria-pressed="false">Dunkel</button></div>
</div></header>
<main id="inhalt" tabindex="-1">{body}</main>
<footer class="site"><div>{E(CFG['name'])} · Unabhängige Sammlung öffentlicher Statistik · Daten: {E(DATANAMES())} · Stand der Seite: {TODAY} · <a href="ueber.html">Methodik und Quellen</a> · <a href="impressum.html">Impressum</a> · <a href="datenschutz.html">Datenschutz</a></div></footer>
<script src="assets/charts.js?v={VER['charts.js']}"></script>
{jump_js()}
{such_js()}
<script src="assets/suche-index.js?v={SUCHVER}" defer></script>
{zaehl_js()}
<script>(function(){{var h=document.querySelector(".top"),r=document.documentElement;function hh(){{if(h)r.style.setProperty("--hh",h.offsetHeight+"px");}}function sc(){{var on=window.scrollY>80;if(on!==document.body.classList.contains("scrolled")){{document.body.classList.toggle("scrolled",on);hh();}}}}hh();window.addEventListener("resize",hh);window.addEventListener("scroll",sc,{{passive:true}});}})();</script>
<script>(function(){{var n=document.querySelector(".nav"),a=n&&n.querySelector("[aria-current]");if(a&&n.scrollWidth>n.clientWidth)n.scrollLeft=a.offsetLeft-n.offsetLeft-n.clientWidth/2+a.offsetWidth/2;var d=document.querySelector(".tdrop");if(d){{document.addEventListener("click",function(e){{if(!d.contains(e.target))d.open=false;}});document.addEventListener("keydown",function(e){{if(e.key==="Escape")d.open=false;}});}}}})();</script>
</body></html>"""

SITE = "https://" + CFG.get("domain", "faktenstand.de")
OG = set()
def og_meta(voll, desc, datei):
    img = f"{SITE}/assets/og/{datei if datei in OG else 'index'}.png"
    url = f"{SITE}/{'' if datei in (None, 'index') else datei + '.html'}"
    return (f'<meta property="og:type" content="website"><meta property="og:site_name" content="{E(CFG["name"])}">'
            f'<meta property="og:title" content="{E(voll)}"><meta property="og:description" content="{E(desc)}">'
            f'<meta property="og:url" content="{E(url)}"><meta property="og:image" content="{E(img)}">'
            f'<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:locale" content="de_DE">'
            f'<meta name="twitter:card" content="summary_large_image"><link rel="canonical" href="{E(url)}">')

def strip_html(h):
    return html.unescape(re.sub(r"<[^>]+>", "", h))

def such_index():
    """Zeilen: [Titel, Grafiktitel, Stichworte, Messgröße/Thema/Kapitel, Text, Ziel, Beschriftung, Themenseite?]"""
    out = []
    sg = STICH.get("grafiken") or {}; stm = STICH.get("themen") or {}
    for t in TOPICS:
        kaps = " ".join(dict.fromkeys(a.get("kapitel") for a in t["abschnitte"] if a.get("kapitel") and a["grafik"] not in WEITERE))
        out.append([t["titel"], t.get("kurztitel", ""), stm.get(t["slug"], ""), kaps, strip_html(md(t.get("kurz", ""))), f'{t["slug"]}.html', "Themenseite", 1])
        for a in t["abschnitte"]:
            d = DATA.get(a["grafik"]) or {}
            kap = "Weitere Grafiken" if a["grafik"] in WEITERE else (a.get("kapitel") or "")
            text = " ".join(strip_html(md(p)) for p in a["text"].strip().split("\n\n"))
            out.append([a["titel"], d.get("titel", ""), sg.get(a["grafik"], ""), " ".join([d.get("messgroesse", ""), t["titel"], kap]), text,
                        f'{t["slug"]}.html#{a["grafik"]}', t["titel"] + (" · " + kap if kap else ""), 0])
    return out

SUCHVER = "0"
def write_suche():
    global SUCHVER
    js = "window.SUCHE=" + json.dumps(such_index(), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n"
    SUCHVER = hashlib.md5(js.encode("utf-8")).hexdigest()[:8]
    open(os.path.join(DIST, "assets", "suche-index.js"), "w", encoding="utf-8").write(js)

def check_config():
    ids = {a["grafik"] for t in TOPICS for a in t["abschnitte"]}
    sg = set((STICH.get("grafiken") or {}).keys())
    for k in sorted(sg - ids): print("Stichworte für unbekannte Grafik:", k)
    miss = sorted(ids - sg)
    if miss: print("Ohne Stichworte:", len(miss), ", ".join(miss))
    for k in sorted((WEITERE | LEIT) - ids): print("Unbekannte Grafik in config.yaml:", k)
    # Kacheln: Zahlen ohne eigene Einheit brauchen eine Einheit (Feld einheit oder Einheit im Label)
    fehl = []
    for t in TOPICS:
        for k in t.get("kacheln", []):
            w = k["wert"].strip()
            if re.match(r"^\{z:[^{}]+\}$", w) and not k.get("einheit") and " je " not in " " + k["label"]:
                fehl.append(f"{t['slug']}: {k['label']}")
    if fehl: raise SystemExit("Kachel ohne Einheit (Feld einheit ergänzen): " + "; ".join(fehl))

_SUCH = None
def such_js():
    global _SUCH
    if _SUCH is None:
        _SUCH = r"""<script>(function(){
function n(s){return ' '+String(s).toLowerCase().replace(/ä/g,'ae').replace(/ö/g,'oe').replace(/ü/g,'ue').replace(/ß/g,'ss').replace(/[^a-z0-9]+/g,' ');}
function esc(s){return String(s).replace(/[&<>]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;'}[c];});}
var I=null,N=null,MAIL=__MAIL__;
function load(){if(I)return true;if(!window.SUCHE)return false;I=window.SUCHE;N=I.map(function(e){return{T:n(e[0]),G:n(e[1]),S:n(e[2]),M:n(e[3]),X:n(e[4])};});return true;}
function vars(w){var v=[w];if(w.length>=6){var s=w.replace(/(en|er|e|n|s)$/,'');if(s.length>=4&&s!==w)v.push(s);}return v;}
function pts(f,x,a,b){if(f.indexOf(' '+x)>=0)return a;if(f.indexOf(x)>=0)return b;return 0;}
function score(f,e,ws){var sc=0;for(var i=0;i<ws.length;i++){var best=0;vars(ws[i]).forEach(function(x){best=Math.max(best,pts(f.T,x,10,7),pts(f.G,x,9,6),pts(f.S,x,8,5),pts(f.M,x,3,3),pts(f.X,x,1,1));});if(!best)return 0;sc+=best;}return sc+(e[7]?2:0);}
function find(q){if(!load())return[];var ws=n(q).trim().split(/\s+/).filter(function(w){return w.length>1;});if(!ws.length)return[];var r=[];for(var i=0;i<I.length;i++){var s=score(N[i],I[i],ws);if(s)r.push([s,i]);}r.sort(function(a,b){return b[0]-a[0]||a[1]-b[1];});return r.slice(0,8).map(function(x){return x[1];});}
[].forEach.call(document.querySelectorAll('.suche'),function(box){var q=box.querySelector('input'),L=box.querySelector('ul'),cur=-1,hits=[],P=L.id+'-';
function show(){var raw=q.value.trim();hits=find(raw);cur=-1;
L.innerHTML=hits.length?hits.map(function(i,k){var e=I[i];return '<li role="option" id="'+P+k+'"><a href="'+e[5]+'"><b>'+esc(e[0])+'</b><span>'+esc(e[6])+'</span></a></li>';}).join(''):(raw.length>1?'<li class="leer">Keine Grafik gefunden. <a href="alle-grafiken.html">Alle Grafiken ansehen</a> oder <a href="mailto:' + MAIL + '?subject='+encodeURIComponent('Themenvorschlag: '+raw)+'">Thema vorschlagen</a></li>':'');
L.hidden=raw.length<2;q.setAttribute('aria-expanded',raw.length<2?'false':'true');}
function mark(){[].forEach.call(L.children,function(li,k){li.classList.toggle('on',k===cur);});if(cur>=0)q.setAttribute('aria-activedescendant',P+cur);else q.removeAttribute('aria-activedescendant');}
q.addEventListener('input',show);
q.addEventListener('keydown',function(e){if(e.key==='ArrowDown'&&hits.length){cur=Math.min(cur+1,hits.length-1);mark();e.preventDefault();}
else if(e.key==='ArrowUp'&&hits.length){cur=Math.max(cur-1,0);mark();e.preventDefault();}
else if(e.key==='Enter'&&hits.length){location.href=I[hits[cur<0?0:cur]][5];e.preventDefault();}
else if(e.key==='Escape'){q.value='';show();}});
document.addEventListener('click',function(e){if(!box.contains(e.target)){L.hidden=true;q.setAttribute('aria-expanded','false');}});
});})();</script>"""
    return _SUCH.replace("__MAIL__", json.dumps(CFG["impressum"]["email"]))

def zaehl_js():
    if not ZAEHLUNG: return ""
    return (f'<script data-goatcounter="https://{E(ZAEHLUNG)}.goatcounter.com/count" data-goatcounter-settings=\'{{"allow_local":false}}\' async src="https://gc.zgo.at/count.js"></script>')

def og_bilder():
    """Vorschaubilder 1200x630 für geteilte Links (assets/og/<seite>.png). Braucht Pillow; fehlt es, bleibt es bei den Meta-Angaben ohne Bild."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("Pillow fehlt, keine Vorschaubilder"); return
    def font(b, size):
        for f in (["LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"] if b else ["LiberationSans-Regular.ttf", "DejaVuSans.ttf", "arial.ttf"]):
            for d in ("/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts", "/Library/Fonts"):
                if os.path.exists(os.path.join(d, f)): return ImageFont.truetype(os.path.join(d, f), size)
        return ImageFont.load_default()
    out = os.path.join(DIST, "assets", "og"); os.makedirs(out, exist_ok=True)
    INK, MUTED, GOLD, RED, ANTH, BG, CARD, LINE = (240, 239, 236), (153, 152, 143), (255, 206, 0), (221, 0, 0), (85, 84, 79), (18, 18, 17), (26, 26, 25), (46, 46, 44)   # Dunkelmodus der Seite, Logo in Schwarz-Rot-Gold (Schwarz als Anthrazit)
    def strip(h): return html.unescape(re.sub(r"<[^>]+>", "", h)).strip()
    def zeichne(datei, ueber, titel, zeilen):
        im = Image.new("RGB", (1200, 630), BG); dr = ImageDraw.Draw(im)
        lg = Image.open(os.path.join(ROOT, "assets", "og-logo.png")).convert("RGBA"); lw = 470; lg = lg.resize((lw, round(lg.height * lw / lg.width)), Image.LANCZOS)
        im.paste(lg, (70, 62), lg)
        df = font(False, 24); dom = CFG.get("domain", ""); dr.text((1130 - dr.textlength(dom, font=df), 70), dom, font=df, fill=MUTED)
        for k, col in enumerate((ANTH, RED, GOLD)): dr.rectangle([0, 606 + k * 8, 1200, 613 + k * 8], fill=col)   # Streifen unten in den Farben des Logos
        y = 190
        if ueber:
            dr.text((70, y), ueber.upper(), font=font(True, 22), fill=GOLD); y += 38
        f = font(True, 58 if len(titel) < 30 else 48)
        words, line, lines = titel.split(), "", []
        for w in words:
            t = (line + " " + w).strip()
            if dr.textlength(t, font=f) > 1060: lines.append(line); line = w
            else: line = t
        lines.append(line)
        for l in lines[:2]:
            dr.text((70, y), l, font=f, fill=INK); y += int(f.size * 1.18)
        y = max(y + 26, 380)
        n = len(zeilen[:3])
        if n:
            w = (1060 - (n - 1) * 24) // n
            for k, (lab, wert) in enumerate(zeilen[:3]):
                x = 70 + k * (w + 24)
                dr.rounded_rectangle([x, y, x + w, y + 150], radius=14, outline=LINE, width=2, fill=CARD)
                dr.rectangle([x, y, x + w, y + 5], fill=GOLD)
                lf = font(False, 22)
                if dr.textlength(lab, font=lf) > w - 44:
                    while dr.textlength(lab + "…", font=lf) > w - 44: lab = lab[:-1]
                    lab = lab.rstrip() + "…"
                dr.text((x + 22, y + 26), lab, font=lf, fill=MUTED)
                vf = font(True, 40)
                while dr.textlength(wert, font=vf) > w - 40 and vf.size > 22: vf = font(True, vf.size - 2)
                dr.text((x + 22, y + 70), wert, font=vf, fill=INK)
        im.save(os.path.join(out, datei + ".png"), optimize=True); OG.add(datei)
    kern = [(lab, strip(md(w)).replace(" des BIP", "")) for lab, w, j, slug, gid in KERN][:3]
    zeichne("index", "", CFG.get("untertitel", "Zahlen zu Deutschland"), kern)
    zeichne("alle-grafiken", "Übersicht", "Alle Grafiken nach Themen", [])
    for t in TOPICS:
        z = [(k.get("kurz") or k["label"], strip(md(k["wert"]))) for k in t.get("kacheln", [])]
        zeichne(t["slug"], "Thema", t["titel"], z)

def DATANAMES():
    ns = []
    for d in DATA.values():
        for x in d.get("quelle", []):
            for part in (x.get("name") or "Eurostat").split(";"):
                part = part.strip()
                for n in QUELLE_NORM.get(part, [part]):
                    if n.startswith("Prognosen von"): n = "Sachverständigenrat, Gemeinschaftsdiagnose, IWF"
                    if n not in ns: ns.append(n)
    ns.sort(key=lambda n: (n != "Eurostat", n))
    return ", ".join(ns)

def alter_badge(d):
    """Markiert Grafiken, deren neuester Wert zwei oder mehr Jahre zurückliegt."""
    last = None
    for a in d["values"]["nominal"].values():
        for y, x in zip(d["years"], a):
            if x is not None:
                try: yy = int(str(y)[:4])
                except ValueError: continue
                last = yy if last is None else max(last, yy)
    if d.get("typ") == "linien" and str(d.get("id", "")).endswith("prognose"): return ""
    if d.get("jahresvergleich") or str(d.get("id", "")) in ("wi-prognosen", "bev-inkar-prognose"): return ""
    if d.get("geo") and d.get("standardjahr"): last = int(str(d["standardjahr"])[:4])
    if last is None or last > datetime.date.today().year - 2: return ""
    return (f' <span class="badge alt" title="Die Quelle liefert noch keine neueren Werte. Neuere Zahlen anderer Stellen stehen, soweit vorhanden, im Text oder unter Quellen und Erläuterungen.">'
            f'Daten bis {last}</span>')

def kurzfassung(d):
    """Text mit den Kernwerten für Screenreader und Suchmaschinen."""
    try:
        if d.get("typ") == "sankey":
            return f"Flussdiagramm: {d['titel']}. Die Werte stehen in der Ansicht Tabelle."
        v = d["values"]["nominal"]; codes = [s["code"] for s in d["series"]]
        lab = {s["code"]: s["label"] for s in d["series"]}
        ys = d["years"]
        def letzter(c):
            for i in range(len(ys) - 1, -1, -1):
                if v[c][i] is not None: return i
            return None
        teile = [f"Grafik: {d['titel']}. {d['messgroesse']}, {d['einheit']}."]
        if d.get("typ") == "balken":
            i = [str(y) for y in ys].index(str(d["standardjahr"]))
            rows = sorted([(v[c][i], c) for c in codes if v[c][i] is not None], key=lambda r: -r[0])
            if rows:
                teile.append(f"{period_txt(ys[i])}: höchster Wert {lab[rows[0][1]]} mit {fmt_val(d, rows[0][0])}, niedrigster {lab[rows[-1][1]]} mit {fmt_val(d, rows[-1][0])}.")
                if "DE" in codes and v["DE"][i] is not None:
                    pl = [c for _, c in rows].index("DE") + 1
                    teile.append(f"Deutschland: {fmt_val(d, v['DE'][i])}, Platz {pl} von {len(rows)}.")
            return " ".join(teile)
        if d.get("jahresvergleich"):
            MON = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
            for c in codes[:2] + ([d["referenz"]] if d.get("referenz") in codes else []):
                i = letzter(c)
                if i is not None: teile.append(f"{lab[c]}, {MON[int(ys[i]) - 1]}: {fmt_val(d, v[c][i])}.")
            return " ".join(teile)
        haupt = ["DE"] if "DE" in codes else [c for c in codes if c != d.get("referenz")][:4]
        if d.get("referenz") in codes: haupt.append(d["referenz"])
        for c in haupt:
            i = letzter(c)
            if i is None: continue
            t = f"{lab[c]} {period_txt(ys[i])}: {fmt_val(d, v[c][i])}"
            j = next((k for k in range(i - 1, -1, -1) if v[c][k] is not None), None)
            if j is not None: t += f", davor ({period_txt(ys[j])}) {fmt_val(d, v[c][j])}"
            teile.append(t + ".")
        return " ".join(teile)
    except Exception:
        return f"Grafik: {d.get('titel', '')}."

def kurz_sr(d):
    return re.sub(r"(Mio|Tsd|Mrd)\.\.", r"\1.", kurzfassung(d))

def melde_link(d):
    from urllib.parse import quote
    subj = f"Hinweis zur Grafik: {d['titel']} ({d['id']})"
    body = f"Grafik: {d['titel']}\nLink: {SITE}/#{d['id']}\nStand der Seite: {TODAY}\n\nMein Hinweis:\n"
    return E(f"mailto:{CFG['impressum']['email']}?subject={quote(subj)}&body={quote(body)}")

def card(d, dup=False):
    q = d["quelle"]
    def srcl(x):
        lab = E(x.get("name") or "Eurostat") + (", " + E(x["dataset"]) if x.get("dataset") else "")
        return f'<a href="{E(x["url"])}" target="_blank" rel="noopener">{lab}</a>' if x.get("url") else lab
    src = "; ".join(srcl(x) for x in q)
    q0 = [x for x in q if not x.get("ergaenzung")] or q
    stand = max((fdate(x["aktualisiert"]) if "T" in str(x["aktualisiert"]) else str(x["aktualisiert"])) for x in q0) if q0 else "–"
    notes = [f"<li><strong>Messgröße:</strong> {E(d['messgroesse'])}.</li>"]
    for x in q:
        if x.get("ergaenzung"):
            notes.append(f"<li><strong>Ergänzung:</strong> Die mit einem offenen Kreis markierten Punkte stammen aus {E(x.get('name') or '')} ({E(x['titel'])}), Stand {E(x.get('aktualisiert') or '–')}. Sobald Eurostat das Jahr liefert, gilt der Eurostat-Wert.{(' ' + E(x['hinweis'])) if x.get('hinweis') else ''}</li>")
        elif (x.get("name") or "Eurostat") == "Eurostat":
            notes.append(f"<li><strong>Datensatz:</strong> {E(x['titel'])} ({E(x['dataset'])}), letzte Aktualisierung bei Eurostat {fdate(x['aktualisiert'])}.</li>")
        else:
            notes.append(f"<li><strong>Quelle:</strong> {E(x['titel'])}{', ' + E(x['dataset']) if x.get('dataset') else ''}, Stand {E(x.get('aktualisiert') or '–')}.</li>")
    if "real" in d["values"]:
        if (d.get("geld") or {}).get("basisjahr"):
            notes.append("<li><strong>Real:</strong> Index geteilt durch den Harmonisierten Verbraucherpreisindex (HVPI) des jeweiligen Gebiets, Basisjahr wie der Index.</li>")
        else:
            notes.append(f"<li><strong>Real:</strong> nominale Werte umgerechnet in Preise von {d['preisjahr']} mit dem Harmonisierten Verbraucherpreisindex (HVPI) des jeweiligen Landes; für Bundesländer mit dem HVPI Deutschlands.</li>")
    for hnt in d.get("hinweise", []) or []: notes.append(f"<li>{E(hnt)}</li>")
    if d.get("monatlich") in DATA:
        mdat = DATA[d["monatlich"]]
        d = dict(d); d["mon"] = {k: mdat[k] for k in ("id", "titel", "messgroesse", "einheit", "dezimal", "years", "values", "series", "standardjahr", "periode", "referenz", "referenzlinien", "veraenderung", "achse_null") if k in mdat}
        if mdat.get("quelle") and mdat["quelle"][0].get("dataset") not in [x.get("dataset") for x in q]:
            src += "; " + ("Quartale" if mdat.get("periode") == "quartal" else "Monate") + ": " + "; ".join(srcl(x) for x in mdat["quelle"])
        mq = [x for x in mdat.get("quelle", []) if x.get("aktualisiert")]
        if mq:
            ms = max((fdate(x["aktualisiert"]) if "T" in str(x["aktualisiert"]) else str(x["aktualisiert"])) for x in mq)
            if ms not in stand: stand = ("Jahre " + stand + ", " + ("Quartale " if mdat.get("periode") == "quartal" else "Monate ") + ms)
    if d.get("rangliste") in DATA:
        r = DATA[d["rangliste"]]
        d = dict(d); d["rang"] = {k: r[k] for k in ("id", "titel", "messgroesse", "einheit", "dezimal", "years", "values", "series", "standardjahr", "periode", "referenz", "sortierung", "farben", "legende") if k in r}
        if r.get("quelle") and r["quelle"][0].get("dataset") not in [x.get("dataset") for x in q]:
            src += "; Rangliste: " + "; ".join(srcl(x) for x in r["quelle"])
    blob = json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"""<section class="card" id="{E(d['id'])}" data-chart>
<h3{' class="dup"' if dup else ''}>{E(d['titel'])}{'' if dup else alter_badge(d)}</h3><p class="sub"></p>{('<p class="vorbehalt"><strong>Vorbehalt:</strong> ' + E(d['vorbehalt']) + '</p>') if d.get('vorbehalt') else ''}
<p class="sr-only">{E(kurz_sr(d))}</p>
<div class="controls"></div><div class="chips-box"></div><p class="hint-box hint"></p>
<div class="chart"></div><div class="legend"></div>
{('<p class="nicht-sagt"><strong>Was die Zahl nicht sagt:</strong> ' + E(d['nicht_sagt']) + '</p>') if d.get('nicht_sagt') else ''}
<div class="foot"><div class="foot-row"><span>Quelle: {src} · Datenstand: {stand}</span>
<span><a class="link melden" href="{melde_link(d)}">Fehler melden</a> · <button class="link dl-png" type="button">PNG</button> · <button class="link dl-csv" type="button">CSV</button> · <button class="link copy-link" type="button">Link zu dieser Ansicht</button><span class="copied"></span></span></div>
<details><summary>Quellen &amp; Erläuterungen</summary><ul>{''.join(notes)}</ul></details></div>
<script type="application/json">{blob}</script>
</section>"""

def norm_t(s): return re.sub(r"[^a-zäöüß0-9]", "", str(s).lower())

def kper(wert):
    """Periode zu einem Kennzahl-Platzhalter für die Kacheln der Startseite."""
    w = wert.strip()
    try:
        m = re.match(r"^\{(?:w|z):([^:{}]+):([^:{}]+):([^:{}]+)\}", w)
        if m:
            d = DATA[m.group(1)]; a = arr(d, m.group(2)); return short_period(d["years"][year_idx(d, a, m.group(3))])
        m = re.match(r"^\{(?:d|dabs):([^:{}]+):([^:{}]+):([^:{}]+):([^:{}]+)", w)
        if m:
            d = DATA[m.group(1)]; a = arr(d, m.group(2)); return short_period(d["years"][year_idx(d, a, m.group(4))])
        m = re.match(r"^\{anteil:([^:{}]+):([^:{}]+):([^:{}]+)\}", w)
        if m: return short_period(DATA[m.group(1)]["standardjahr"])
        m = re.match(r"^\{ytd:([^:{}]+):([^:{}]+)\}", w)
        if m:
            _, _, (j, mo) = ytd(DATA[m.group(1)], m.group(2)); return f"Jan.–{MONK[mo - 1]} {j}" if mo > 1 else f"Jan. {j}"
    except Exception:
        return ""
    return ""

def fold_value(d):
    """Aktueller Wert für die Zeile einer eingeklappten Grafik (Deutschland, sonst eine eindeutige Reihe)."""
    try:
        if d.get("typ") in ("sankey", "flaeche"): return ""
        codes = [x["code"] for x in d["series"]]; ref = d.get("referenz")
        if "DE" in codes: code = "DE"
        else:
            cand = [c for c in codes if c != ref]
            if len(cand) != 1: return ""
            code = cand[0]
        v, y = val(d, code, "S" if d.get("typ") == "balken" else "L")
        lab = "" if code == "DE" else next(x["label"] for x in d["series"] if x["code"] == code) + " "
        return f"{lab}{fmt_val(d, v)} ({short_period(y)})"
    except Exception:
        return ""

SECS = {}
def group_html(a, num, offen):
    """Reiter-Gruppe: der erste Abschnitt führt, die in `varianten` genannten stehen als Reiter daneben (jeder mit eigenem Text und eigener Grafik)."""
    members = [a] + [SECS[v] for v in a["varianten"]]
    tabs, panes = [], []
    for i, m in enumerate(members):
        d = DATA.get(m["grafik"]); dup = bool(d) and norm_t(m["titel"]) == norm_t(d["titel"])
        fv = fold_value(d) if d else ""
        h = '<span class="num">' + num + '</span>' + E(m["titel"]) + (alter_badge(d) if (d and dup) else "")
        txt = "".join(f'<p class="text">{glossar_p(md(p))}</p>' for p in m["text"].strip().split("\n\n"))
        panes.append(f'<div class="vpane" data-h="{E(h)}" data-fv="{E(fv)}"{"" if i == 0 else " hidden"}>{txt}{card(d, dup) if d else "<p>Grafik " + E(m["grafik"]) + " fehlt.</p>"}</div>')
        tabs.append(f'<button type="button" aria-pressed="{"true" if i == 0 else "false"}">{E(m.get("reiter") or m["titel"])}</button>')
    d0 = DATA.get(a["grafik"]); fv0 = fold_value(d0) if d0 else ""
    dup0 = bool(d0) and norm_t(a["titel"]) == norm_t(d0["titel"])
    summ = ('<summary><h2><span class="num">' + num + '</span>' + E(a["titel"]) + (alter_badge(d0) if (d0 and dup0) else "") + '</h2><span class="fv">' + E(fv0) + '</span></summary>')
    return (f'<div class="section" id="s-{a["grafik"]}"><details class="fold"{" open" if offen else ""}>{summ}<div class="fold-body vgroup">'
            f'<div class="seg vtabs" role="group" aria-label="Auswahl">{"".join(tabs)}</div>{"".join(panes)}</div></details></div>')

def section_html(a, d, num, offen):
    if a.get("varianten"): return group_html(a, num, offen)
    gid = a["grafik"]
    dup = bool(d) and norm_t(a["titel"]) == norm_t(d["titel"])
    badge = alter_badge(d) if (d and dup) else ""
    fv = fold_value(d) if d else ""
    summ = ('<summary><h2><span class="num">' + num + '</span>' + E(a["titel"]) + badge + '</h2>'
            + (('<span class="fv">' + E(fv) + '</span>') if fv else '') + '</summary>')
    body = "".join(f'<p class="text">{glossar_p(md(p))}</p>' for p in a["text"].strip().split("\n\n")) + (card(d, dup) if d else f"<p>Grafik {E(gid)} fehlt.</p>")
    return (f'<div class="section" id="s-{gid}"><details class="fold"{" open" if offen else ""}>{summ}<div class="fold-body">{body}</div></details></div>')

def topic_page(t):
    GL_SEEN.clear(); lead_html = glossar_p(md(t['einleitung']))
    SECS.clear(); SECS.update({a["grafik"]: a for a in t["abschnitte"]})
    absorbed = {v for a in t["abschnitte"] for v in (a.get("varianten") or [])}
    for a in t["abschnitte"]:
        for v in a.get("varianten") or []:
            if v not in SECS: sys.exit("Variante " + v + " fehlt in " + t["slug"])
    tiles = "".join(f'<div class="tile"><div class="tl">{E(k["label"])}</div><div class="tv">{md(k["wert"])}{kdelta(k["wert"], k.get("bezug"))}</div><div class="tz">{md(k.get("zusatz",""))}</div></div>' for k in t.get("kacheln", []))
    chapters = []   # (Kapitel, Abschnitte, weitere)
    for a in t["abschnitte"]:
        if a["grafik"] in WEITERE or a["grafik"] in absorbed: continue
        if not chapters or chapters[-1][0] != a.get("kapitel"): chapters.append((a.get("kapitel"), [], False))
        chapters[-1][1].append(a)
    more = [a for a in t["abschnitte"] if a["grafik"] in WEITERE and a["grafik"] not in absorbed]
    if more: chapters.append(("Weitere Grafiken", more, True))
    toc, secs = [], []
    for kn, (kap, items, weitere) in enumerate(chapters, 1):
        lead = set() if weitere else ({a["grafik"] for a in items if a["grafik"] in LEIT} or {items[0]["grafik"]})
        if kap:
            toc.append(f'<li class="kap"><a href="#kap-{kn}"><span class="kn">{kn}</span>{E(kap)}</a><ol>')
            secs.append(f'<div class="kapitel" id="kap-{kn}"><span class="kn">{kn}</span>{E(kap)}</div>')
        else:
            toc.append("<li><ol>")
        for sn, a in enumerate(items, 1):
            gid = a["grafik"]; d = DATA.get(gid); num = f"{kn}.{sn}"
            toc.append(f'<li><a href="#{gid}"><span class="sn">{num}</span>{E(a.get("toc") or a["titel"])}</a></li>')
            secs.append(section_html(a, d, num, gid in lead))
        toc.append("</ol></li>")
    bar = '<div class="foldbar"><button type="button" data-fold="open">Alle aufklappen</button><button type="button" data-fold="close">Alle zuklappen</button></div>'
    body = f"""<h1 class="with-icon">{icon(t['slug'], 30, 'ticon big')}{E(t['titel'])}</h1><p class="lead">{lead_html}</p>
<div class="tiles">{tiles}</div>
<div class="layout"><aside class="toc"><details class="toc-det" open><summary><h2>Auf dieser Seite</h2></summary><ol>{''.join(toc)}</ol></details></aside><div>{bar}{''.join(secs)}</div></div>"""
    return page(t["titel"], body, t["slug"], fill(t.get("kurz", "")), t["slug"])

# Block "Aktuelle Lage" auf der Startseite: neueste Monats- und Quartalswerte
LAGE = [  # (Grafik, Bezeichnung, Einheit/Erläuterung, Reihe, Thema, Karte mit Monatsansicht)
    ("pr-inflation-monat", "Inflationsrate", "Veränderung der Verbraucherpreise zum Vorjahresmonat", "DE", "preise", "pr-inflation-vergleich"),
    ("arb-alq-monat", "Erwerbslosenquote", "in % der Erwerbspersonen, saisonbereinigt", "DE", "arbeit-und-einkommen", "arb-alq-vergleich"),
    ("wi-bip-quartal", "Wirtschaftswachstum", "BIP, Veränderung zum Vorquartal, preisbereinigt", "DE", "wirtschaft", "wi-wachstum-vergleich"),
    ("wi-stimmung", "Wirtschaftsstimmung", "Index, langjähriger Durchschnitt = 100", "DE", "wirtschaft", "wi-stimmung"),
]
def short_period(p):
    t = period_txt(p)
    return t.replace("Quartal", "Qu.")
def spark(vals, w=120, h=30):
    pts = [(i, v) for i, v in enumerate(vals) if v is not None]
    if len(pts) < 2: return ""
    lo = min(v for _, v in pts); hi = max(v for _, v in pts); rng = (hi - lo) or 1; n = len(vals) - 1
    xy = [(2 + i / n * (w - 6), 3 + (1 - (v - lo) / rng) * (h - 6)) for i, v in pts]
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy); lx, ly = xy[-1]
    return (f'<svg class="spark" viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-hidden="true"><polyline points="{path}" fill="none" stroke="var(--s1)" stroke-width="1.6" stroke-linejoin="round"/>'
            f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="2.4" fill="var(--s1)" vector-effect="non-scaling-stroke"/></svg>')
def lage_block():
    """Vier Kacheln mit einheitlichem Aufbau: Titel, Erläuterung, Periode, Wert, Vorperiode, Vorjahr, Verlauf."""
    tiles = []
    for gid, lab, erl, code, slug, karte in LAGE:
        d = DATA.get(gid)
        if not d: continue
        a = d["values"]["nominal"][code]; Y = d["years"]
        idx = [i for i, v in enumerate(a) if v is not None]
        if len(idx) < 2: continue
        i = idx[-1]; j = idx[-2]; q = d.get("periode") == "quartal"; per = 4 if q else 12
        k = i - per if i - per >= 0 and a[i - per] is not None else None
        u = d.get("einheit") or ""; dec = d["dezimal"]
        bare = u.startswith("Index") or u in ("Punkte", "Personen")
        f = (lambda v: de_num(v, dec)) if bare else (lambda v: fmt_val(d, v))
        sub1 = f"{'Vorquartal' if q else 'Vormonat'}: {f(a[j])}"
        sub2 = f"{'Vorjahresquartal' if q else 'Vorjahresmonat'}: {f(a[k])}" if k is not None else ""
        view = "~view=monat" if karte != gid else ""
        n = 12 if q else 24
        tiles.append(f'<a class="lage" href="{slug}.html#{karte}{view}"><div class="lg-h">{E(lab)}</div><div class="lg-e">{E(erl)}</div><div class="lg-p">{E(period_txt(Y[i]))}</div>'
                     f'<div class="lg-v">{E(f(a[i]))}</div><div class="lg-s">{E(sub1)}</div><div class="lg-f">{E(sub2)}</div>{spark(a[max(0, i - n + 1): i + 1])}</a>')
    return (f'<section class="lage-box" aria-labelledby="lage-h"><h2 id="lage-h">Aktuelle Lage</h2><p class="lage-n">Die neuesten Monats- und Quartalswerte für Deutschland (Eurostat). Die Linie zeigt die letzten 24 Monate oder 12 Quartale, ein Klick öffnet die Grafik.</p>'
            f'<div class="lage-grid">{"".join(tiles)}</div></section>')

# Block "Die wichtigsten Zahlen": 8 Jahreskennzahlen quer durch die Themen (Label, Wert, Jahr, Thema, Grafik)
KERN = [
    ("Schuldenquote, % des BIP", "{w:fin-schuldenquote:DE:L}", "{j:fin-schuldenquote:DE}", "staatsfinanzen", "fin-schuldenquote"),
    ("Armutsgefährdungsquote", "{w:arm-quote:DE:L}", "{j:arm-quote:DE}", "soziales", "arm-quote"),
    ("Erwerbstätigenquote", "{w:arb-erwerbstaetigenquote:DE:L}", "{j:arb-erwerbstaetigenquote:DE}", "arbeit-und-einkommen", "arb-erwerbstaetigenquote"),
    ("Einwohner", "{w:bev-insgesamt:DE:L}", "{j:bev-insgesamt:DE}", "bevoelkerung", "bev-insgesamt"),
    ("Erneuerbare am Strommix", "{anteil:en-strommix:Wind+Photovoltaik+Biomasse+Wasserkraft:S}", "{j:en-strommix:Wind}", "energie-und-klima", "en-strommix"),
    ("Wohneigentumsquote", "{w:wohn-eigentumsquote:DE:S}", "{j:wohn-eigentumsquote:DE}", "wohnen", "wohn-eigentumsquote"),
    ("Aufklärungsquote", "{w:kr-aq:INSG:L}", "{j:kr-aq:INSG}", "kriminalitaet", "kr-aq"),
    ("Gesundheitsausgaben, % des BIP", "{w:ge-ausgaben:DE:L}", "{j:ge-ausgaben:DE}", "gesundheit", "ge-ausgaben"),
]
def kern_block():
    tiles = "".join(f'<a class="lage kern" href="{slug}.html#{gid}"><div class="lg-h"><span>{E(lab)}</span><span class="lg-p">{md(j)}</span></div>'
                    f'<div class="lg-v">{md(w).replace(" des BIP", "")}</div><div class="lg-f">{kdelta(w)}</div></a>' for lab, w, j, slug, gid in KERN)
    return (f'<section class="lage-box kern-box" aria-labelledby="kern-h"><h2 id="kern-h">Die wichtigsten Zahlen</h2><p class="lage-n">Acht Kennzahlen aus acht Themen, jeweils der neueste Jahreswert. Ein Klick öffnet die Grafik.</p>'
            f'<div class="lage-grid kern-grid">{tiles}</div></section>')

NAME_DEF = ('<aside class="name-def" aria-label="Herkunft des Namens"><div class="nd-w"><b>Faktenstand</b>, der <span>Substantiv, maskulin</span></div>'
            '<p>Die Gesamtheit aller zu einem bestimmten Zeitpunkt gesicherten, nachweisbaren Tatsachen und belegten Informationen zu einem Sachverhalt, Fall oder Projekt.</p></aside>')

def keinheit(k):
    return f' <span class="ke">{E(k["einheit"])}</span>' if k.get("einheit") else ""

def index_page():
    def kp(w, per=None):
        p = strip_html(md(per)) if per else kper(w)
        return f'<span class="kvp">{E(p)}</span>' if p else ""
    cards = []
    for t in TOPICS:
        def zeile(k):
            dl = kdelta(k["wert"], k.get("bezug")).replace("zum Vorjahreszeitraum", "zum Vorjahr")
            bz = re.search(r"<small> (.*?)</small>", dl); dl = re.sub(r"<small>.*?</small>", "", dl)
            per = strip_html(md(k["periode"])) if k.get("periode") else kper(k["wert"])
            tip = " · ".join(x for x in (k["label"], per, ("Veränderung " + bz.group(1)) if bz else "") if x)
            ein = k.get("einheit", ""); lang = f'<span class="kve">{E(ein)}</span>' if len(ein) > 5 else ""; ein = keinheit(k) if ein and not lang else ""
            return f'<div class="kv" title="{E(tip)}"><span class="kvl">{E(k.get("kurz") or k["label"])}{kp(k["wert"], k.get("periode"))}{lang}</span><span class="kvv"><b>{md(k["wert"])}</b>{ein}{dl}</span></div>'
        kv = "".join(zeile(k) for k in t.get("kacheln", []))
        kaps = " · ".join(E(k) for k in dict.fromkeys(a.get("kapitel") for a in t["abschnitte"] if a.get("kapitel") and a["grafik"] not in WEITERE))
        cards.append(f'<a class="topic" href="{t["slug"]}.html" style="--tc:var({ICONS[t["slug"]][0]})"><div class="topic-head">{icon(t["slug"], 26)}<h2>{E(t["titel"])}</h2></div><p>{md(t.get("kurz",""))}</p><p class="kaps">{kaps}</p>{kv}</a>')
    n = sum(len(t["abschnitte"]) for t in TOPICS)
    body = f"""<h1>Deutschland in Zahlen, zentral und aktuell</h1>
<p class="lead lead-wide">Zahlen zu Deutschland aus amtlicher Statistik und anerkannten Instituten, an einem Ort, aktuell und neutral. <a href="ueber.html">Mehr</a></p>
<div class="suche suche-start" role="search"><label for="suche-start" class="suche-lab">Grafik suchen</label><input type="search" id="suche-start" placeholder="Zum Beispiel Miete, Gehalt, Rente, Flüchtlinge, Strompreis, CO2" autocomplete="off" aria-controls="suche-start-liste" aria-expanded="false"><ul id="suche-start-liste" class="suche-liste" role="listbox" hidden></ul></div>
{lage_block()}
<h2 class="themen-h">Themen</h2>
<div class="topic-grid">{''.join(cards)}</div>
{neu_block()}"""
    return page(None, body, None, CFG["untertitel"], "index")

def all_page():
    parts = []
    for t in TOPICS:
        grp = {}
        for a in t["abschnitte"]:
            grp.setdefault("Weitere Grafiken" if a["grafik"] in WEITERE else (a.get("kapitel") or ""), []).append(a)
        if "Weitere Grafiken" in grp: grp["Weitere Grafiken"] = grp.pop("Weitere Grafiken")   # ans Ende
        items = "".join((f'<h3>{E(k)}</h3>' if k else "") + "<ul>" + "".join(f'<li><a href="{t["slug"]}.html#{a["grafik"]}">{E(DATA[a["grafik"]]["titel"]) if a["grafik"] in DATA else E(a["grafik"])}</a></li>' for a in al) + "</ul>" for k, al in grp.items())
        parts.append(f'<h2 class="with-icon">{icon(t["slug"], 20)}{E(t["titel"])}</h2>{items}')
    return page("Alle Grafiken", f'<div class="list"><h1>Alle Grafiken</h1>{"".join(parts)}</div>', "alle", "Alle Grafiken von Faktenstand nach Themen und Kapiteln.", "alle-grafiken")

def impressum_page():
    i = CFG["impressum"]
    body = f"""<div class="prose"><h1>Impressum</h1>
<h2>Angaben gemäß § 5 Digitale-Dienste-Gesetz</h2>
<p>{E(i['name'])}<br>{E(i['strasse'])}<br>{E(i['ort'])}</p>
<h2>Kontakt</h2>
<p>E-Mail: <a href="mailto:{E(i['email'])}">{E(i['email'])}</a></p>
<h2>Verantwortlich für den Inhalt nach § 18 Abs. 2 Medienstaatsvertrag</h2>
<p>{E(i['name'])}, Anschrift wie oben</p>
<h2>Haftung für Inhalte und Links</h2>
<p>Die Zahlen stammen aus den an jeder Grafik genannten Quellen und werden sorgfältig übernommen und geprüft. Für Fehler in den Quelldaten und für die Inhalte verlinkter fremder Seiten wird keine Gewähr übernommen. Hinweise auf Fehler bitte an die oben genannte E-Mail-Adresse.</p>
<h2>Nutzung der Grafiken</h2>
<p>Grafiken und Texte dürfen mit Quellenangabe „{E(CFG['name'])} ({E(CFG.get('domain',''))})“ frei verwendet werden. Für die zugrunde liegenden Daten gelten die Nutzungsbedingungen der jeweiligen Quelle.</p>
</div>"""
    return page("Impressum", body, "impressum", "Impressum von Faktenstand.", "impressum")

def datenschutz_page():
    i = CFG["impressum"]
    if ZAEHLUNG:
        DS_KURZ = "<p>Diese Seite setzt keine Cookies, zeigt keine Werbung und lädt Schriften und Bilder nicht von fremden Servern. Zur Reichweitenmessung wird ein Zähldienst ohne Cookies eingesetzt (siehe Abschnitt Reichweitenmessung). Es gibt keine Formulare und keine Anmeldung.</p>"
        DS_ZAEHL = ("<h2>Reichweitenmessung</h2><p>Die Seite zählt Aufrufe mit GoatCounter (goatcounter.com). Gezählt werden aufgerufene Seiten und Grafiken, nicht einzelne Personen. Nach Angaben des Anbieters setzt GoatCounter keine Cookies und speichert keine IP-Adressen. Dazu lädt Ihr Browser das Zählskript von gc.zgo.at und sendet den Seitenaufruf an goatcounter.com. Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO; das berechtigte Interesse liegt darin, zu erfahren, welche Inhalte genutzt werden und wo die Seite verbessert werden muss.</p>")
    else:
        DS_KURZ = "<p>Diese Seite setzt keine Cookies, nutzt keine Analyse- oder Werbedienste und lädt keine Inhalte von fremden Servern. Es gibt keine Formulare und keine Anmeldung.</p>"
        DS_ZAEHL = ""
    body = f"""<div class="prose"><h1>Datenschutzerklärung</h1>
<h2>Verantwortlicher</h2>
<p>{E(i['name'])}, {E(i['strasse'])}, {E(i['ort'])}, E-Mail: <a href="mailto:{E(i['email'])}">{E(i['email'])}</a></p>
<h2>Kurz gesagt</h2>
{DS_KURZ}
{DS_ZAEHL}<h2>Hosting</h2>
<p>Die Seite liegt bei GitHub Pages, einem Dienst der GitHub Inc., 88 Colin P. Kelly Jr. Street, San Francisco, CA 94107, USA. Beim Aufruf verarbeitet GitHub technisch notwendige Daten, insbesondere die IP-Adresse, Datum und Uhrzeit des Abrufs und die aufgerufene Seite, um die Seite auszuliefern und vor Angriffen zu schützen. Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO; das berechtigte Interesse liegt im sicheren und stabilen Betrieb der Seite. Die Daten können in den USA verarbeitet werden. GitHub nimmt nach eigener Datenschutzerklärung am EU-US Data Privacy Framework teil. Einzelheiten: <a href="https://docs.github.com/de/site-policy/privacy-policies/github-general-privacy-statement">Datenschutzerklärung von GitHub</a>.</p>
<h2>Speicherung im Browser</h2>
<p>Wenn Sie die Darstellung auf „Hell“ oder „Dunkel“ umstellen, speichert die Seite diese Wahl im lokalen Speicher Ihres Browsers (localStorage). Die Angabe verlässt Ihr Gerät nicht und lässt sich über die Browsereinstellungen löschen.</p>
<h2>Kontakt per E-Mail</h2>
<p>Wenn Sie eine E-Mail schreiben, werden Ihre Angaben nur zur Bearbeitung der Anfrage verwendet und nicht weitergegeben. Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO. Die Adresse leitet eingehende E-Mails an ein privates Postfach des Betreibers weiter. Die Weiterleitung übernimmt ImprovMX Incorporated, 8 The Green STE D, Dover, Delaware 19901, USA. Eingehende E-Mails werden dort vorübergehend auf Servern in Frankreich zwischengespeichert und nach der Zustellung gelöscht. Bei der Zustellung können auch Server in den USA beteiligt sein. Mit dem Anbieter besteht ein Auftragsverarbeitungsvertrag mit EU-Standardvertragsklauseln. Die Domain wird bei der netcup GmbH, Daimlerstraße 25, 76185 Karlsruhe, verwaltet, die auch den DNS-Dienst betreibt.</p>
<h2>Ihre Rechte</h2>
<p>Sie haben das Recht auf Auskunft, Berichtigung, Löschung und Einschränkung der Verarbeitung, auf Datenübertragbarkeit sowie auf Widerspruch gegen die Verarbeitung (Art. 15 bis 21 DSGVO). Außerdem können Sie sich bei einer Datenschutz-Aufsichtsbehörde beschweren, zum Beispiel beim Landesbeauftragten für den Datenschutz und die Informationsfreiheit Baden-Württemberg.</p>
<p class="muted">Stand: {["Januar","Februar","März","April","Mai","Juni","Juli","August","September","Oktober","November","Dezember"][datetime.date.today().month-1]} {datetime.date.today().year}</p>
</div>"""
    return page("Datenschutz", body, "datenschutz", "Datenschutzerklärung von Faktenstand.", "datenschutz")

QUELLE_NORM = {"Destatis": ["Statistisches Bundesamt"], "Deutsche Bundesbank, EZB": ["Deutsche Bundesbank", "EZB"],
               "Sachverständigenrat, Bundesregierung, Gemeinschaftsdiagnose, IWF, OECD": ["Prognosen von Sachverständigenrat, Bundesregierung, Gemeinschaftsdiagnose, IWF und OECD"]}
NICHT_AMTLICH = {"Fraunhofer ISE, Energy-Charts": "Strommix und Ausbau der Erneuerbaren", "Europace AG": "Hauspreisindex EPX"}
def quellen_html():
    """Quellenabschnitt der Über-Seite aus den Steckbriefen: Zahl der Grafiken je Herausgeber."""
    from collections import Counter
    ids = [a["grafik"] for t in TOPICS for a in t["abschnitte"]]
    c = Counter()
    for g in ids:
        d = DATA.get(g)
        if not d: continue
        ns = set()
        for x in d.get("quelle", []):
            n = x.get("name") or "Eurostat"
            for part in n.split(";"):
                part = part.strip()
                for m in QUELLE_NORM.get(part, [part]): ns.add(m)
        for n in ns: c[n] += 1
    eu = c.pop("Eurostat", 0)
    rest = ", ".join(f"{E(n)} ({k})" for n, k in sorted(c.items(), key=lambda r: (-r[1], r[0])))
    na = "; ".join(f"{E(n)} ({E(w)})" for n, w in NICHT_AMTLICH.items() if n in c)
    return (f"<p>{eu} der {len(ids)} Grafiken beruhen ganz oder teilweise auf Daten von Eurostat, dem Statistischen Amt der Europäischen Union. "
            "Die Werte für Deutschland liefern das Statistische Bundesamt und die übrigen nationalen Stellen an Eurostat; Eurostat bereitet sie nach einheitlichen Definitionen auf. "
            "Das macht Ländervergleiche möglich. Einzelne Werte können deshalb von nationalen Veröffentlichungen abweichen, etwa die Erwerbslosenquote (ILO-Konzept) von der Arbeitslosenquote der Bundesagentur für Arbeit.</p>"
            f"<p>Weitere Quellen, mit Zahl der Grafiken: {rest}.</p>"
            + (f"<p>Nicht aus amtlicher Statistik stammen: {na}. Die Quelle steht an jeder dieser Grafiken.</p>" if na else "")
            + "<p>Die Zeitreihen zu Beitragssätzen der Sozialversicherung, Bürgergeld und Sozialausgaben des Bundes übernimmt die Seite aus der Datensammlung sozialpolitik-aktuell.de (Institut Arbeit und Qualifikation, Universität Duisburg-Essen), die amtliche Werte zusammenstellt. Die Primärquelle und die Fundstelle stehen an der Grafik. An jeder Grafik stehen Datensatz, Link und Datenstand.</p>")

def about_page():
    vg = ", ".join(CFG["kurznamen"].get(c, c) for c in CFG["vergleichsgruppe"])
    some = next(iter(DATA.values()))
    geo_lab = {}
    for d in DATA.values():
        if d.get("reihen", {}).get("dim") == "geo":
            for s in d["series"]: geo_lab[s["code"]] = s["label"]
    vg = ", ".join(geo_lab.get(c, c) for c in CFG["vergleichsgruppe"])
    body = f"""<div class="prose"><h1>Über diese Seite</h1>
<p class="lead">{E(CFG['name'])} bündelt die öffentlich verfügbaren Zahlen zu Deutschland an einem Ort und stellt sie ohne Wertung dar, so aktuell wie möglich.</p>
<h2>Der Name beschreibt das Prinzip</h2>
{NAME_DEF}
<p>Genau das soll die Seite sein: der gesicherte Stand der Zahlen zu Deutschland, mit Datum und Quelle.</p>
<h2>Die Zahlen liegen verstreut, Faktenstand führt sie zusammen</h2>
<p>Amtliche Statistik gibt es reichlich, aber bei vielen Stellen und in unterschiedlichen Formaten: Statistisches Bundesamt, Eurostat, Bundesbank, Bundesagentur für Arbeit, Fachbehörden. Wer eine Zahl sucht, muss wissen, wo sie liegt. Wir sammeln sie an einem Ort, bereiten sie als Grafik auf und nennen an jeder Grafik die Quelle. Der Anspruch ist, über die Zeit alle öffentlich verfügbaren Zahlen zu Deutschland abzubilden. Der heutige Umfang ist der Anfang.</p>
<h2>Die Darstellung wertet nicht</h2>
<p>Jedes Thema folgt demselben Aufbau, kein Thema wird hervorgehoben. Überschriften nennen den Befund, nicht seine Bedeutung. Einordnung gibt es nur als Kontext: nominal und real, der Vergleich mit anderen Ländern und der Hinweis, was eine Zahl nicht aussagt. Dieselben Daten tragen unterschiedliche Schlussfolgerungen, und die ziehen die Leserinnen und Leser selbst.</p>
<h2>Faktenstand liefert Daten und keine Urteile</h2>
<p>Die Seite ist kein Faktencheck und prüft keine Aussagen. Sie ist kein Meinungsportal, enthält keine Kommentare und stellt keine Forderungen. Sie gehört keiner Partei und keiner Organisation. Eigene Prognosen macht Faktenstand nicht. {'Die Seite arbeitet ohne Werbung und ohne Tracking einzelner Personen, gezählt werden nur Aufrufe von Seiten und Grafiken, ohne Cookies.' if ZAEHLUNG else 'Die Seite arbeitet ohne Werbung und ohne Tracking.'}</p>
<h2>Mitmachen ist erwünscht</h2>
<p>Fehler, veraltete Zahlen und Wünsche für neue Themen oder Datenquellen schicken Sie bitte an <a href="mailto:{E(CFG['impressum']['email'])}">{E(CFG['impressum']['email'])}</a>. Die Grafiken dürfen Sie mit Quellenangabe weiterverwenden, jede lässt sich als Bild speichern.</p>
<h2>Quellen</h2>
{quellen_html()}
<p>Wo Eurostat ein Jahr noch nicht liefert, ergänzen nationale Quellen (Statistisches Bundesamt, Umweltbundesamt) die Linie. Diese Punkte tragen einen offenen Kreis, die Quelle steht unter „Quellen &amp; Erläuterungen“. Sobald Eurostat das Jahr liefert, gilt der Eurostat-Wert.</p>
<p>Die Seite Kriminalität nutzt zusätzlich die Polizeiliche Kriminalstatistik 2025 (Bericht „Ausgewählte Zahlen im Überblick“ für die Innenministerkonferenz, April 2026). Die Werte sind aus den Tabellen des Berichts übernommen, die Tabellennummer steht an jeder Grafik.</p>
<h2>Prognosen und Vorausberechnungen</h2>
<p>Einige Grafiken zeigen neben dem Ist-Stand Prognosen oder Vorausberechnungen anderer Stellen: Wachstumsprognosen von Sachverständigenrat, Bundesregierung, Gemeinschaftsdiagnose, IWF und OECD, die Bevölkerungsvorausberechnung von Eurostat (Altenquotient), den Rentenbeitragssatz nach dem Rentenversicherungsbericht der Bundesregierung und die Schuldenquote der G7-Staaten nach dem OECD Economic Outlook. Sie stehen als eigene, beschriftete Reihe neben den Ist-Werten und nennen Herausgeber und Datum. Faktenstand übernimmt sie unverändert.</p>
<h2>Nominal und real</h2>
<p>Geldbeträge lassen sich umschalten. Real heißt: umgerechnet in Preise von {CFG['preisjahr']} mit dem Harmonisierten Verbraucherpreisindex (HVPI) des jeweiligen Landes. Für Bundesländer gilt der HVPI Deutschlands. Preisindizes wie der Hauspreisindex werden durch den HVPI geteilt und zeigen dann die Entwicklung im Verhältnis zu den allgemeinen Verbraucherpreisen.</p>
<h2>Vergleichsgruppe</h2>
<p>Internationale Zeitreihen zeigen eine feste Gruppe: {E(vg)}. Ranglisten zeigen alle 27 EU-Staaten. Gestrichelt ist jeweils die Referenz (EU-27 oder Deutschland).</p>
<h2>Darstellung</h2>
<p>Ländervergleiche öffnen als Liniengrafik: Deutschland ist farbig hervorgehoben, die EU-27 gestrichelt. Die übrigen Vergleichsländer bilden ein graues Band vom jeweils niedrigsten bis zum höchsten Wert; die Legende nennt, welche Länder zuletzt oben und unten lagen. Über „Länder wählen“ lassen sich bis zu drei Länder hervorheben, ein Klick auf eine graue Linie hebt sie ebenfalls hervor. Die Ansicht „Kacheln“ zeigt jede Einheit in einem eigenen Feld mit gleicher y-Achse. Graue Linien zeigen die übrigen Einheiten als Kontext. Eine eigene Achse je Feld lässt sich zuschalten, die Grafik weist dann darauf hin, dass nur noch die Form der Entwicklung vergleichbar ist. Methodenwechsel sind als senkrechte gepunktete Linie markiert.</p>
<p>Über jeder Grafik stehen die Werte der hervorgehobenen Reihen zum letzten Stand, mit der Veränderung zum Vorjahr. Beim Überfahren der Grafik zeigen sie das gewählte Jahr. Wo Daten für alle EU-Staaten vorliegen, zeigt die Ansicht „Rangliste“ alle 27 Länder für eine wählbare Periode.</p>
<h2>Aktualität und Prüfung</h2>
<p>Die Startseite zeigt unter „Aktuelle Lage“ die neuesten Monats- und Quartalswerte. Grafiken mit Monats- oder Quartalsdaten haben dafür eine eigene Ansicht. Liegt der neueste Wert einer Grafik zwei oder mehr Jahre zurück, steht neben dem Titel „Daten bis …“. Neuere Zahlen anderer Stellen sind dann, soweit vorhanden, als Ergänzung eingezeichnet oder im Text genannt.</p>
<p>Texte, die eine feste Aussage treffen, etwa einen Rang oder einen Rekord, werden bei jeder Aktualisierung automatisch gegen die Daten geprüft. Stimmt eine Aussage nicht mehr, wird sie vor der Veröffentlichung angepasst.</p>
<h2>Aktualisierung</h2>
<p>Alle Daten werden einmal im Monat bei den Quellen neu abgerufen. Neue Monats- und Quartalswerte erscheinen so zeitnah nach der Veröffentlichung. An jeder Grafik steht, bis wann die Daten reichen und wann sie abgerufen wurden. Stand dieser Fassung: {TODAY}. Die Texte nennen Zahlen über Platzhalter, die bei jedem Abruf neu berechnet werden.</p>
<h2>Begriffe</h2>
<p>Fachbegriffe sind im Text gepunktet unterstrichen. Beim Überfahren oder Antippen erscheint eine kurze Erklärung. Alle Erklärungen:</p>
<dl class="glossar">{''.join(f'<dt>{E(k)}</dt><dd>{E(x)}</dd>' for k, _, x in sorted(GLOSSAR, key=lambda g: g[0].lower()))}</dl>
<h2>Weiterverwendung</h2>
<p>Für die Daten gelten die Nutzungsbedingungen der jeweiligen Quelle. Eurostat, das Statistische Bundesamt und die Bundesbank erlauben die freie Nutzung mit Quellenangabe. Jede Grafik lässt sich in der aktuellen Ansicht als Bild (PNG) speichern und bietet die angezeigten Werte als CSV und einen Link, der genau diese Ansicht wieder öffnet.</p>
</div>"""
    return page("Über", body, "ueber", "Methodik, Quellen und Vergleichsländer von Faktenstand.", "ueber")



# ---------------- Zuletzt aktualisiert: neueste Periode je Grafik, gemerkt in content/neu_stand.json ----------------
NEU_FILE = os.path.join(ROOT, "content", "neu_stand.json")
def letzte_periode(d):
    """Neueste Periode mit Wert, ohne Werte in der Zukunft (Prognosen, Vorausberechnungen)."""
    heute = datetime.date.today(); grenze = heute.year + (heute.month - 1) / 12
    best = None
    for a in d["values"]["nominal"].values():
        for i in range(len(a) - 1, -1, -1):
            if a[i] is not None:
                y = d["years"][i]
                try: k = float(y)
                except (TypeError, ValueError):
                    m = re.match(r"^(\d{4})-S([12])$", str(y)); k = int(m.group(1)) + (0.5 if m and m.group(2) == "2" else 0) if m else None
                if k is None or k > grenze: continue
                if best is None or k > best[0]: best = (k, y)
                break
    return best[1] if best else None
def letzte_periode_k(d):
    """Wie letzte_periode, liefert aber den Sortierschlüssel (Jahr als Dezimalzahl)."""
    p = letzte_periode(d)
    if p is None: return None
    try: return float(p)
    except (TypeError, ValueError):
        m = re.match(r"^(\d{4})-S([12])$", str(p)); return int(m.group(1)) + (0.5 if m.group(2) == "2" else 0) if m else None
NEU_LISTE = []
def neu_stand():
    """Merkt sich je Grafik die neueste Periode. Ändert sie sich, gilt die Grafik ab heute als aktualisiert.
    Beim ersten Lauf dient das Aktualisierungsdatum der Quelle als Näherung."""
    alt = json.load(open(NEU_FILE, encoding="utf-8")) if os.path.exists(NEU_FILE) else {}
    heute = datetime.date.today().isoformat(); neu = {}
    for t in TOPICS:
        for a in t["abschnitte"]:
            g = a["grafik"]; d = DATA.get(g)
            if not d or g in WEITERE: continue
            p = letzte_periode(d)
            if p is None: continue
            ps = str(p)
            if g in alt and alt[g]["periode"] == ps: seit = alt[g]["seit"]
            elif g in alt: seit = heute
            else:
                qs = [str(x.get("aktualisiert") or "") for x in d.get("quelle", [])]
                qs = [q[:10] for q in qs if re.match(r"^\d{4}-\d{2}-\d{2}", q)]
                seit = max(qs) if qs else None
            neu[g] = {"periode": ps, "seit": seit}
            NEU_LISTE.append((seit or "", g, t, a, p, letzte_periode_k(d) or 0))
    json.dump(neu, open(NEU_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
def neu_block():
    def li(rows):
        return "".join(f'<li><a href="{t["slug"]}.html#{g}">{E(a["titel"])}</a><span class="nd">{E(short_period(p))}</span></li>' for seit, g, t, a, p, k in rows)
    zahlen = sorted(NEU_LISTE, key=lambda r: (r[5], r[0], r[1]), reverse=True)[:12]
    grenze = (datetime.date.today() - datetime.timedelta(days=31)).isoformat()
    aktual = sorted([r for r in NEU_LISTE if r[0] and r[0] >= grenze], key=lambda r: (r[0], r[1]), reverse=True)[:12]
    if not zahlen: return ""
    return (f'<section class="neu-box" id="neueste" aria-labelledby="neu-h"><h2 id="neu-h" class="themen-h">Neueste Zahlen</h2>'
            f'<div class="neu-ctrl"><div class="seg" role="group" aria-label="Ansicht">'
            f'<button type="button" data-neu="zahlen" aria-pressed="true">Neueste Zahlen</button>'
            f'<button type="button" data-neu="aktual" aria-pressed="false">Zuletzt hinzugefügt</button></div></div>'
            f'<div data-neu-panel="zahlen"><p class="lage-n">Die Grafiken mit dem jüngsten Datenpunkt, rechts die neueste Periode.</p><ul class="neu-list">{li(zahlen)}</ul></div>'
            f'<div data-neu-panel="aktual" hidden><p class="lage-n">Grafiken mit einem neuen Wert in den letzten 30 Tagen, die zuletzt aktualisierten zuerst, rechts die neueste Periode.</p><ul class="neu-list">{li(aktual) or "<li>In den letzten 30 Tagen kam nichts Neues hinzu.</li>"}</ul></div>'
            f'<script>(function(){{var s=document.getElementById("neueste");if(!s)return;var b=s.querySelectorAll("[data-neu]"),p=s.querySelectorAll("[data-neu-panel]");'
            f'b.forEach(function(x){{x.addEventListener("click",function(){{var k=x.getAttribute("data-neu");b.forEach(function(y){{y.setAttribute("aria-pressed",y===x?"true":"false");}});p.forEach(function(q){{q.hidden=q.getAttribute("data-neu-panel")!==k;}});}});}});}})();</script></section>')

# ---------------- Handgepflegte Werte mit Prüfdatum (config.yaml: handwerte) ----------------
def handwerte():
    out = []
    for h in CFG.get("handwerte") or []:
        f = str(h.get("pruefen_bis") or "")
        if f and f <= datetime.date.today().isoformat():
            out.append(f"HANDWERT FÄLLIG: {h['was']} ({h.get('datei', '')}), Prüfdatum {f}, Anlass: {h.get('anlass', '')}")
    return out

# ---------------- Sitemap, robots.txt, 404 ----------------
def sitemap():
    seiten = ["", "alle-grafiken.html", "ueber.html", "impressum.html", "datenschutz.html"] + [t["slug"] + ".html" for t in TOPICS]
    heute = datetime.date.today().isoformat()
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(
        f"  <url><loc>{SITE}/{s}</loc><lastmod>{heute}</lastmod></url>\n" for s in seiten) + "</urlset>\n"
    open(os.path.join(DIST, "sitemap.xml"), "w", encoding="utf-8").write(xml)
    open(os.path.join(DIST, "robots.txt"), "w", encoding="utf-8").write(f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n")
def seite_404():
    body = ('<div class="prose"><h1>Diese Seite gibt es nicht</h1><p>Die Adresse ist falsch oder die Seite ist umgezogen. '
            'Die Suche findet Grafiken auch über Alltagsbegriffe.</p>'
            '<div class="suche suche-start" role="search"><label for="suche-404" class="suche-lab">Grafik suchen</label><input type="search" id="suche-404" placeholder="Zum Beispiel Miete, Gehalt, Rente, Strompreis" autocomplete="off" aria-controls="suche-404-liste" aria-expanded="false"><ul id="suche-404-liste" class="suche-liste" role="listbox" hidden></ul></div>'
            '<p><a href="index.html">Zur Startseite</a> · <a href="alle-grafiken.html">Alle Grafiken</a></p></div>')
    # absolute Pfade, weil GitHub Pages die 404-Seite unter jeder Adresse ausliefert
    h = page("Seite nicht gefunden", body, None, "Seite nicht gefunden.", "404")
    h = re.sub(r'(href|src)="(?!https?:|mailto:|#|/)([^"]+)"', r'\1="/\2"', h)
    open(os.path.join(DIST, "404.html"), "w", encoding="utf-8").write(h)

# ---------------- Prüfregeln für feste Textaussagen ----------------
def pruefe():
    fn = os.path.join(ROOT, "content", "pruefungen.yaml")
    if not os.path.exists(fn): return []
    out = []
    for r in yaml.safe_load(open(fn, encoding="utf-8")) or []:
        try:
            d = DATA[r["grafik"]]; v = d["values"]["nominal"]; Y = [str(y) for y in d["years"]]; ref = d.get("referenz")
            def at(code, tok):
                a = v[code]; i = year_idx(d, a, tok); return a[i]
            def land(i):
                return {c: a[i] for c, a in v.items() if c != ref and not c.startswith(("EU", "EA")) and a[i] is not None}
            t = r["typ"]; ok = True; info = ""
            if t == "groesser":
                x = at(r["a"], r.get("periode", "L")); y = at(r["b"], r.get("periode_b", r.get("periode", "L")))
                ok = x - y >= r.get("abstand", 0) and x > y; info = f"{de_num(x, 2)} vs. {de_num(y, 2)}"
            elif t == "nahe":
                x = at(r["a"], r.get("periode", "L")); y = at(r["b"], r.get("periode", "L"))
                ok = abs(x / y - 1) * 100 <= r["toleranz_prozent"]; info = f"{de_num(x, 1)} vs. {de_num(y, 1)}"
            elif t == "rang":
                a = v[r["reihe"]]; i = year_idx(d, a, r.get("periode", "L")); L = land(i)
                srt = sorted(L, key=lambda c: -L[c]); pos = srt.index(r["reihe"]) + 1
                ok = pos == 1 if r["position"] == "erster" else pos == len(srt); info = f"Platz {pos} von {len(srt)}"
            elif t == "mehrheit_unter":
                a = v[r["reihe"]]; i = year_idx(d, a, r.get("periode", "L")); L = land(i)
                n = sum(1 for c, x in L.items() if c != r["reihe"] and x < L[r["reihe"]]); ok = n > (len(L) - 1) / 2; info = f"{n} von {len(L) - 1} niedriger"
            elif t == "rekord":
                a = [x for x in v[r["reihe"]] if x is not None]; ok = a[-1] >= max(a); info = f"letzter {de_num(a[-1], 0)}, Maximum {de_num(max(a), 0)}"
            elif t == "max_periode":
                a = v[r["reihe"]]; i = max((x, k) for k, x in enumerate(a) if x is not None)[1]; ok = Y[i] == str(r["erwartet"]); info = f"Maximum {Y[i]}"
            elif t == "max_reihe":
                i = year_idx(d, v[next(iter(v))], r.get("periode", "L")); best = max(((a[i], c) for c, a in v.items() if a[i] is not None))[1]; ok = best == r["erwartet"]; info = f"höchste Reihe {best}"
            elif t == "bereich":
                x = at(r["reihe"], r.get("periode", "L")); ok = r["min"] <= x <= r["max"]; info = de_num(x, 1)
            elif t == "ueber_mittel":
                a = v[r["reihe"]]; i = year_idx(d, a, r.get("periode", "L")); L = land(i); m = sum(L.values()) / len(L); ok = L[r["reihe"]] > m; info = f"{de_num(L[r['reihe']], 0)} vs. Mittel {de_num(m, 0)}"
            elif t == "immer_groesser":
                bad = [Y[k] for k in range(len(Y)) if int(str(Y[k])[:4]) >= r.get("von", 0) and v[r["a"]][k] is not None and v[r["b"]][k] is not None and not v[r["a"]][k] > v[r["b"]][k]]
                ok = not bad; info = "Ausnahmen: " + ", ".join(bad) if bad else "durchgehend"
            elif t == "kumuliert_letzter":
                k0, k1 = Y.index(str(r["von"])), Y.index(str(r["bis"])); cum = {}
                for c, a in v.items():
                    if c == ref or c.startswith("EU"): continue
                    p_ = 1.0
                    for k in range(k0, k1 + 1): p_ *= 1 + (a[k] or 0) / 100
                    cum[c] = p_
                ok = min(cum, key=cum.get) == r["reihe"]; info = f"schwächstes Land {min(cum, key=cum.get)}"
            else:
                ok = False; info = "unbekannter Typ"
        except Exception as e:
            ok = False; info = f"Fehler: {e}"
        out.append((ok, r["aussage"], info))
    return out

# Seiten, die beim Umbau auf 12 Themen entfallen sind: alte Adresse -> neues Thema
UMZUG = {"armut": "soziales", "rente": "soziales", "migration": "bevoelkerung", "gleichstellung": "arbeit-und-einkommen",
         "forschung": "wirtschaft", "digitalisierung": "mobilitaet", "umwelt": "energie-und-klima"}
# zusammengelegte Grafiken: alte Kennung -> Karte, in der sie jetzt steckt
ALIAS = {"wi-wachstum": "wi-wachstum-vergleich", "arb-alq": "arb-alq-vergleich", "pr-inflation": "pr-inflation-vergleich",
         "arm-quote": "arm-vergleich", "wohn-hauspreise": "wohn-hauspreise-vergleich", "mig-auslandsgeboren": "mig-auslandsgeboren-vergleich",
         "fo-patente": "fo-patente-zeit", "mo-eauto-eu": "mo-eauto-vergleich", "wohn-eigentumsquote": "wohn-eigentumsquote-zeit",
         "fin-abgabenquote-eu": "fin-abgabenquote", "en-strompreis-eu": "en-strompreis", "en-gaspreis-eu": "en-gaspreis"}
def where_map():
    m = {}
    for t in TOPICS:
        for a in t["abschnitte"]: m[a["grafik"]] = t["slug"]
    for a, z in ALIAS.items(): m[a] = m.get(z)
    return m
def jump_js():
    return ("<script>(function(){var A=" + json.dumps(ALIAS) + ",W=" + json.dumps(where_map()) + ";"
            "var h=decodeURIComponent(location.hash.slice(1));if(!h)return;var id=h.split('~')[0],rest=h.slice(id.length),z=A[id]||id;"
            "if(document.getElementById(z)){if(z!==id)location.replace('#'+z+(A[id]?'':rest));return;}"
            "if(W[z])location.replace(W[z]+'.html#'+z+(A[id]?'':rest));})();</script>")
def redirect_page(alt, ziel):
    return (f'<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><title>Weiterleitung</title>'
            f'<meta http-equiv="refresh" content="1;url={ziel}.html"></head><body>'
            f'<p>Diese Seite ist umgezogen: <a href="{ziel}.html">weiter</a>.</p>' + jump_js().replace("if(!h)return;", f"if(!h){{location.replace('{ziel}.html');return;}}") + "</body></html>")

def main():
    os.makedirs(os.path.join(DIST, "assets"), exist_ok=True)  # ueberschreiben statt loeschen (OneDrive/Loeschsperre)
    check_config()
    write_suche()
    for f in ("style.css", "charts.js", "favicon.svg"): shutil.copy(os.path.join(ROOT, "assets", f), os.path.join(DIST, "assets", f))
    og_bilder()
    for t in TOPICS:
        open(os.path.join(DIST, t["slug"] + ".html"), "w", encoding="utf-8").write(topic_page(t))
    neu_stand()
    open(os.path.join(DIST, "index.html"), "w", encoding="utf-8").write(index_page())
    sitemap(); seite_404()
    if CFG.get("domain"): open(os.path.join(DIST, "CNAME"), "w", encoding="utf-8").write(CFG["domain"] + "\n")
    open(os.path.join(DIST, "alle-grafiken.html"), "w", encoding="utf-8").write(all_page())
    open(os.path.join(DIST, "ueber.html"), "w", encoding="utf-8").write(about_page())
    if CFG.get("impressum"):
        open(os.path.join(DIST, "impressum.html"), "w", encoding="utf-8").write(impressum_page())
        open(os.path.join(DIST, "datenschutz.html"), "w", encoding="utf-8").write(datenschutz_page())
    for alt, ziel in UMZUG.items():
        open(os.path.join(DIST, alt + ".html"), "w", encoding="utf-8").write(redirect_page(alt, ziel))
    used = {a["grafik"] for t in TOPICS for a in t["abschnitte"]}
    unused = [g["id"] for t in TOPICS for g in t["grafiken"] if g["id"] not in used]
    if unused: print("Ohne eigene Karte (für Texte und Ranglisten):", len(unused))
    pr = pruefe()
    with open(os.path.join(ROOT, "pruefbericht.md"), "w", encoding="utf-8") as f:
        f.write(f"# Prüfbericht feste Textaussagen\n\nStand {TODAY}. {sum(1 for o in pr if o[0])} von {len(pr)} Aussagen stimmen.\n\n")
        for ok, au, info in pr: f.write(f"- {'OK  ' if ok else 'FALSCH'} {au} ({info})\n")
    bad = [o for o in pr if not o[0]]
    print(f"Prüfregeln: {len(pr) - len(bad)} von {len(pr)} Aussagen stimmen")
    for ok, au, info in bad: print("  PRÜFUNG FEHLGESCHLAGEN:", au, "|", info)
    for z in handwerte(): print(z)
    if PROBLEMS: print("PLATZHALTER-PROBLEME:\n  " + "\n  ".join(PROBLEMS))
    else: print("OK, keine Platzhalter-Probleme")

if __name__ == "__main__":
    main()
