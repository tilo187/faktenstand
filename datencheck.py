"""Datenkalender und Datencheck für Faktenstand.

Aufruf:
  python datencheck.py                 Kalender bauen und prüfen, welche Grafiken neue Daten haben
  python datencheck.py aktualisieren [sekunden]
                                       nur die gemeldeten Grafiken neu abrufen (fortsetzbar wie update.py daten);
                                       danach `python update.py bauen`
  python datencheck.py stand           aktuellen Quellenstand als erledigt merken (nach einem vollen Update)

Ergebnisse:
  ../datenkalender/datenkalender.md    Übersicht: neue Daten, Termine der nächsten 45 Tage, fällige Handwerte, Rhythmen
  ../datenkalender/datenkalender.ics   alle Termine der nächsten 12 Monate zum Import in Outlook
  ../datenkalender/todoist-handwerte.csv  Handwerte als Todoist-Import
  ../datenkalender/stand.json          zuletzt verarbeiteter Quellenstand (verhindert Doppelmeldungen)
  update/<datum>/datencheck.json       Liste der Grafiken für `aktualisieren`

Quellen der Termine: Eurostat-Veröffentlichungskalender (ICS), Destatis-Terminsuche (HTML), Handwerte aus config.yaml.
Quellen der Prüfung: Eurostat-Inhaltsverzeichnis (letzte Periode je Datensatz), GENESIS- und Regionalstatistik-Katalog
(Zeitraum je Tabelle). Bundesbank, EZB, OECD, KBA, BNetzA, Europace, DB und Energy-Charts deckt das Monatsupdate ab.
Texte (content/*.yaml) ändert das Skript nie.
"""
import datetime, hashlib, html, json, os, re, shutil, sys, time
import requests, yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import update  # letzter(), pkey(), LAUF, quellen()

HEUTE = datetime.date.today()
KAL = os.path.join(os.path.dirname(ROOT), "datenkalender")
STAND = os.path.join(KAL, "stand.json")
UA = {"User-Agent": "Mozilla/5.0 (Faktenstand-Datencheck)"}
MON = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
MON_KURZ = {m: i + 1 for i, m in enumerate(MON)}
UNTERJAEHRIG = ("monat", "quartal", "halbjahr_letztes")

# Zuordnung Kalendertermin -> Datensätze/Tabellen (Präfixe). Treffer im Titel, Groß-/Kleinschreibung egal.
EUROSTAT_TERMINE = [
    (r"flash estimate inflation|inflation \(hicp\)|30 years hicp|fuel price inflation|food price inflation", ["prc_hicp"]),
    (r"^unemployment", ["une_rt"]),
    (r"gdp|national accounts|employment within national", ["namq_10", "nama_10"]),
    (r"industrial production", ["sts_inpr"]),
    (r"building permits", ["sts_cobp"]),
    (r"business registrations and bankruptcies", ["sts_rb"]),
    (r"house price", ["prc_hpi"]),
    (r"asylum|temporary protection", ["migr_asy"]),
    (r"quarterly government (debt|deficit)|government finance", ["gov_10q"]),
    (r"government (deficit|debt)|edp", ["gov_10dd"]),
    (r"air transport - passengers", ["avia_pa"]),
    (r"monthly energy|gas statistics", ["nrg_stk"]),
    (r"electricity|energy prices", ["nrg_pc"]),
    (r"share of renewable|renewables", ["nrg_ind_ren"]),
    (r"greenhouse", ["env_air_gge", "sdg_13_10"]),
    (r"municipal waste", ["env_wasmun", "cei_wm"]),
    (r"gender pay gap", ["sdg_05_20"]),
    (r"minimum wages", ["earn_mw"]),
    (r"net earnings", ["earn_nt"]),
    (r"fertility", ["demo_find"]),
    (r"mortality and life expectancy", ["demo_mlexpec"]),
    (r"population structure", ["demo_pjan", "demo_gind"]),
    (r"acquisition of citizenship", ["migr_acq"]),
    (r"migrant population", ["migr_pop"]),
    (r"purchasing power parities", ["prc_ppp"]),
    (r"labour productivity", ["nama_10_lp"]),
    (r"labour force survey|eu labour market", ["lfs"]),
    (r"research and development", ["rd_e_gerd"]),
    (r"use of ict in households", ["isoc_ci", "isoc_sk"]),
    (r"ict usage .* enterprises", ["isoc_eb"]),
    (r"rail transport - freight and passenger|road freight|inland transport", ["tran_hv"]),
    (r"pensions", ["spr_exp"]),
    (r"sector accounts", ["nasa_10"]),
]
DESTATIS_TERMINE = [
    (r"verbraucherpreis", ["prc_hicp"]),
    (r"bruttoinlandsprodukt", ["namq_10", "nama_10", "82111"]),
    (r"baugenehmigung", ["31111", "sts_cobp"]),
    (r"baufertigstellung|wohnungsbestand", ["31121", "31111"]),
    (r"gewerbeanzeige", ["52311"]),
    (r"reallohn|nominallohn|verdienst", ["62361"]),
    (r"produktion(sindex)? im produzierenden|produktionsindex", ["sts_inpr"]),
    (r"insolvenz", ["sts_rb"]),
    (r"personenverkehr|fahrgäste|busse und bahnen", ["46181"]),
    (r"straßenverkehrsunf", ["46241"]),
    (r"pflege", ["22400"]),
    (r"schul", ["21111"]),
    (r"strom|erdgas", ["nrg_pc"]),
    (r"bevölkerung|geburten|sterbefälle", ["demo_", "12411"]),
    (r"einbürgerung", ["migr_acq"]),
    (r"schutzsuchende", ["migr_"]),
    (r"öffentliche[rn]? (haushalt|schulden|finanz)|finanzierungssaldo|staatsdefizit", ["gov_10", "81000"]),
    (r"erwerbstätig|erwerbslos|arbeitsmarkt", ["une_rt", "lfs"]),
]


