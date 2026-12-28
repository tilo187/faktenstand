"""Tabellen aus GENESIS-Online (Destatis, Token in .zugangsdaten/genesis-token.txt, Host genesis.destatis.de).
Aufruf: python pipeline/genesis_daten.py
- BIP je Einwohner der Länder: 82111-0010 (BIP nominal) durch 12411-0042 (durchschnittliche Bevölkerung) -> reg_bip_laender.csv
- Staatsausgaben nach Aufgabenbereichen: 81000-0413 (COFOG, Mrd. EUR) durch BIP 82111-0001 -> erg_fin-aufgaben.csv (Ergänzung zu Eurostat)
- Gewerbeanzeigenstatistik 52311-0010: Neugründungen nach Art, Monate -> fo_gewerbe_monat.csv, fo_gewerbe_jahr.csv"""
import os, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import genesis

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATEN = os.path.join(ROOT, "content", "daten")
MON = {"Januar": 1, "Februar": 2, "März": 3, "April": 4, "Mai": 5, "Juni": 6, "Juli": 7, "August": 8, "September": 9, "Oktober": 10, "November": 11, "Dezember": 12}
ART = {"Betriebsgründung (Hauptniederlassung)": "HAUPT", "Betriebsgründung (Zweigniederl./unselbst.Zweigst.)": "ZWEIG",
       "Sonstige Neugründung (Nebenerwerb)": "NEBEN", "Sonstige Neugründung (Übrige)": "KLEIN"}

def schreibe(name, df):
    p = os.path.join(DATEN, name); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    neu = df.to_csv(sep=";", float_format="%.0f"); open(p, "w", encoding="utf-8").write(neu)
    print(("geändert " if neu != alt else "gleich   ") + name, "letzte Zeile:", df.index[-1])

NUTS = {"01": "DEF", "02": "DE6", "03": "DE9", "04": "DE5", "05": "DEA", "06": "DE7", "07": "DEB", "08": "DE1",
        "09": "DE2", "10": "DEC", "11": "DE3", "12": "DE4", "13": "DE8", "14": "DED", "15": "DEE", "16": "DEG"}

def bip_laender():
    """BIP je Einwohner nach Bundesland, nominal: BIP (VGR der Länder, 82111-0010) / durchschnittliche Bevölkerung (12411-0042).
    Neuere Jahre als bei Eurostat (dort 2024). Deutschland = Summe der Länder / Summe der Bevölkerung."""
    b = genesis.tabelle("82111-0010", startyear="2000", maxalter_h=0); b["v"] = pd.to_numeric(b.value, errors="coerce")
    b = b.pivot_table(index="time", columns="1_variable_attribute_code", values="v", aggfunc="first")
    p = genesis.tabelle("12411-0042", startyear="2000", maxalter_h=0)
    p = p[(p["2_variable_attribute_label"] == "Insgesamt") & (p["3_variable_attribute_label"] == "Insgesamt")].copy()
    p["v"] = pd.to_numeric(p.value, errors="coerce")
    p = p.pivot_table(index="time", columns="1_variable_attribute_code", values="v", aggfunc="first")
    idx = b.index.intersection(p.index); b, p = b.loc[idx], p.loc[idx]
    pk = (b * 1e6 / p)
    pk["DE"] = b.sum(axis=1) * 1e6 / p.sum(axis=1)
    pk = pk.rename(columns=NUTS)[list(NUTS.values()) + ["DE"]].round(0); pk.index.name = "jahr"
    pk.to_csv(os.path.join(DATEN, "reg_bip_laender.csv"), sep=";", float_format="%.0f")
    print("reg_bip_laender.csv", f"{pk.index.min()}–{pk.index.max()}")

def cofog():
    """Staatsausgaben nach COFOG-Hauptgruppen in % des BIP für 2024 und 2025 (Ergänzung zur Eurostat-Reihe, die bis zum Vorjahr reicht)."""
    num = lambda x: pd.to_numeric(x.astype(str).str.replace(".", "", regex=False).str.replace(",", "."), errors="coerce")
    c = genesis.tabelle("81000-0413", startyear="2024", maxalter_h=0); c["v"] = num(c.value)
    k = c["2_variable_attribute_code"].astype(str); c = c[k.str.fullmatch(r"COFOG-\d\d")].copy()
    c["gf"] = "GF" + c["2_variable_attribute_code"].str[-2:]
    g = genesis.tabelle("82111-0001", startyear="2024", maxalter_h=0); g["v"] = num(g.value)
    bip = g.groupby("time").v.first() / 1000        # Mrd. EUR
    w = c.pivot_table(index="time", columns="gf", values="v", aggfunc="first")
    if w.isna().any().any() or w.shape[1] != 10: raise RuntimeError("COFOG-Hauptgruppen unvollständig")
    pct = (w.div(bip, axis=0) * 100).round(2); pct.index.name = "jahr"
    pct.to_csv(os.path.join(DATEN, "erg_fin-aufgaben.csv"), sep=";", float_format="%.2f")
    print("erg_fin-aufgaben.csv", list(pct.index), "Summe", pct.sum(axis=1).round(1).to_dict())

