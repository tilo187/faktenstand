"""GENESIS-Tabellen für das Thema Mobilität.
  46181-0005    Fahrgäste und Personenkilometer im Linienverkehr je Quartal -> mo_oepnv_q.csv, mo_oepnv_jahr.csv, mo_bahn_pkm_q.csv
  46241-0004    Getötete im Straßenverkehr je Monat                         -> mo_unfall_monat.csv
  46251-02-01-4 Pkw-Bestand nach Kraftstoff je Kreis (Regionalstatistik)    -> mo_elektro_kreise.csv (+ _namen)
Aufruf: python pipeline/mobilitaet.py"""
import os, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import genesis
ROOT = os.path.join(os.path.dirname(__file__), "..")
DATEN = os.path.join(ROOT, "content", "daten")
MON = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]

def _zahl(s):
    return pd.to_numeric(s.astype(str).str.replace(",", "."), errors="coerce")

def _schreibe(df, name, fmt="%.1f"):
    p = os.path.join(DATEN, name); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    neu = df.to_csv(sep=";", float_format=fmt); open(p, "w", encoding="utf-8").write(neu)
    letzte = df.iloc[-1]; letzte = letzte[["DE"]] if "DE" in df.columns and len(df.columns) > 8 else letzte
    print(("geändert " if neu != alt else "gleich   ") + name, df.index[0], "–", df.index[-1], letzte.to_dict())

ART = {"Liniennahverkehr": "NAH", "Liniennahverkehr mit Omnibussen": "BUS", "Liniennahverkehr mit Straßenbahnen": "TRAM",
       "Liniennahverkehr mit Eisenbahnen": "NAHBAHN", "Linienfernverkehr mit Eisenbahnen": "FERNBAHN", "Linienfernverkehr mit Omnibussen": "FERNBUS"}

def oepnv():
    d = genesis.tabelle("46181-0005", startyear="2015")
    d["v"] = _zahl(d["value"]); d["q"] = d["1_variable_attribute_label"].str[0]
    d["periode"] = d.time + "-Q" + d.q; d["reihe"] = d["3_variable_attribute_label"].map(ART)
    fg = d[d.value_variable_label == "Beförderte Personen"].pivot_table(index="periode", columns="reihe", values="v", aggfunc="first").sort_index() / 1000   # Mio.
    fg = fg.dropna(how="all")
    fg = fg[fg[["NAH", "BUS", "NAHBAHN", "FERNBAHN"]].notna().all(axis=1)]
    q = fg[["NAH", "BUS", "TRAM", "NAHBAHN", "FERNBAHN"]]; q.index.name = "jahr"
    _schreibe(q, "mo_oepnv_q.csv")
    j = q.copy(); j["J"] = j.index.str[:4]
    n = j.groupby("J").size(); j = j.groupby("J").sum()[n == 4]; j.index.name = "jahr"
    _schreibe(j, "mo_oepnv_jahr.csv")
    pk = d[d.value_variable_label == "Personenkilometer"].pivot_table(index="periode", columns="reihe", values="v", aggfunc="first").sort_index() / 1e6  # Mrd. (Tsd. Pkm)
    pk = pk[["NAHBAHN", "FERNBAHN"]].dropna(); pk.index.name = "jahr"
    _schreibe(pk, "mo_bahn_pkm_q.csv", "%.2f")
    fb = fg[["FERNBAHN"]].dropna(); fb.index.name = "jahr"
    _schreibe(fb, "mo_fernbahn_q.csv")

def unfaelle():
    d = genesis.tabelle("46241-0004", startyear="2015")
    d = d[(d["3_variable_attribute_label"] == "Insgesamt") & (d["4_variable_attribute_label"] == "Insgesamt")].copy()
    d["v"] = _zahl(d["value"]); d["m"] = d["1_variable_attribute_label"].map(lambda x: MON.index(x) + 1)
    d["periode"] = d.time + "-" + d.m.map("{:02d}".format)
    w = d.pivot_table(index="periode", columns="value_variable_label", values="v", aggfunc="first").sort_index().dropna(subset=["Getötete"])
    w = w.rename(columns={"Getötete": "TOT"})[["TOT"]]; w.index.name = "jahr"
    _schreibe(w, "mo_unfall_monat.csv", "%.0f")

def elektro_kreise():
    import regional
    d = genesis.tabelle("46251-02-01-4", regio=True, startyear="2017")
    d["v"] = _zahl(d["value"]); d["jahr"] = d.time.str[:4].astype(int) - 1     # Stand 1.1. = Jahresende Vorjahr
    k = d[d["1_variable_attribute_code"].str.len() == 5].copy()
    # Hanau ist seit 1.1.2026 kreisfrei (06415); NUTS 3 und Kreisumrisse führen es noch im Main-Kinzig-Kreis (06435)
    k.loc[k["1_variable_attribute_code"] == "06415", ["1_variable_attribute_code", "1_variable_attribute_label"]] = ["06435", "Main-Kinzig-Kreis, Landkreis"]
    k = k.groupby(["jahr", "1_variable_attribute_code", "2_variable_attribute_label"], as_index=False).agg(v=("v", lambda x: x.sum(min_count=1)), **{"1_variable_attribute_label": ("1_variable_attribute_label", "last")})
    akt = k[(k.jahr == k.jahr.max()) & (k["2_variable_attribute_label"] == "Insgesamt")].dropna(subset=["v"])
    mp = regional._zuordnung(akt, k.jahr.max())
    def anteil(x):
        p = x.pivot_table(index="jahr", columns="2_variable_attribute_label", values="v", aggfunc="first")
        return (p["Elektro"] / p["Insgesamt"] * 100)
    kk = k[k["1_variable_attribute_code"].isin(mp)]
    p = kk.pivot_table(index=["jahr", "1_variable_attribute_code"], columns="2_variable_attribute_label", values="v", aggfunc="first")
    a = (p["Elektro"] / p["Insgesamt"] * 100).unstack(1).rename(columns=mp)
    de = d[d["1_variable_attribute_code"] == "DG"].pivot_table(index="jahr", columns="2_variable_attribute_label", values="v", aggfunc="first")
    a["DE"] = de["Elektro"] / de["Insgesamt"] * 100
    a = a.dropna(how="all").round(1); a.index.name = "jahr"
    _schreibe(a, "mo_elektro_kreise.csv")
    lab = akt.drop_duplicates("1_variable_attribute_code").set_index("1_variable_attribute_code")["1_variable_attribute_label"]
    nm = pd.DataFrame({"geo": [mp[x] for x in mp], "name": [regional.kurzname(lab[x]) for x in mp]}); nm.loc[len(nm)] = ["DE", "Deutschland"]
    nm.to_csv(os.path.join(DATEN, "mo_elektro_kreise_namen.csv"), sep=";", index=False)

if __name__ == "__main__":
    wahl = sys.argv[1:] or ["oepnv", "unfaelle", "elektro_kreise"]
    for f in wahl: globals()[f]()
