"""Bundesnetzagentur, Ladesäulenregister: „Ladeinfrastruktur (LIS) in Zahlen“ (XLSX, quartalsweise seit 2017).
Schreibt
  content/daten/bnetza_ladepunkte.csv      Normal- und Schnellladepunkte, Stand je Quartalsende (Stichtag 1.1. -> Q4 des Vorjahres)
  content/daten/bnetza_eauto_je_lp.csv     Elektro-Pkw (Eurostat road_eqs_carpda, Jahresende) je öffentlichem Ladepunkt
  content/daten/bnetza_lp_kreise.csv       Ladepunkte je 10.000 Einwohner nach Kreisen (NUTS 3), Jahresende + jüngster Stand
  content/daten/bnetza_lp_kreise_namen.csv
Aufruf: python pipeline/bnetza.py"""
import io, os, re, sys, time, datetime as dt
import pandas as pd, requests, openpyxl
sys.path.insert(0, os.path.dirname(__file__))
ROOT = os.path.join(os.path.dirname(__file__), "..")
DATEN = os.path.join(ROOT, "content", "daten")
SEITE = "https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/Ladesaeulenkarte/start.html"
URL = "https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/_DL/Ladesaeuleninfrastruktur.xlsx?__blob=publicationFile"
H = {"User-Agent": "Mozilla/5.0 (Faktenstand-Pipeline)"}
CACHE = os.path.join(ROOT, "cache", "bnetza_lis.xlsx")

def _laden(maxalter_h=24):
    if os.path.exists(CACHE) and time.time() - os.path.getmtime(CACHE) < maxalter_h * 3600:
        return open(CACHE, "rb").read()
    r = requests.get(URL, headers=H, timeout=120); r.raise_for_status()
    if r.content[:2] != b"PK": raise RuntimeError("BNetzA: keine XLSX-Datei erhalten")
    os.makedirs(os.path.dirname(CACHE), exist_ok=True); open(CACHE, "wb").write(r.content)
    return r.content

def _quartal(d):
    """Stichtag (1. eines Quartals) -> Label des abgelaufenen Quartals, z. B. 2017-01-01 -> 2016-Q4."""
    v = d - dt.timedelta(days=1)
    return f"{v.year}-Q{(v.month - 1) // 3 + 1}"

def _blatt(wb, start):
    return wb[next(n for n in wb.sheetnames if n.startswith(start))]

def _stand(wb):
    for row in _blatt(wb, "3.1").iter_rows(values_only=True):
        for c in row:
            if isinstance(c, str) and c.startswith("Stand:"): return c.replace("Stand:", "").strip()

def zeitreihe(wb):
    ws = _blatt(wb, "3.1"); rows = [list(r) for r in ws.iter_rows(values_only=True)]
    kopf = next(r for r in rows if "Anzahl Ladepunkte" in r)
    i0 = kopf.index("Anzahl Ladepunkte")
    daten = [(j, c) for j, c in enumerate(kopf) if isinstance(c, dt.datetime)]
    def zeile(name):
        r = next(r for r in rows if r[i0] == name); return {_quartal(c): r[j] for j, c in daten if r[j] is not None}
    nlp, slp, ges = zeile("Normalladepunkte"), zeile("Schnellladepunkte"), zeile("Ladepunkte insgesamt")
    df = pd.DataFrame({"NLP": nlp, "SLP": slp}).sort_index(); df.index.name = "jahr"
    assert all(abs(df.NLP[k] + df.SLP[k] - ges[k]) < 1 for k in df.index), "NLP + SLP != insgesamt"
    return df.astype(int)

def _norm_bnetza(t):
    t = t.strip()
    for vor, typ in (("Kreisfreie Stadt ", "s"), ("Stadtkreis ", "s"), ("Landkreis ", "l"), ("Kreis ", "l")):
        if t.startswith(vor): n = t[len(vor):]; break
    else: n, typ = t, "l"
    n = n.lower().replace("ß", "ss")
    n = re.sub(r"[^a-zäöüé0-9 ]", " ", n); n = re.sub(r"\s+", " ", n).strip()
    return n, typ