def log(*a):
    print(*a, flush=True)


# ---------------- Grafiken und Quellenstand ----------------
def grafiken():
    """Alle Steckbriefe mit Quellen-Schlüsseln (Eurostat-Datensatz, GENESIS-Tabellen) und letzter Periode."""
    out = []
    for slug, g in update.specs():
        q = g.get("quelle") or {}
        if not isinstance(q, dict): q = {}
        eurostat = [q["dataset"]] if q.get("dataset") else []
        for e in (g.get("ergaenzung") or []) if isinstance(g.get("ergaenzung"), list) else []:
            if isinstance(e, dict) and e.get("dataset"): eurostat.append(e["dataset"])
        tab = str(q.get("tabelle") or "")
        codes = re.findall(r"\b\d{5}-\d{4}\b|\b\d{5}-\d{2}-\d{2}-\d(?:-B)?\b", tab)
        p = os.path.join(ROOT, "data", g["id"] + ".json")
        periode = None
        if os.path.exists(p):
            l = update.letzter(json.load(open(p, encoding="utf-8")))
            if l: periode = max((v[0] for v in l.values()), key=update.pkey)
        geaendert = datetime.date.fromtimestamp(os.path.getmtime(p)) if os.path.exists(p) else None
        if g.get("jahresvergleich"): periode = None   # x-Achse sind Monate 1..12, keine Periode
        out.append({"thema": slug, "id": g["id"], "titel": g.get("titel", g["id"]), "zeit": g.get("zeit"), "geaendert": geaendert,
                    "eurostat": eurostat, "genesis": codes, "tabelle": tab, "periode": periode})
    return out


def schluessel(p, jahr_komplett=False):
    """Periode -> Zahl (Jahr + Bruchteil). jahr_komplett: nur abgeschlossene Jahre zählen."""
    if p is None: return None
    if isinstance(p, (int, float)): return float(p)
    s = str(p).strip()
    m = re.match(r"^(\d{4})(?:-?(M|Q|S|W|-)?(\d{1,2}))?(?:-(\d{2}))?$", s)  # 2026-10, 2026-Q3, 2026-S1, 2026-11-25
    if m:
        y, art, n = int(m.group(1)), m.group(2), m.group(3)
        if not n: return float(y)
        n = int(n)
        art = {"Q": "Q", "S": "S", "W": "W"}.get(art, "M")
        teile, letzt = {"M": (12, 12), "Q": (4, 4), "S": (2, 2), "W": (52, 52)}[art]
        if jahr_komplett: return float(y if n >= letzt else y - 1)
        return y + (n - 1) / teile
    return None


