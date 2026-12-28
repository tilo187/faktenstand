"""Tabellen von www.destatis.de (HTML) und GENESIS-Außenhandel, seit 13.12.2026.
Aufruf: python pipeline/destatis_tabellen.py
- Krankenstand (Indikatoren Qualität der Arbeit, interaktive Grafik mit Datentabelle) -> arb_krankenstand.csv
- Anstieg der Siedlungs- und Verkehrsfläche, gleitender Vierjahresdurchschnitt (Tabelle anstieg-suv2) -> um_flaeche.csv
- Lohn- und Einkommensteuer nach Größenklassen des Gesamtbetrags der Einkünfte (Tabelle gde) -> fin_est_anteil_steuer.csv, fin_est_anteil_pflichtige.csv
- Außenhandel nach Ländern (GENESIS 51000-0003), Ausfuhr plus Einfuhr in Mrd. EUR -> wi_handel_umsatz.csv, wi_handel_export.csv"""
import io, os, re, sys, requests
import pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
ROOT = os.path.join(os.path.dirname(__file__), "..")
DATEN = os.path.join(ROOT, "content", "daten")
H = {"User-Agent": "Mozilla/5.0 (Faktenstand-Pipeline)"}
URL = {
    "krankenstand": "https://www.destatis.de/DE/Themen/Arbeit/Arbeitsmarkt/Indikatoren-Qualitaet-Arbeit/Dimension-2/_Interaktiv/2-4-krankenstand.html?showChartData=1",
    "flaeche": "https://www.destatis.de/DE/Themen/Branchen-Unternehmen/Landwirtschaft-Forstwirtschaft-Fischerei/Flaechennutzung/Tabellen/anstieg-suv2.html",
    "est": "https://www.destatis.de/DE/Themen/Staat/Steuern/Lohnsteuer-Einkommensteuer/Tabellen/gde.html",
}

def zahl(s):
    s = str(s).replace("\xa0", "").replace(" ", "").replace(" ", "")
    if s in ("", "/", "-", "–", ".", "x", "nan"): return None
    return float(s.replace(".", "").replace(",", ".")) if "," in s else float(s)

def tabellen(name):
    r = requests.get(URL[name], headers=H, timeout=60); r.raise_for_status()
    return pd.read_html(io.StringIO(r.text), thousands=None, decimal="#")   # Zahlen als Text, Umrechnung über zahl()

def schreibe(name, df, fmt):
    p = os.path.join(DATEN, name); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    neu = df.to_csv(sep=";", float_format=fmt); open(p, "w", encoding="utf-8").write(neu)
    print(("geändert " if neu != alt else "gleich   ") + name, "letzte Zeile:", df.index[-1])

def krankenstand():
    t = [x for x in tabellen("krankenstand") if x.shape[1] == 2][0]
    t.columns = ["jahr", "DE"]; t["jahr"] = t.jahr.astype(str).str[:4]; t["DE"] = t.DE.map(zahl)
    t = t.dropna().set_index("jahr")
    if t.index[0] > "1991" or len(t) < 30: raise RuntimeError(f"Krankenstand unerwartet: {t.index[0]}–{t.index[-1]}")
    schreibe("arb_krankenstand.csv", t, "%.1f")

def flaeche():
    t = tabellen("flaeche")[0]; t = t.iloc[:, :5].copy(); t.columns = ["zeitraum", "SUV", "WOHN", "SPORT", "VERKEHR"]
    t = t[t.zeitraum.astype(str).str.fullmatch(r"\d{4} bis \d{4}")]
    t["jahr"] = t.zeitraum.str[-4:]
    for c in ["SUV", "WOHN", "SPORT", "VERKEHR"]: t[c] = t[c].map(zahl)
    t = t.set_index("jahr")[["SUV", "WOHN", "SPORT", "VERKEHR"]]
    if t.SUV.isna().any(): raise RuntimeError("Fläche: Gesamtwert fehlt")
    schreibe("um_flaeche.csv", t, "%.0f")

KLASSEN = [  # Untergrenze in Euro -> Gruppe
    (0, "U20"), (20000, "U40"), (40000, "U60"), (60000, "U125"), (125000, "U250"), (250000, "U1M"), (1000000, "M1")]
