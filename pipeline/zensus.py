"""Zensus 2022, Zensusdatenbank (ergebnisse.zensus2022.de, GENESIS-REST 2020), Token in .zugangsdaten/zensus2022.txt (seit 13.12.2026).
Aufruf: python pipeline/zensus.py
Stichtag 15.05.2022, einmalige Erhebung: der Abruf muss nur bei Korrekturen wiederholt werden.
- Durchschnittliche Nettokaltmiete je m² (4000W-0004) nach Kreisen -> zensus_miete_kreise.csv
- Leerstandsquote (4000W-0001) nach Kreisen -> zensus_leerstand_kreise.csv
- Wohnungen nach Energieträger der Heizung (4000W-1012), Anteile Gas, Öl, Fernwärme, Wärmepumpe/erneuerbar je Kreis -> zensus_heizung_kreise.csv
Kreiscodes werden auf NUTS 3 umgeschlüsselt (Zuordnung aus pipeline/karte.py bzw. vorhandenen Kreisdateien)."""
import io, os, sys, zipfile, hashlib, time, requests
import pandas as pd
ROOT = os.path.join(os.path.dirname(__file__), "..")
DATEN = os.path.join(ROOT, "content", "daten")
CACHE = os.path.join(ROOT, "cache")
BASE = "https://ergebnisse.zensus2022.de/api/rest/2020/"
TOKEN = os.path.join(ROOT, "..", "..", ".zugangsdaten", "zensus2022.txt")

def tabelle(code, maxalter_h=24 * 30, **params):
    p = {"name": code, "area": "all", "format": "ffcsv", "language": "de", **params}
    key = hashlib.md5(repr(sorted(p.items())).encode()).hexdigest()[:10]
    cf = os.path.join(CACHE, f"zensus_{code}_{key}.csv")
    if os.path.exists(cf) and time.time() - os.path.getmtime(cf) < maxalter_h * 3600:
        return pd.read_csv(cf, sep=";", dtype=str)
    tok = open(TOKEN, encoding="utf-8").read().strip()
    r = requests.post(BASE + "data/tablefile", headers={"username": tok, "User-Agent": "Mozilla/5.0 (Faktenstand-Pipeline)"}, data=p, timeout=170)
    r.raise_for_status()
    raw = zipfile.ZipFile(io.BytesIO(r.content)).read(zipfile.ZipFile(io.BytesIO(r.content)).namelist()[0]) if r.content[:2] == b"PK" else r.content
    txt = raw.decode("utf-8-sig", errors="replace")
    if ";" not in txt[:300]: raise RuntimeError(txt[:300])
    os.makedirs(CACHE, exist_ok=True); open(cf, "w", encoding="utf-8").write(txt)
    return pd.read_csv(io.StringIO(txt), sep=";", dtype=str)

def zahl(s): return pd.to_numeric(s.astype(str).str.replace(".", "", regex=False).str.replace(",", "."), errors="coerce")

def zuordnung():
    """AGS -> NUTS 3 über die bestehende Zuordnung der Regionaldatenbank (regional._zuordnung, Kreisnamen)."""
    sys.path.insert(0, os.path.dirname(__file__))
    import genesis, regional
    d = genesis.tabelle("82000-01-01-4", regio=True, startyear="2022", maxalter_h=24 * 30)
    d = d[d["1_variable_attribute_code"].str.len() == 5].copy(); d["v"] = zahl(d["value"])
    j = d.dropna(subset=["v"]).time.max()
    return regional._zuordnung(d[d.time == j].dropna(subset=["v"]), j), regional

def schreibe(name, df, fmt="%.1f"):
    p = os.path.join(DATEN, name); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    neu = df.to_csv(sep=";", float_format=fmt); open(p, "w", encoding="utf-8").write(neu)
    print(("geändert " if neu != alt else "gleich   ") + name, "Kreise:", df.shape[1] - 1, "DE:", df["DE"].iloc[0])