def genesis_ende(t):
    """GENESIS-Zeitraum ('Januar 2003 - September 2026', '1. Quartal 2004 - 2. Quartal 2026', '2000 - 2025',
    '31.12.1995 - 31.12.2024', '1997/98 - 2025/26') -> Ende als Periodenstring 2026-09 / 2026-Q2 / 2025."""
    e = t.split(" - ")[-1].strip()
    m = re.match(r"(\d)\. Quartal (\d{4})", e)
    if m: return f"{m.group(2)}-Q{m.group(1)}"
    m = re.match(r"(\d)\. Halbjahr (\d{4})", e)
    if m: return f"{m.group(2)}-S{m.group(1)}"
    m = re.match(r"([A-Za-zäöüÄÖÜ]+) (\d{4})", e)
    if m and m.group(1) in MON_KURZ: return f"{m.group(2)}-{MON_KURZ[m.group(1)]:02d}"
    m = re.match(r"\d{2}\.\d{2}\.(\d{4})", e)
    if m: return m.group(1)
    m = re.match(r"(\d{4})/\d{2}", e)
    if m: return m.group(1)
    m = re.match(r"(\d{4})", e)
    return m.group(1) if m else None


def eurostat_toc():
    r = requests.get("https://ec.europa.eu/eurostat/api/dissemination/catalogue/toc/txt?lang=en", headers=UA, timeout=120)
    r.raise_for_status()
    toc = {}
    for z in r.text.splitlines()[1:]:
        f = re.findall(r'"([^"]*)"', z)
        if len(f) >= 7 and f[2] in ("dataset", "table"):
            toc[f[1].strip()] = {"aktualisiert": f[3], "ende": f[6]}
    return toc


def genesis_katalog(codes):
    import genesis
    out = {}
    for c in sorted(codes):
        regio = c.count("-") >= 3
        try:
            if regio:
                u, p = genesis._regio(); h = {"username": u, "password": p, **UA}; base = genesis.BASE_REGIO
            else:
                h = {"username": genesis._token(), **UA}; base = genesis.BASE
            r = requests.post(base + "catalogue/tables", headers=h, data={"selection": c, "language": "de"}, timeout=60)
            lst = r.json().get("List") or []
            if lst: out[c] = {"zeitraum": lst[0].get("Time", ""), "ende": genesis_ende(lst[0].get("Time", ""))}
            else: out[c] = {"fehler": "nicht im Katalog"}
        except Exception as e:
            out[c] = {"fehler": repr(e)[:120]}
        time.sleep(0.3)
    return out


def laden_stand():
    return json.load(open(STAND, encoding="utf-8")) if os.path.exists(STAND) else {"eurostat": {}, "genesis": {}}