# BNetzA-Namen, die sich nicht über den Namen zuordnen lassen -> AGS
SONDER_BNETZA = {"Landkreis Regionalverband Saarbrücken": "10041", "Landkreis Rostock": "13072",
                 "Kreisfreie Stadt Hanau": "06435"}   # Hanau seit 1.1.2026 kreisfrei, Bevölkerung und NUTS 3 noch im Main-Kinzig-Kreis

def kreise(wb):
    """Ladepunkte gesamt je Kreis zu jedem Stichtag: DataFrame Zeilen Kreisname, Spalten Stichtag."""
    ws = _blatt(wb, "4.3"); rows = [list(r) for r in ws.iter_rows(values_only=True)]
    ki = next(i for i, r in enumerate(rows) if "Kreise und kreisfreie Städte" in r)
    kopf, sub = rows[ki], rows[ki + 1]
    nc = kopf.index("Kreise und kreisfreie Städte")
    spalten = {}
    for j, c in enumerate(kopf):
        if isinstance(c, dt.datetime):
            g = next(k for k in range(j, j + 3) if sub[k] == "gesamt"); spalten[c] = g
    out = {}
    for r in rows[ki + 2:]:
        n = r[nc]
        if not isinstance(n, str) or n.strip() in ("", "Summe"): continue
        out[n.strip()] = {c: r[g] for c, g in spalten.items()}
    return pd.DataFrame(out).T

def lp_kreise(wb, stand_label):
    import genesis, regional
    k = kreise(wb)
    bev = genesis.tabelle("12411-01-01-4", regio=True, startyear="2016")
    bev = bev[(bev["1_variable_attribute_code"].str.len() == 5) & (bev["2_variable_attribute_label"] == "Insgesamt")].copy()
    bev["v"] = pd.to_numeric(bev["value"], errors="coerce"); bev["jahr"] = bev.time.str[:4].astype(int)
    aktuell = bev[(bev.jahr == bev.jahr.max()) & bev.v.notna()]
    lab = aktuell.drop_duplicates("1_variable_attribute_code").set_index("1_variable_attribute_code")["1_variable_attribute_label"]
    idx = {}
    for a, l in lab.items(): idx.setdefault(regional._norm(l), []).append(a)
    zu, fehl = {}, []
    for n in k.index:
        if n in SONDER_BNETZA: zu[n] = SONDER_BNETZA[n]; continue
        key = _norm_bnetza(n); c = idx.get(key) or idx.get((key[0], "l" if key[1] == "s" else "s"))
        if c and len(c) == 1: zu[n] = c[0]
        else: fehl.append(n)
    if fehl: raise RuntimeError(f"BNetzA-Kreise ohne AGS: {fehl}")
    doppelt = pd.Series(zu).value_counts(); doppelt = doppelt[doppelt > 1]
    if len(doppelt) and set(doppelt.index) != {"06435"}: raise RuntimeError(f"BNetzA-Kreise: doppelte AGS {list(doppelt.index)}")
    jahr = bev.jahr.max()
    mp = regional._zuordnung(aktuell, jahr)   # AGS -> NUTS 3
    ew = bev.pivot_table(index="jahr", columns="1_variable_attribute_code", values="v", aggfunc="first")
    stichtage = sorted(k.columns)
    letzter = stichtage[-1]
    # Elektro-Pkw je Kreis (Bestand 1.1. = Jahresende Vorjahr), Hanau (06415) wie oben zum Main-Kinzig-Kreis
    kb = genesis.tabelle("46251-02-01-4", regio=True, startyear="2017")
    kb = kb[(kb["1_variable_attribute_code"].str.len() == 5) & (kb["2_variable_attribute_label"] == "Elektro")].copy()
    kb["v"] = pd.to_numeric(kb["value"], errors="coerce"); kb["jahr"] = kb.time.str[:4].astype(int) - 1
    kb["ags"] = kb["1_variable_attribute_code"].replace({"06415": "06435"})
    ea = kb.groupby(["jahr", "ags"]).v.sum(min_count=1).unstack()
    zeilen, zeilen_ea = {}, {}
    for s in stichtage:
        if s.month == 1 and s.day == 1: j = s.year - 1           # Stand 1.1. = Jahresende Vorjahr
        elif s == letzter: j = s.year                            # jüngster Stand (unterjährig)
        else: continue
        if j < 2017: continue
        ewj = ew.loc[min(j, ew.index.max())]
        lp = pd.Series([k.at[n, s] for n in k.index], index=[zu[n] for n in k.index], dtype=float).groupby(level=0).sum()
        if len(set(lp.index) - set(ewj.index)): raise RuntimeError("AGS ohne Bevölkerung")
        w = (lp / ewj[lp.index] * 10000)
        z = {mp[a]: round(v, 1) for a, v in w.items() if a in mp}
        z["DE"] = round(lp.sum() / ewj[lp.index].sum() * 10000, 1)
        zeilen[j] = z
        if ea.index.min() <= j:
            eaj = ea.loc[min(j, ea.index.max())].reindex(lp.index)
            w2 = lp / eaj * 100
            z2 = {mp[a]: round(v, 1) for a, v in w2.items() if a in mp and pd.notna(v)}
            z2["DE"] = round(lp.sum() / eaj.sum() * 100, 1)
            zeilen_ea[j] = z2
    w = pd.DataFrame(zeilen).T.sort_index(); w.index.name = "jahr"
    w.to_csv(os.path.join(DATEN, "bnetza_lp_kreise.csv"), sep=";", float_format="%.1f")
    w2 = pd.DataFrame(zeilen_ea).T.sort_index().reindex(columns=w.columns); w2.index.name = "jahr"
    w2.to_csv(os.path.join(DATEN, "bnetza_lp_kreise_je_eauto.csv"), sep=";", float_format="%.1f")
    print("bnetza_lp_kreise_je_eauto.csv", f"{w2.index.min()}–{w2.index.max()}", "DE", w2["DE"].to_dict())
    nm = pd.DataFrame({"geo": [mp[a] for a in mp], "name": [regional.kurzname(lab[a]) for a in mp]})
    nm.loc[len(nm)] = ["DE", "Deutschland"]
    nm.to_csv(os.path.join(DATEN, "bnetza_lp_kreise_namen.csv"), sep=";", index=False)
    print("bnetza_lp_kreise.csv", f"{w.index.min()}–{w.index.max()}", len(mp), "Kreise, jüngster Stand", letzter.date(), "DE", w["DE"].iloc[-1])