def kreiswerte(k, de, mp):
    """k: Series AGS -> Wert, de: Wert Deutschland -> eine Zeile 2022, Spalten NUTS 3 + DE."""
    fehl = sorted(set(mp) - set(k.index) - {"06415"})   # Hanau gibt es im Zensus 2022 noch nicht als Kreis
    if fehl or len(k) != 400: raise RuntimeError(f"Zensus: Kreise fehlen {fehl[:5]} / {len(k)}")
    s = k[k.index.isin(mp)].rename(index=mp); s["DE"] = de
    df = s.to_frame("2022").T; df.index.name = "jahr"; return df

def main():
    mp, regional = zuordnung()
    # Miete
    k = tabelle("4000W-0004", regionalvariable="GEOLK4"); de = tabelle("4000W-0004")
    s = pd.Series(zahl(k.value).values, index=k["1_variable_attribute_code"])
    schreibe("zensus_miete_kreise.csv", kreiswerte(s, zahl(de.value).iloc[0], mp), "%.2f")
    # Leerstand, Eigentum
    k = tabelle("4000W-0001", regionalvariable="GEOLK4"); de = tabelle("4000W-0001")
    for var, name in (("Leerstandsquote", "zensus_leerstand_kreise.csv"), ("Eigentumsquote", "zensus_eigentum_kreise.csv")):
        x = k[k.value_variable_label == var]; s = pd.Series(zahl(x.value).values, index=x["1_variable_attribute_code"])
        schreibe(name, kreiswerte(s, zahl(de[de.value_variable_label == var].value).iloc[0], mp))
    # Heizung: Anteile in % der Wohnungen
    k = tabelle("4000W-1012", regionalvariable="GEOLK4"); de = tabelle("4000W-1012")
    def anteil(d, kats):
        d = d[d.value_unit == "Anzahl"].copy(); d["v"] = zahl(d.value)
        w = d.pivot_table(index="1_variable_attribute_code", columns="2_variable_attribute_label", values="v", aggfunc="first")
        return w[kats].sum(axis=1) / w["Insgesamt"] * 100
    for kats, name in ((["Gas", "Heizöl"], "zensus_heizung_fossil_kreise.csv"), (["Solar-/Geothermie, Wärmepumpen"], "zensus_heizung_wp_kreise.csv"),
                       (["Fernwärme (verschiedene Energieträger)"], "zensus_heizung_fw_kreise.csv")):
        s = anteil(k, kats); d0 = anteil(de, kats).iloc[0]
        schreibe(name, kreiswerte(s, d0, mp))
    lab = k.drop_duplicates("1_variable_attribute_code").set_index("1_variable_attribute_code")["1_variable_attribute_label"]
    nm = pd.DataFrame({"geo": [mp[a] for a in mp if a in lab.index], "name": [regional.kurzname(lab[a]) for a in mp if a in lab.index]})
    nm.loc[len(nm)] = ["DE", "Deutschland"]
    # Einheitliche Kurznamen wie in den übrigen Kreiskarten (Zensus-Bezeichnungen ohne „Landkreis“ wären mehrdeutig, z. B. Kassel)
    ref = os.path.join(DATEN, "mo_elektro_kreise_namen.csv")
    if os.path.exists(ref):
        r = pd.read_csv(ref, sep=";", dtype=str).set_index("geo")["name"]; nm["name"] = nm.geo.map(r).fillna(nm.name)
    if nm.name.duplicated().any(): raise RuntimeError(f"Zensus: doppelte Kreisnamen {nm[nm.name.duplicated()].name.tolist()[:5]}")
    nm.to_csv(os.path.join(DATEN, "zensus_kreise_namen.csv"), sep=";", index=False); print("zensus_kreise_namen.csv", len(nm))

if __name__ == "__main__" and len(sys.argv) > 1:
    kw = dict(a.split("=", 1) for a in sys.argv[2:])
    df = tabelle(sys.argv[1], maxalter_h=0, **kw)
    print(df.shape); print(list(df.columns))
    for c in df.columns:
        if c.endswith("label") or c.endswith("_code"): print(c, df[c].nunique(), list(df[c].unique())[:8])
    print(df.head(5).to_string())

if __name__ == "__main__" and len(sys.argv) == 1:
    main()
