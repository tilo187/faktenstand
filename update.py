"""Monatliches Update von Faktenstand.

Aufruf:
  python update.py alles              Quellen, Daten, Seite, Bericht in einem Lauf
  python update.py quellen            Destatis-Grafik-CSV, Energy-Charts, KBA
  python update.py daten [sekunden]   Eurostat und CSV nach data/*.json; bricht nach der Zeit ab
                                      (Standard 150 s) und macht beim nächsten Aufruf weiter
  python update.py bauen              Seite bauen, Prüfregeln, Bericht update/<datum>/bericht.md
  python update.py status             Wie weit ist der heutige Lauf?

Der Lauf eines Tages liegt in update/<JJJJ-MM-TT>/: vorher/ (Daten vor dem Update),
fertig.txt (erledigte Grafiken), log.txt, bericht.md. Texte werden nie automatisch geändert.
"""
import datetime, json, os, re, shutil, subprocess, sys, time, traceback
import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
HEUTE = datetime.date.today()
LAUF = os.path.join(ROOT, "update", HEUTE.isoformat())
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]

def log(*a):
    os.makedirs(LAUF, exist_ok=True)
    s = " ".join(str(x) for x in a); print(s, flush=True)
    open(os.path.join(LAUF, "log.txt"), "a", encoding="utf-8").write(s + "\n")

def specs():
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml"), encoding="utf-8"))
    for slug in cfg["themen"]:
        t = yaml.safe_load(open(os.path.join(ROOT, "content", slug + ".yaml"), encoding="utf-8"))
        for g in t["grafiken"]: yield slug, g

def ersetze(datei, alt, neu, anzahl=None):
    p = os.path.join(ROOT, "content", datei); t = open(p, encoding="utf-8").read()
    t2 = re.sub(alt, neu, t) if anzahl is None else re.sub(alt, neu, t, count=anzahl)
    if t2 != t: open(p, "w", encoding="utf-8").write(t2)
    return t2 != t

# ---------------- Quellen ----------------
def q_destatis():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "destatis_csv.py")], capture_output=True, text=True, timeout=170)
    for z in (r.stdout + r.stderr).strip().splitlines(): log("  destatis:", z)

def q_bundesbank():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "bundesbank.py")], capture_output=True, text=True, timeout=170)
    for z in (r.stdout + r.stderr).strip().splitlines(): log("  bundesbank:", z)

def q_europace():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "europace.py")], capture_output=True, text=True, timeout=170)
    for z in (r.stdout + r.stderr).strip().splitlines(): log("  europace:", z)
    ersetze("wohnen.yaml", r"(id: wohn-epx[\s\S]*?stand: )Abruf [\d.]+", r"\g<1>" + f"Abruf {HEUTE:%d.%m.%Y}", 1)

def q_regional():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "regional.py")], capture_output=True, text=True, timeout=170)
    for z in (r.stdout + r.stderr).strip().splitlines(): log("  regionalstatistik:", z)

def q_genesis():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "genesis_daten.py")], capture_output=True, text=True, timeout=170)
    for z in (r.stdout + r.stderr).strip().splitlines(): log("  genesis:", z)

def q_destatis_tabellen():
    """Krankenstand, Flächenverbrauch, Einkommensteuer nach Größenklassen, Außenhandel nach Ländern (seit 13.12.2026)."""
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "destatis_tabellen.py")], capture_output=True, text=True, timeout=170)
    for z in (r.stdout + r.stderr).strip().splitlines(): log("  destatis_tabellen:", z)
    ersetze("arbeit-und-einkommen.yaml", r"(id: arb-krankenstand[\s\S]*?stand: )Abruf [\d.]+", r"\g<1>" + f"Abruf {HEUTE:%d.%m.%Y}", 1)
    ersetze("energie-und-klima.yaml", r"(id: um-flaeche[\s\S]*?stand: )Abruf [\d.]+", r"\g<1>" + f"Abruf {HEUTE:%d.%m.%Y}", 1)
    for gid in ("wi-handel", "wi-handel-export"):
        ersetze("wirtschaft.yaml", r"(id: " + gid + r"\n[\s\S]*?stand: )Abruf [\d.]+", r"\g<1>" + f"Abruf {HEUTE:%d.%m.%Y}", 1)