def speichern_stand(st):
    os.makedirs(KAL, exist_ok=True)
    st["geaendert"] = datetime.datetime.now().isoformat(timespec="seconds")
    json.dump(st, open(STAND, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)


def vergleich(gr, toc, kat, st):
    """Grafiken, deren Quelle eine neuere Periode meldet als die Grafik zeigt (und die noch nicht gemeldet wurde)."""
    neu, fehler = [], []
    for g in gr:
        if g["periode"] is None:
            # ohne vergleichbare Periode (z. B. Jahresvergleich): Aktualisierungsdatum der Quelle gegen Datei
            for ds in g["eurostat"]:
                t = toc.get(ds)
                if not (t and g["geaendert"] and t["aktualisiert"]): continue
                ak = datetime.datetime.strptime(t["aktualisiert"], "%d.%m.%Y").date()
                if ak > g["geaendert"] and st["eurostat"].get(ds) != t["ende"]:
                    neu.append({**g, "periode": "-", "quelle": "eurostat", "code": ds, "quelle_ende": t["ende"], "aktualisiert": t["aktualisiert"]})
            continue
        jahr = g["zeit"] not in UNTERJAEHRIG and float(update.pkey(g["periode"])).is_integer()
        gk = float(update.pkey(g["periode"])) if not isinstance(g["periode"], str) else schluessel(g["periode"])
        if gk is None: gk = float(update.pkey(g["periode"]))
        for ds in g["eurostat"]:
            t = toc.get(ds)
            if not t: fehler.append(f"{g['id']}: Eurostat-Datensatz {ds} nicht im Inhaltsverzeichnis"); continue
            qk = schluessel(t["ende"], jahr_komplett=jahr)
            if qk is not None and qk > gk + 0.01 and st["eurostat"].get(ds) != t["ende"]:
                neu.append({**g, "quelle": "eurostat", "code": ds, "quelle_ende": t["ende"], "aktualisiert": t["aktualisiert"]})
        for c in g["genesis"]:
            t = kat.get(c) or {}
            if t.get("fehler"): fehler.append(f"{g['id']}: GENESIS {c} {t['fehler']}"); continue
            qk = schluessel(t.get("ende"), jahr_komplett=jahr)
            if qk is not None and qk > gk + 0.01 and st["genesis"].get(c) != t["ende"]:
                neu.append({**g, "quelle": "genesis", "code": c, "quelle_ende": t["ende"], "aktualisiert": ""})
    return neu, fehler


# ---------------- Termine ----------------
def betroffen(titel, regeln, gr):
    pref = []
    for rx, p in regeln:
        if re.search(rx, titel, re.I): pref += p
    if not pref: return None
    ids = [g["id"] for g in gr if any(any(ds.startswith(p) for p in pref) for ds in g["eurostat"]) or any(p in g["tabelle"] for p in pref)]
    return ids


def termine_eurostat(gr):
    r = requests.get("https://ec.europa.eu/eurostat/o/calendars/eventsIcal?theme=", headers=UA, timeout=120)
    r.raise_for_status()
    t = r.content.decode("utf-8", errors="replace").replace("\r\n ", "").replace("\n ", "").replace("\r\n", "\n")
    out = []
    for e in t.split("BEGIN:VEVENT")[1:]:
        d = re.search(r"DTSTART[^:]*:(\d{8})", e); s = re.search(r"\nSUMMARY:(.*)", e); k = re.search(r"\nX-CATEGORY:(.*)", e)
        if not (d and s): continue
        kat = (k.group(1) if k else "").replace("\\,", ",")
        if "Data release" not in kat and "Euro indicator" not in kat: continue
        titel = s.group(1).replace("\\,", ",").strip().strip('"').strip()
        ids = betroffen(titel, EUROSTAT_TERMINE, gr)
        if not ids: continue
        out.append({"datum": datetime.datetime.strptime(d.group(1), "%Y%m%d").date(), "quelle": "Eurostat", "titel": titel,
                    "zeitraum": "", "grafiken": ids})
    return out


def termine_destatis(gr, max_seiten=60):
    url = "https://www.destatis.de/SiteGlobals/Forms/Suche/Termine/DE/Terminsuche_Formular.html"
    def holen(seite):
        u = url if seite == 1 else url + f"?gtp=245710_list%253D{seite}"
        for versuch in range(3):
            try:
                r = requests.get(u, headers=UA, timeout=60)
                if r.status_code == 200 and 'c-result--event-preview' in r.text: return r.text
            except requests.RequestException: pass
            time.sleep(2 + 3 * versuch)
        return None
    erste = holen(1)
    if erste is None: raise RuntimeError("Destatis-Terminsuche, Seite 1 leer")
    seiten = max([int(x) for x in re.findall(r"list%253D(\d+)", erste)] or [1])
    out, fehlend = [], []
    for seite in range(1, min(seiten, max_seiten) + 1):
        text = erste if seite == 1 else holen(seite)
        if text is None: fehlend.append(seite); continue
        for b in text.split('class="c-result c-result--event-preview')[1:]:
            h = re.search(r'c-result__heading">(.*?)</h3>', b, re.S)
            unter = re.search(r"</h3>\s*<p>(.*?)</p>", b, re.S)
            bz = re.search(r"Berichtzeitraum</strong>:\s*([^<]+)", b)
            vt = re.search(r"Veröffentlichungstermin</strong>:\s*(\d{2}\.\d{2}\.\d{4})", b)
            if not (h and vt): continue
            titel = re.sub(r"(?<=[a-zäöüß])\d+\b", "", re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "", h.group(1))))).strip()
            if unter: titel += " – " + re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "", unter.group(1)))).strip()
            ids = betroffen(titel, DESTATIS_TERMINE, gr)
            if not ids: continue
            out.append({"datum": datetime.datetime.strptime(vt.group(1), "%d.%m.%Y").date(), "quelle": "Destatis", "titel": titel,
                        "zeitraum": html.unescape(bz.group(1)).strip() if bz else "", "grafiken": ids})
        time.sleep(0.5)
    if fehlend: raise RuntimeError(f"Destatis-Terminsuche: Seiten {fehlend} von {seiten} nicht geladen ({len(out)} Termine übernommen)", out)
    return out