def gewerbe():
    df = genesis.tabelle("52311-0010", startyear="2003")
    df["m"] = df["1_variable_attribute_label"].map(MON); df["k"] = df["3_variable_attribute_label"].map(ART)
    df["v"] = pd.to_numeric(df["value"], errors="coerce")
    w = df.pivot_table(index=["time", "m"], columns="k", values="v", aggfunc="sum").sort_index()
    w = w[(w.fillna(0).sum(axis=1)) > 0]   # künftige Monate stehen als 0 in der Tabelle
    out = pd.DataFrame({"BETRIEB": w.HAUPT + w.ZWEIG, "NEBEN": w.NEBEN, "KLEIN": w.KLEIN})
    out.index = [f"{t}-{m:02d}" for t, m in out.index]; out.index.name = "jahr"
    schreibe("fo_gewerbe_monat.csv", out[out.index >= "2015-01"])
    j = out.copy(); j["y"] = [i[:4] for i in j.index]
    n = j.groupby("y").size(); jahr = j.groupby("y")[["BETRIEB", "NEBEN", "KLEIN"]].sum()
    jahr = jahr[n.reindex(jahr.index) == 12]; jahr.index.name = "jahr"
    schreibe("fo_gewerbe_jahr.csv", jahr)

PARTEIEN = {  # GENESIS-Bezeichnung -> Kurzname; übrige Parteien als "Sonstige"
    "Christlich Demokratische Union Deutschlands": "CDU", "Christlich-Soziale Union in Bayern e.V.": "CSU",
    "Sozialdemokratische Partei Deutschlands": "SPD", "Alternative für Deutschland": "AfD",
    "BÜNDNIS 90/DIE GRÜNEN": "Grüne", "Freie Demokratische Partei": "FDP", "Die Linke": "Linke", "DIE LINKE": "Linke",
    "Bündnis Sahra Wagenknecht": "BSW"}

def num(x): return pd.to_numeric(x.astype(str).str.replace(".", "", regex=False).str.replace(",", "."), errors="coerce")

def wahlen():
    """Bundestagswahlen ab 2013: Zweitstimmenanteile (14111-0002) und Wahlbeteiligung (14111-0001)."""
    df = genesis.tabelle("14111-0002", startyear="1949", maxalter_h=0)
    z = df[df.value_variable_code == "WAHL07"].copy(); z["v"] = num(z.value)
    z["jahr"] = z.time.str[:4]; z["p"] = z["2_variable_attribute_label"].map(PARTEIEN).fillna("Sonstige")
    w = z.pivot_table(index="jahr", columns="p", values="v", aggfunc=lambda s: s.sum(min_count=1)).round(1)
    w["Sonstige"] = (100 - w.drop(columns="Sonstige").sum(axis=1)).round(1)
    cols = ["CDU", "CSU", "SPD", "AfD", "Grüne", "FDP", "Linke", "BSW", "Sonstige"]
    w = w[[c for c in cols if c in w.columns]]; w.index.name = "jahr"
    p = os.path.join(DATEN, "wahl_bt_zweitstimmen.csv"); w.to_csv(p, sep=";", float_format="%.1f"); print("wahl_bt_zweitstimmen.csv", list(w.index))
    b = genesis.tabelle("14111-0001", startyear="1949", maxalter_h=0)
    b = b[b.value_variable_code == "WAHL03"].copy(); b["jahr"] = b.time.str[:4]; b["DE"] = num(b.value)
    b = b.set_index("jahr")[["DE"]].sort_index()
    b.to_csv(os.path.join(DATEN, "wahl_bt_beteiligung.csv"), sep=";", float_format="%.1f"); print("wahl_bt_beteiligung.csv", b.DE.to_dict())

ABSCHLUSS = {"Ohne Ersten Schulabschluss": "OHNE", "Erster Schulabschluss": "ESA", "Mittlerer Schulabschluss": "MSA",
             "Fachhochschulreife": "FHR", "Allgemeine Hochschulreife": "AHR"}
def schule():
    """Allgemeinbildende Schulen: Absolventen und Abgänger nach Abschluss (21111-0004, Anteile in %) und Schülerzahl (21111-0001).
    Jahr = Ende des Schuljahres (Schuljahr 2024/25 -> 2025)."""
    df = genesis.tabelle("21111-0004", startyear="2005", maxalter_h=0)
    z = df[(df["2_variable_attribute_label"] == "Insgesamt") & (df["3_variable_attribute_label"] == "Insgesamt")].copy()
    z["v"] = num(z.value); z["jahr"] = (z.time.str[:4].astype(int) + 1).astype(str)
    w = z.pivot_table(index="jahr", columns="4_variable_attribute_label", values="v", aggfunc="first")
    a = w[list(ABSCHLUSS)].div(w["Insgesamt"], axis=0).mul(100).rename(columns=ABSCHLUSS)
    a["HR"] = a.pop("FHR") + a.pop("AHR"); a = a.round(1); a.index.name = "jahr"
    a.to_csv(os.path.join(DATEN, "schule_abschluesse.csv"), sep=";", float_format="%.1f"); print("schule_abschluesse.csv", a.index.min(), a.index.max())
    s = genesis.tabelle("21111-0001", startyear="1997", maxalter_h=0)
    s = s[(s.value_variable_label == "Schüler") & (s["2_variable_attribute_label"] == "Insgesamt")].copy()
    s["jahr"] = (s.time.str[:4].astype(int) + 1).astype(str); s["DE"] = num(s.value) / 1e6
    s = s.set_index("jahr")[["DE"]].sort_index()
    s.to_csv(os.path.join(DATEN, "schule_schueler.csv"), sep=";", float_format="%.3f"); print("schule_schueler.csv", s.index.min(), s.index.max(), round(s.DE.iloc[-1], 3))

if __name__ == "__main__":
    fehler = 0
    for f in (gewerbe, bip_laender, cofog, wahlen, schule):
        try: f()
        except Exception as e: fehler += 1; print("FEHLER genesis", f.__name__, repr(e)[:200])
    sys.exit(1 if fehler else 0)