def q_dwd():
    """DWD Gebietsmittel: Temperatur, heiße Tage, Niederschlag (seit 13.12.2026)."""
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "dwd.py")], capture_output=True, text=True, timeout=170)
    for z in (r.stdout + r.stderr).strip().splitlines(): log("  dwd:", z)
    for gid in ("kl-temperatur", "kl-hitze", "kl-niederschlag"):
        ersetze("energie-und-klima.yaml", r"(id: " + gid + r"\n[\s\S]*?stand: )Abruf [\d.]+", r"\g<1>" + f"Abruf {HEUTE:%d.%m.%Y}", 1)

def q_neubau_heizung():
    """Heizenergie im Neubau je Kreis (Regionaldatenbank 31121-06-01-4), Vorjahr neu abrufen (seit 13.12.2026)."""
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "neubau_heizung.py"), str(HEUTE.year - 1)], capture_output=True, text=True, timeout=170)
    for z in (r.stdout + r.stderr).strip().splitlines(): log("  neubau_heizung:", z)
    ersetze("energie-und-klima.yaml", r"(id: en-neubau-heizung\n[\s\S]*?stand: )Abruf [\d.]+", r"\g<1>" + f"Abruf {HEUTE:%d.%m.%Y}", 1)

def q_bnetza():
    """Ladesäulenregister der Bundesnetzagentur (LIS in Zahlen, quartalsweise)."""
    import bnetza
    stand = bnetza.main()   # z. B. "01. Oktober 2026"
    mon = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
    t, m, j = stand.replace(".", "").split()
    ersetze("mobilitaet.yaml", r"stand: Stichtag \d{2}\.\d{2}\.\d{4}", f"stand: Stichtag {int(t):02d}.{mon.index(m) + 1:02d}.{j}")

def q_mobilitaet():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "mobilitaet.py")], capture_output=True, text=True, timeout=170)
    for z in (r.stdout + r.stderr).strip().splitlines(): log("  mobilitaet:", z)
    ersetze("mobilitaet.yaml", r"stand: Abruf \d{2}\.\d{2}\.\d{4}", f"stand: Abruf {HEUTE:%d.%m.%Y}")

def q_bahn():
    """Pünktlichkeitswerte der Deutschen Bahn (rollierende 14 Monate, wird fortgeschrieben)."""
    import bahn
    letzter = bahn.main()   # z. B. "2026-10"
    mon = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
    ersetze("mobilitaet.yaml", r"(id: mo-db-puenktlichkeit-monat[\s\S]*?stand: )[^\n]+", r"\g<1>" + f"{mon[int(letzter[5:]) - 1]} {letzter[:4]}", 1)

def q_energycharts():
    import energycharts
    energycharts.zubau()
    n = ersetze("energie-und-klima.yaml", r"stand: Abruf \d{2}\.\d{2}\.\d{4}", f"stand: Abruf {HEUTE:%d.%m.%Y}")
    log("  energy-charts: installierte Leistung neu, Abrufdatum", "aktualisiert" if n else "unverändert")
    # Netto-Strommix: fehlendes abgeschlossenes Jahr ergänzen (ab Februar)
    p = os.path.join(ROOT, "content", "daten", "en_strommix_netto.csv")
    zeilen = open(p, encoding="utf-8").read().strip().splitlines(); letztes = int(zeilen[-1].split(";")[0])
    soll = HEUTE.year - 1 if HEUTE.month >= 2 else HEUTE.year - 2
    for y in range(letztes + 1, soll + 1):
        r = energycharts.jahr(y); kopf = zeilen[0].split(";")[1:]
        zeilen.append(f"{y};" + ";".join(str(r[c]) for c in kopf)); log("  energy-charts: Strommix", y, "ergänzt")
    open(p, "w", encoding="utf-8").write("\n".join(zeilen) + "\n")

def q_kba_monat():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "kba.py"), "monat"], capture_output=True, text=True, timeout=170)
    for z in (r.stdout + r.stderr).strip().splitlines(): log("  kba:", z)
    ersetze("mobilitaet.yaml", r"(id: mo-neuzulassungen-monat[\s\S]*?stand: )Abruf [\d.]+", r"\g<1>" + f"Abruf {HEUTE:%d.%m.%Y}", 1)
    jm = [l.split(";")[0] for l in open(os.path.join(ROOT, "content", "daten", "kba_neuzulassungen_monat.csv"), encoding="utf-8").read().strip().splitlines()[1:]][-1]
    ersetze("mobilitaet.yaml", r"(Spalte Monat, Januar 2021 bis )\w+ \d{4}", r"\g<1>" + f"{MONATE[int(jm[5:]) - 1]} {jm[:4]}", 1)

