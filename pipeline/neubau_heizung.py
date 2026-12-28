"""Heizenergie neu gebauter Wohnungen je Kreis (seit 13.12.2026).
Regionaldatenbank 31121-06-01-4 (Baufertigstellungen nach primär verwendeter Heizenergie), jahresweise abgerufen
(die ganze Tabelle ist für den Dialogabruf zu groß). Abgeschlossene Jahre werden 90 Tage zwischengespeichert.
Aufruf: python pipeline/neubau_heizung.py [jahr ...]
-> neubau_wp_kreise.csv (Anteil Wärmepumpe, Geothermie, Solarthermie an den fertiggestellten Wohnungen in neuen Wohngebäuden, %)
-> neubau_fossil_kreise.csv (Anteil Gas und Öl, %), Namen: zensus_kreise_namen.csv"""
import os, sys, time
import pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import genesis, regional
ROOT = os.path.join(os.path.dirname(__file__), "..")
DATEN = os.path.join(ROOT, "content", "daten")
WP = ["Umweltthermie (Luft/Wasser)", "Geothermie", "Solarthermie"]
FOSSIL = ["Gas", "Öl"]
ERSTES = 2016

def zahl(s): return pd.to_numeric(s.astype(str).str.replace(".", "", regex=False).str.replace(",", "."), errors="coerce")

def jahr(j):
    alt = int(time.strftime("%Y")) - j >= 2
    d = genesis.tabelle("31121-06-01-4", regio=True, startyear=str(j), endyear=str(j), maxalter_h=24 * 90 if alt else 20)
    d = d[(d.value_variable_label == "Wohnungen in Wohngebäuden (ohne Wohnheime)") & (d["2_variable_attribute_label"] == "Insgesamt")].copy()
    d["v"] = zahl(d.value).fillna(0)   # "-" = nichts fertiggestellt
    d = d[d["1_variable_attribute_code"].str.fullmatch(r"\d{5}|DG")]
    return d.pivot_table(index="1_variable_attribute_code", columns="3_variable_attribute_label", values="v", aggfunc="sum"), d

def main(jahre):
    teile, letzte = {}, None
    for j in jahre:
        try: w, d = jahr(j); teile[j] = w; letzte = d
        except Exception as e: print("FEHLER neubau_heizung", j, repr(e)[:200])
    if not teile: sys.exit(1)
    import zensus   # gleiche AGS->NUTS-Zuordnung wie die Zensus-Karten (aktuelle 400 Kreise; alte Kreise der Tabelle bleiben außen vor)
    mp, _ = zensus.zuordnung()
    for kats, name in ((WP, "neubau_wp_kreise.csv"), (FOSSIL, "neubau_fossil_kreise.csv")):
        rows = {}
        for j, w in sorted(teile.items()):
            a = w[kats].sum(axis=1) / w["Insgesamt"] * 100
            s = a[a.index.isin(mp)].rename(index=mp); s["DE"] = a.get("DG")
            rows[str(j)] = s
        df = pd.DataFrame(rows).T.round(1); df.index.name = "jahr"
        p = os.path.join(DATEN, name); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
        # vorhandene Jahre behalten, wenn nur einzelne Jahre abgerufen wurden
        if alt and len(jahre) < 3:
            old = pd.read_csv(p, sep=";", dtype={"jahr": str}).set_index("jahr"); old.update(df); df = old.combine_first(df).sort_index()
        neu = df.to_csv(sep=";", float_format="%.1f"); open(p, "w", encoding="utf-8").write(neu)
        print(("geändert " if neu != alt else "gleich   ") + name, list(df.index), "DE:", df["DE"].iloc[-1], "Kreise:", df.shape[1] - 1)

if __name__ == "__main__":
    a = [int(x) for x in sys.argv[1:]] or list(range(ERSTES, int(time.strftime("%Y"))))
    main(a)