def eauto_je_lp(df):
    from eurostat import fetch
    d, _ = fetch("road_eqs_carpda", {"geo": "DE", "unit": "NR", "leg_form": "TOTAL", "mot_nrg": ["ELC", "ELC_PET_PI", "ELC_DIE_PI"], "sinceTimePeriod": "2016"})
    d["year"] = d.time.astype(int)
    bev = d[d.mot_nrg == "ELC"].set_index("year").value
    phev = d[d.mot_nrg != "ELC"].groupby("year").value.sum()
    q4 = df[df.index.str.endswith("Q4")].copy(); q4.index = q4.index.str[:4].astype(int)
    lp = q4.NLP + q4.SLP
    out = pd.DataFrame({"BEV": (bev / lp).round(1), "STECKER": ((bev + phev) / lp).round(1)}).dropna()
    out.index.name = "jahr"
    out.to_csv(os.path.join(DATEN, "bnetza_eauto_je_lp.csv"), sep=";", float_format="%.1f")
    print("bnetza_eauto_je_lp.csv", f"{out.index.min()}–{out.index.max()}", out.iloc[-1].to_dict())

def main():
    wb = openpyxl.load_workbook(io.BytesIO(_laden()), data_only=True)
    stand = _stand(wb)
    df = zeitreihe(wb)
    p = os.path.join(DATEN, "bnetza_ladepunkte.csv"); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    neu = df.to_csv(sep=";"); open(p, "w", encoding="utf-8").write(neu)
    print(("geändert " if neu != alt else "gleich   ") + "bnetza_ladepunkte.csv", df.index[0], "–", df.index[-1], df.iloc[-1].to_dict(), "Stand", stand)
    eauto_je_lp(df)
    lp_kreise(wb, stand)
    return stand

if __name__ == "__main__":
    main()