def q_kba():
    import requests, kba
    jahr, monat = None, None
    for j, m in [(HEUTE.year, mm) for mm in range(HEUTE.month - 1, 0, -1)] + [(HEUTE.year - 1, 12)]:
        r = requests.head(kba.URL.format(j=j, m=m), headers=kba.H, timeout=30, allow_redirects=True)
        if r.status_code == 200 and "html" not in r.headers.get("Content-Type", ""): jahr, monat = j, m; break
    if not jahr: log("  kba: keine neue Datei gefunden"); return
    yml = open(os.path.join(ROOT, "content", "mobilitaet.yaml"), encoding="utf-8").read()
    m0 = re.search(r"titel: Pkw-Neuzulassungen von Januar bis (\w+) nach Antrieb", yml).group(1)
    j0 = int(re.search(r"Modellreihen, \w+ (\d{4})", yml).group(1))
    if (jahr, monat) == (j0, MONATE.index(m0) + 1): log(f"  kba: Stand {m0} {j0} ist aktuell"); return
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "kba.py"), str(monat), str(jahr - 5), str(jahr)], capture_output=True, text=True, timeout=170)
    if r.returncode: log("  kba: FEHLER", r.stderr[-300:]); return
    neu = MONATE[monat - 1]
    ersetze("mobilitaet.yaml", r"(Januar bis |bis )" + m0 + r"\b", r"\g<1>" + neu)
    ersetze("mobilitaet.yaml", r"Modellreihen, " + m0 + r" " + str(j0), f"Modellreihen, {neu} {jahr}")
    ersetze("mobilitaet.yaml", r"Neuzulassungen " + str(j0) + r" bis " + neu, f"Neuzulassungen {jahr} bis {neu}")
    ersetze("mobilitaet.yaml", r"(id: mo-neuzulassungen-ytd[\s\S]*?stand: )Veröffentlicht [\d.]+", r"\g<1>" + f"Abruf {HEUTE:%d.%m.%Y}", 1)
    log(f"  kba: auf Januar bis {neu} {jahr} umgestellt (Titel, Quelle, Text). Texte prüfen.")

def quellen_liste():
    return (q_destatis, q_bundesbank, q_europace, q_regional, q_genesis, q_destatis_tabellen, q_dwd, q_neubau_heizung, q_bnetza, q_mobilitaet, q_bahn, q_energycharts, q_kba, q_kba_monat)

def quellen():
    for f in quellen_liste():
        try: f()
        except Exception as e: log("FEHLER Quelle", f.__name__, repr(e)[:300])