def est():
    t = tabellen("est")[0]; t = t.iloc[:, :7].copy(); t.columns = ["klasse", "stpfl", "stpfl_p", "gde", "gde_p", "est", "est_p"]
    t = t[t.klasse.astype(str).str.contains(r"^\d[\d\s\xa0\u202f]*\s(?:bis|oder)", regex=True)].copy()
    t["von"] = t.klasse.str.extract(r"^([\d\s\xa0 ]+?)\s*(?:bis|oder)")[0].map(lambda s: zahl(s))
    for c in ["stpfl", "est"]: t[c] = t[c].map(zahl)
    t["g"] = t.von.map(lambda v: [g for u, g in KLASSEN if v >= u][-1])
    s = t.groupby("g")[["stpfl", "est"]].sum()
    s = s.reindex([g for _, g in KLASSEN])
    if abs(s.sum().est / t.est.sum() - 1) > 1e-9 or s.isna().any().any(): raise RuntimeError("ESt: Gruppen unvollständig")
    r = requests.get(URL["est"], headers=H, timeout=60).text
    m = re.search(r"Einkommensteuerstatistik (\d{4})", r.replace("\u00ad", "").replace("&shy;", ""))
    jahr = m.group(1) if m else None
    if not jahr: raise RuntimeError("ESt: Berichtsjahr nicht gefunden")
    a = (s.est / s.est.sum() * 100).round(1).to_frame(jahr).T; a.index.name = "jahr"
    b = (s.stpfl / s.stpfl.sum() * 100).round(1).to_frame(jahr).T; b.index.name = "jahr"
    schreibe("fin_est_anteil_steuer.csv", a, "%.1f"); schreibe("fin_est_anteil_pflichtige.csv", b, "%.1f")
    print("  ESt", jahr, "Steuerpflichtige", int(s.stpfl.sum()), "Steuer Tsd. EUR", int(s.est.sum()))

PARTNER = {"Vereinigte Staaten von Amerika": "US", "China": "CN", "Niederlande": "NL", "Frankreich": "FR", "Polen": "PL",
           "Italien": "IT", "Österreich": "AT", "Schweiz": "CH", "Vereinigtes Königreich": "UK", "Belgien (ab 1999)": "BE", "Tschechien (ab 1993)": "CZ"}
def handel():
    import genesis
    # Jeder Fünfjahresblock dauert bei GENESIS rund 30 Sekunden. Ältere Blöcke ändern sich kaum und werden nur
    # vierteljährlich neu geholt, damit der Lauf unter dem Zeitlimit von update.py (170 s) bleibt.
    jetzt = int(pd.Timestamp.now().year)
    teile = [genesis.tabelle("51000-0003", startyear=str(a), endyear=str(a + 4), maxalter_h=20 if a + 4 >= jetzt - 2 else 24 * 90)
             for a in range(2000, jetzt, 5)]
    df = pd.concat(teile, ignore_index=True)
    land = df["2_variable_attribute_label"]
    df["k"] = land.map(PARTNER)
    unbekannt = [k for k in PARTNER if not (land == k).any()]
    if unbekannt: raise RuntimeError(f"Außenhandel: Länder fehlen {unbekannt}")
    df = df[df.k.notna() & df.value_variable_label.isin(["Ausfuhr: Wert", "Einfuhr: Wert"])].copy()
    df["v"] = pd.to_numeric(df.value, errors="coerce") / 1e6   # Tsd. EUR -> Mrd. EUR
    w = df.pivot_table(index="time", columns=["value_variable_label", "k"], values="v", aggfunc="sum")
    aus, ein = w["Ausfuhr: Wert"], w["Einfuhr: Wert"]
    u = (aus + ein).round(1); u.index.name = "jahr"; u = u[list(PARTNER.values())]
    schreibe("wi_handel_umsatz.csv", u, "%.1f")
    e = aus.round(1)[list(PARTNER.values())]; e.index.name = "jahr"
    schreibe("wi_handel_export.csv", e, "%.1f")
    print("  Rang Umsatz", u.index[-1], u.iloc[-1].sort_values(ascending=False).head(5).to_dict())

if __name__ == "__main__":
    fehler = 0
    for f in (krankenstand, flaeche, est, handel):
        try: f()
        except Exception as e: fehler += 1; print("FEHLER destatis_tabellen", f.__name__, repr(e)[:300])
    sys.exit(1 if fehler else 0)