def termine_handwerte():
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml"), encoding="utf-8"))
    out = []
    for h in cfg.get("handwerte") or []:
        d = h.get("pruefen_bis")
        if isinstance(d, str): d = datetime.date.fromisoformat(d)
        if not d: continue
        out.append({"datum": d, "quelle": "Handwert", "titel": f"{h['was']} prüfen", "zeitraum": h.get("anlass", ""),
                    "grafiken": [h.get("datei", "")]})
    return out


RHYTHMEN = [
    ("Bundesbank, EZB", "Arbeitsmarkt, Bauzinsen, Baukredite, Sparzinsen, Leitzinsen", "monatlich; Termine im Bundesbank-Kalender „Statistische Veröffentlichungstermine“", "Monatsupdate"),
    ("Kraftfahrt-Bundesamt", "Neuzulassungen nach Antrieb (FZ 10)", "monatlich, Anfang des Folgemonats", "Monatsupdate (erkennt den neuen Monat selbst)"),
    ("Bundesnetzagentur", "Ladepunkte (LIS in Zahlen)", "quartalsweise", "Monatsupdate (Stichtag wird angepasst)"),
    ("Europace", "Hauspreisindex EPX", "monatlich", "Monatsupdate"),
    ("Deutsche Bahn", "Pünktlichkeit je Monat", "monatlich, Seite zeigt 14 Monate", "Monatsupdate (schreibt fort)"),
    ("Fraunhofer ISE, Energy-Charts", "Strommix, installierte Leistung", "laufend", "Monatsupdate"),
    ("OECD", "G7-Vergleiche", "monatlich/quartalsweise, Economic Outlook im Juni und Dezember", "Monatsupdate"),
    ("Statistische Ämter (Regionalstatistik)", "Kreiskarten, Länder-BIP und -Einkommen", "jährlich; Kreis-VGR im Spätsommer/Herbst", "Datencheck erkennt neue Jahre"),
]


def ics(ev):
    z = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Faktenstand//Datenkalender//DE", "CALSCALE:GREGORIAN",
         "X-WR-CALNAME:Faktenstand Datenkalender", "X-WR-TIMEZONE:Europe/Berlin"]
    stamp = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    def esc(s): return s.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")
    for e in ev:
        uid = hashlib.md5(f"{e['datum']}{e['quelle']}{e['titel']}{e['zeitraum']}".encode()).hexdigest() + "@faktenstand"
        summ = f"{e['quelle']}: {e['titel']}" + (f" ({e['zeitraum']})" if e["zeitraum"] and e["quelle"] != "Handwert" else "")
        desc = (f"Anlass: {e['zeitraum']}\n" if e["quelle"] == "Handwert" else "") + "Betrifft: " + ", ".join(e["grafiken"])
        d1 = e["datum"].strftime("%Y%m%d"); d2 = (e["datum"] + datetime.timedelta(days=1)).strftime("%Y%m%d")
        z += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{d1}", f"DTEND;VALUE=DATE:{d2}",
              "SUMMARY:" + esc(summ), "DESCRIPTION:" + esc(desc), "TRANSP:TRANSPARENT"]
        if e["quelle"] == "Handwert":
            z += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + esc(summ), "TRIGGER:-P7D", "END:VALARM"]
        z.append("END:VEVENT")
    z.append("END:VCALENDAR")
    return "\r\n".join(z) + "\r\n"