# ---------------- Daten ----------------
def daten(limit=150.0):
    import build_data
    t0 = time.time(); vorher = os.path.join(LAUF, "vorher")
    if not os.path.exists(vorher):
        os.makedirs(vorher); n = 0
        for f in os.listdir(os.path.join(ROOT, "data")):
            if f.endswith(".json"): shutil.copy(os.path.join(ROOT, "data", f), vorher); n += 1
        log("Sicherung vorher:", n, "Dateien")
    fp = os.path.join(LAUF, "fertig.txt")
    fertig = set(open(fp, encoding="utf-8").read().split()) if os.path.exists(fp) else set()
    alle = [g for _, g in specs()]; offen = [g for g in alle if g["id"] not in fertig]
    for g in offen:
        if time.time() - t0 > limit: break
        try:
            d = build_data.build_sankey(g) if g.get("typ") == "sankey" else build_data.build_chart(g)
            json.dump(d, open(os.path.join(ROOT, "data", g["id"] + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
        except Exception as e:
            log("FEHLER Daten", g["id"], repr(e)[:200])
        open(fp, "a", encoding="utf-8").write(g["id"] + "\n"); fertig.add(g["id"])
    rest = len([g for g in alle if g["id"] not in fertig])
    log(f"Daten: {len(alle) - rest} von {len(alle)} erledigt" + (f", {rest} offen, erneut aufrufen" if rest else ", fertig"))
    return rest

# ---------------- Bauen und Bericht ----------------
def letzter(d):
    y = d.get("years") or []
    v = (d.get("values") or {}).get("nominal") or {}
    out = {}
    for c, a in v.items():
        for i in range(len(a) - 1, -1, -1):
            if a[i] is not None: out[c] = (y[i], a[i]); break
    return out

def pkey(x):
    if isinstance(x, str):
        t = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", x)   # Stichtag, z. B. Swapkurve
        if t: return int(t.group(3)) + (int(t.group(2)) - 1) / 12 + (int(t.group(1)) - 1) / 372
        m = re.match(r"(\d{4})(?:-S([12]))?", x); return int(m.group(1)) + (0.5 * (int(m.group(2)) - 1) if m.group(2) else 0)
    return float(x)

def periode(p):
    if isinstance(p, float) and p != int(p):
        f = (p - int(p)) * 4
        if abs(f - round(f) - 0.004) < 1e-6: return f"Q{int(round((p - int(p)) * 4)) + 1}/{int(p)}"
        return f"{int(round((p - int(p)) * 12)) + 1:02d}/{int(p)}"
    return str(p)

def bauen():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "build_site.py")], capture_output=True, text=True, timeout=170)
    ausgabe = (r.stdout + r.stderr).strip()
    log("Seite gebaut" if r.returncode == 0 else "FEHLER beim Bauen"); log(ausgabe)
    vorher = os.path.join(LAUF, "vorher"); neu, geaendert, gleich = [], [], 0
    for slug, g in specs():
        p1 = os.path.join(vorher, g["id"] + ".json"); p2 = os.path.join(ROOT, "data", g["id"] + ".json")
        if not os.path.exists(p2): continue
        b = letzter(json.load(open(p2, encoding="utf-8")))
        a = letzter(json.load(open(p1, encoding="utf-8"))) if os.path.exists(p1) else {}
        pa = max((v[0] for v in a.values()), default=None, key=pkey)
        pb = max((v[0] for v in b.values()), default=None, key=pkey)
        rev = sum(1 for c in b if c in a and a[c][0] == b[c][0] and abs(a[c][1] - b[c][1]) > 1e-9)
        if pa != pb: neu.append(f"| {slug} | {g['id']} | {periode(pa)} | {periode(pb)} |")
        elif rev: geaendert.append(f"| {slug} | {g['id']} | {rev} Reihen revidiert |")
        else: gleich += 1
    fehler = [z for z in open(os.path.join(LAUF, "log.txt"), encoding="utf-8").read().splitlines() if "FEHLER" in z or "HINWEIS" in z or "Texte prüfen" in z]
    falsch = [z.strip() for z in ausgabe.splitlines() if "PRÜFUNG FEHLGESCHLAGEN" in z]
    platz = ausgabe.split("PLATZHALTER-PROBLEME:")[1].strip().splitlines() if "PLATZHALTER-PROBLEME:" in ausgabe else []
    hand = [z.strip().replace("HANDWERT FÄLLIG:", "Handwert prüfen:") for z in ausgabe.splitlines() if z.startswith("HANDWERT FÄLLIG")]
    t = [f"# Update-Bericht {HEUTE:%d.%m.%Y}", ""]
    t.append(f"{len(neu)} Grafiken mit neuer Periode, {len(geaendert)} mit revidierten Werten, {gleich} unverändert.")
    t.append(f"Prüfregeln: {'alle stimmen' if not falsch else str(len(falsch)) + ' Aussagen stimmen nicht mehr'}. Platzhalter-Probleme: {len(platz)}.")
    t += ["", "## Zu tun", ""]
    t += [f"- {z.replace('PRÜFUNG FEHLGESCHLAGEN:', 'Textaussage prüfen:').strip()}" for z in falsch]
    t += [f"- Platzhalter: {z.strip()}" for z in platz]
    t += [f"- {z.strip()}" for z in fehler]
    t += [f"- {z}" for z in hand]
    if not (falsch or platz or fehler or hand): t.append("- nichts")
    if neu: t += ["", "## Neue Perioden", "", "| Thema | Grafik | vorher | jetzt |", "|---|---|---|---|"] + neu
    if geaendert: t += ["", "## Revisionen ohne neue Periode", "", "| Thema | Grafik | Änderung |", "|---|---|---|"] + geaendert
    open(os.path.join(LAUF, "bericht.md"), "w", encoding="utf-8").write("\n".join(t) + "\n")
    log("Bericht:", os.path.relpath(os.path.join(LAUF, "bericht.md"), ROOT))
    return 0 if r.returncode == 0 else 1

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "quellen": quellen()
    elif cmd == "daten": sys.exit(0 if daten(float(sys.argv[2]) if len(sys.argv) > 2 else 150) == 0 else 3)
    elif cmd == "bauen": sys.exit(bauen())
    elif cmd == "alles":
        quellen()
        while daten(10 ** 9): pass
        sys.exit(bauen())
    else:
        fp = os.path.join(LAUF, "fertig.txt"); n = len(open(fp).read().split()) if os.path.exists(fp) else 0
        print(f"Lauf {HEUTE}: {n} Grafiken erledigt, Bericht {'vorhanden' if os.path.exists(os.path.join(LAUF, 'bericht.md')) else 'fehlt'}")