def todoist_csv(ev):
    """Handwerte als Todoist-Import (Projekt › … › Aus CSV importieren). Fällig 7 Tage vor pruefen_bis, Deadline = pruefen_bis."""
    import csv, io
    b = io.StringIO(); w = csv.writer(b)
    w.writerow(["TYPE", "CONTENT", "DESCRIPTION", "PRIORITY", "INDENT", "AUTHOR", "RESPONSIBLE", "DATE", "DATE_LANG", "TIMEZONE",
                "DURATION", "DURATION_UNIT", "DEADLINE", "DEADLINE_LANG"])
    for e in ev:
        if e["quelle"] != "Handwert" or e["datum"] < HEUTE: continue
        faellig = max(HEUTE, e["datum"] - datetime.timedelta(days=7))
        w.writerow(["task", f"Faktenstand: {e['titel']}", f"Anlass: {e['zeitraum']}. Datei: {e['grafiken'][0]}. Ordner PRIVAT/2026-11-12_Faktenstand/03_Output/website",
                    "3", "1", "", "", faellig.isoformat(), "en", "Europe/Berlin", "", "", e["datum"].isoformat(), "en"])
    open(os.path.join(KAL, "todoist-handwerte.csv"), "w", encoding="utf-8", newline="").write(b.getvalue())


# ---------------- Ablauf ----------------
def pruefen():
    os.makedirs(KAL, exist_ok=True); os.makedirs(update.LAUF, exist_ok=True)
    gr = grafiken(); st = laden_stand(); hinweise = []
    try: toc = eurostat_toc()
    except Exception as e: toc = {}; hinweise.append(f"Eurostat-Inhaltsverzeichnis nicht abrufbar: {e!r}"[:200])
    codes = {c for g in gr for c in g["genesis"]}
    kat = genesis_katalog(codes)
    neu, fehler = vergleich(gr, toc, kat, st) if toc or kat else ([], [])
    ev = []
    for f, n in ((termine_eurostat, "Eurostat-Kalender"), (termine_destatis, "Destatis-Terminsuche")):
        try: ev += f(gr)
        except Exception as e:
            if len(e.args) > 1 and isinstance(e.args[1], list): ev += e.args[1]; hinweise.append(str(e.args[0]))
            else: hinweise.append(f"{n} nicht abrufbar: {e!r}"[:200])
    ev += termine_handwerte()
    ev = sorted({(e["datum"], e["quelle"], e["titel"], e["zeitraum"]): e for e in ev}.values(), key=lambda e: (e["datum"], e["quelle"], e["titel"]))
    jahr = [e for e in ev if HEUTE - datetime.timedelta(days=7) <= e["datum"] <= HEUTE + datetime.timedelta(days=366)]
    open(os.path.join(KAL, "datenkalender.ics"), "w", encoding="utf-8", newline="").write(ics(jahr))
    todoist_csv(ev)

    # Aufgabenliste für "aktualisieren"
    ids = sorted({n["id"] for n in neu})
    json.dump({"datum": HEUTE.isoformat(), "ids": ids, "genesis": sorted({n["code"] for n in neu if n["quelle"] == "genesis"}),
               "stand": {**{"eurostat:" + n["code"]: n["quelle_ende"] for n in neu if n["quelle"] == "eurostat"},
                         **{"genesis:" + n["code"]: n["quelle_ende"] for n in neu if n["quelle"] == "genesis"}}},
              open(os.path.join(update.LAUF, "datencheck.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # Bericht
    t = [f"# Faktenstand – Datenkalender", "", f"Stand {HEUTE:%d.%m.%Y}. Erzeugt von `website/datencheck.py`, nicht von Hand ändern.", ""]
    t += ["## Neue Daten verfügbar", ""]
    if neu:
        t += [f"{len(ids)} Grafiken zeigen eine ältere Periode, als die Quelle inzwischen anbietet.", "",
              "| Thema | Grafik | zeigt | Quelle | Quelle bis |", "|---|---|---|---|---|"]
        for n in sorted(neu, key=lambda n: (n["thema"], n["id"])):
            t.append(f"| {n['thema']} | {n['id']} | {update.periode(n['periode']) if n['periode'] != '-' else 'Abruf ' + format(n['geaendert'], '%d.%m.')} | {n['quelle']} {n['code']} | {n['quelle_ende']} |")
    else: t.append("Keine. Alle geprüften Grafiken zeigen den jüngsten Stand ihrer Quelle.")
    faellig = [e for e in ev if e["quelle"] == "Handwert" and e["datum"] <= HEUTE + datetime.timedelta(days=30)]
    t += ["", "## Handwerte, fällig in den nächsten 30 Tagen", ""]
    t += [f"- {e['datum']:%d.%m.%Y}{' (überfällig)' if e['datum'] < HEUTE else ''}: {e['titel']} ({e['zeitraum']}), Datei {e['grafiken'][0]}" for e in faellig] or ["- keine"]
    t += ["", "## Termine der nächsten 45 Tage", "", "| Datum | Quelle | Veröffentlichung | Zeitraum | Grafiken |", "|---|---|---|---|---|"]
    for e in ev:
        if HEUTE <= e["datum"] <= HEUTE + datetime.timedelta(days=45):
            g = ", ".join(e["grafiken"][:4]) + (f" und {len(e['grafiken']) - 4} weitere" if len(e["grafiken"]) > 4 else "")
            t.append(f"| {e['datum']:%a %d.%m.}".replace("Mon", "Mo").replace("Tue", "Di").replace("Wed", "Mi").replace("Thu", "Do").replace("Fri", "Fr").replace("Sat", "Sa").replace("Sun", "So") + f" | {e['quelle']} | {e['titel']} | {e['zeitraum']} | {g} |")
    t += ["", "## Quellen ohne festen Kalender", "", "| Herausgeber | Grafiken | Rhythmus | abgedeckt durch |", "|---|---|---|---|"]
    t += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in RHYTHMEN]
    if fehler or hinweise:
        t += ["", "## Hinweise", ""] + [f"- {h}" for h in hinweise + fehler]
    t += ["", f"Kalenderdatei: `datenkalender.ics` ({len(jahr)} Termine bis {(HEUTE + datetime.timedelta(days=366)):%d.%m.%Y}), in Outlook über Datei › Öffnen und exportieren › Importieren."]
    open(os.path.join(KAL, "datenkalender.md"), "w", encoding="utf-8").write("\n".join(t) + "\n")
    shutil.copy(os.path.join(KAL, "datenkalender.md"), os.path.join(update.LAUF, "datencheck.md"))
    log(f"Datencheck: {len(ids)} Grafiken mit neuen Daten, {len(faellig)} Handwerte fällig, {len(jahr)} Termine im Kalender, {len(hinweise) + len(fehler)} Hinweise.")
    for i in ids: log("  neu:", i)
    for h in hinweise: log("  HINWEIS:", h)
    return ids


def csv_hashes():
    d = os.path.join(ROOT, "content", "daten")
    return {f: hashlib.md5(open(os.path.join(d, f), "rb").read()).hexdigest() for f in os.listdir(d) if f.endswith(".csv")}


def csv_von(g):
    """Alle CSV-Dateinamen, auf die ein Steckbrief verweist."""
    if isinstance(g, str): return {os.path.basename(g)} if g.endswith(".csv") else set()
    if isinstance(g, dict): return set().union(*(csv_von(v) for v in g.values())) if g else set()
    if isinstance(g, list): return set().union(*(csv_von(v) for v in g)) if g else set()
    return set()


def aktualisieren(limit=150.0):
    import build_data
    p = os.path.join(update.LAUF, "datencheck.json")
    if not os.path.exists(p): log("Erst `python datencheck.py` ausführen."); return 0
    auf = json.load(open(p, encoding="utf-8"))
    if not auf["ids"]: log("Nichts zu tun, fertig."); return 0
    t0 = time.time(); vorher = os.path.join(update.LAUF, "vorher")
    if not os.path.exists(vorher):
        os.makedirs(vorher)
        for f in os.listdir(os.path.join(ROOT, "data")):
            if f.endswith(".json"): shutil.copy(os.path.join(ROOT, "data", f), vorher)
    fp = os.path.join(update.LAUF, "datencheck_fertig.txt")
    fertig = set(open(fp, encoding="utf-8").read().split()) if os.path.exists(fp) else set()
    if auf["genesis"] and "#quellen" not in fertig:
        log("GENESIS/Regionalstatistik hat neue Perioden, Quellen werden neu abgerufen.")
        # Quellen einzeln abrufen und nach jeder Quelle merken, damit ein neuer Aufruf dort weitermacht
        hp = os.path.join(update.LAUF, "datencheck_hashes.json")
        if os.path.exists(hp): h0 = json.load(open(hp, encoding="utf-8"))
        else:
            h0 = csv_hashes(); json.dump(h0, open(hp, "w", encoding="utf-8"))
        for f in update.quellen_liste():
            k = "#q:" + f.__name__
            if k in fertig: continue
            if time.time() - t0 > limit: log("Zeit abgelaufen, erneut aufrufen"); return 1
            try: f()
            except Exception as e: log("FEHLER Quelle", f.__name__, repr(e)[:300])
            open(fp, "a", encoding="utf-8").write(k + "\n"); fertig.add(k)
        # quellen() frischt alle CSV (z. B. KBA, Bundesbank) und teils Texte auf: deren Grafiken mit neu bauen
        geaendert = {f for f, h in csv_hashes().items() if h0.get(f) != h}
        extra = sorted({g["id"] for _, g in update.specs() if g["id"] not in auf["ids"] and csv_von(g) & geaendert})
        if extra:
            auf["ids"] += extra
            json.dump(auf, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            log("  CSV geändert, zusätzlich neu:", ", ".join(extra))
        open(fp, "a", encoding="utf-8").write("#quellen\n"); fertig.add("#quellen")
        if time.time() - t0 > limit: log("Zeit abgelaufen, erneut aufrufen"); return 1
    spec = {g["id"]: g for _, g in update.specs()}
    for i in auf["ids"]:
        if i in fertig: continue
        if time.time() - t0 > limit: break
        g = spec[i]
        try:
            d = build_data.build_sankey(g) if g.get("typ") == "sankey" else build_data.build_chart(g)
            json.dump(d, open(os.path.join(ROOT, "data", i + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
            log("  aktualisiert:", i)
        except Exception as e:
            log("FEHLER Daten", i, repr(e)[:200])
        open(fp, "a", encoding="utf-8").write(i + "\n"); fertig.add(i)
    rest = [i for i in auf["ids"] if i not in fertig]
    if rest: log(f"{len(rest)} offen, erneut aufrufen"); return 1
    st = laden_stand()
    for k, v in auf["stand"].items():
        q, c = k.split(":", 1); st.setdefault(q, {})[c] = v
    speichern_stand(st)
    log(f"Daten: {len(auf['ids'])} Grafiken erledigt, fertig. Jetzt `python update.py bauen`.")
    return 0


def stand_merken():
    """Nach einem vollen Update: aktuellen Quellenstand als verarbeitet merken."""
    gr = grafiken(); st = laden_stand()
    toc = eurostat_toc(); kat = genesis_katalog({c for g in gr for c in g["genesis"]})
    for g in gr:
        for ds in g["eurostat"]:
            if ds in toc: st["eurostat"][ds] = toc[ds]["ende"]
        for c in g["genesis"]:
            if kat.get(c, {}).get("ende"): st["genesis"][c] = kat[c]["ende"]
    speichern_stand(st); log(f"Stand gemerkt: {len(st['eurostat'])} Eurostat-Datensätze, {len(st['genesis'])} GENESIS-Tabellen.")


if __name__ == "__main__":
    a = sys.argv[1] if len(sys.argv) > 1 else "pruefen"
    if a == "pruefen": pruefen()
    elif a == "aktualisieren": sys.exit(aktualisieren(float(sys.argv[2]) if len(sys.argv) > 2 else 150.0))
    elif a == "stand": stand_merken()
    else: print(__doc__)
