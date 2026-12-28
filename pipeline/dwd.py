"""Deutscher Wetterdienst, Climate Data Center: Gebietsmittel Deutschland, Jahreswerte (seit 13.12.2026).
Quelle: opendata.dwd.de/climate_environment/CDC/regional_averages_DE/annual/ (frei nutzbar mit Quellenangabe, CC BY 4.0)
Aufruf: python pipeline/dwd.py
- Temperatur-Jahresmittel 1881– mit gleitendem 30-Jahres-Mittel -> kl_temperatur.csv
- Heiße Tage (Tmax >= 30 °C) 1951– mit gleitendem 30-Jahres-Mittel -> kl_hitze.csv
- Niederschlag Jahressumme 1881– mit gleitendem 30-Jahres-Mittel -> kl_niederschlag.csv
- Temperatur der Bundesländer, letztes Jahr und Mittel 1961–1990 -> kl_temperatur_laender.csv"""
import io, os, sys, requests
import pandas as pd
ROOT = os.path.join(os.path.dirname(__file__), "..")
DATEN = os.path.join(ROOT, "content", "daten")
BASE = "https://opendata.dwd.de/climate_environment/CDC/regional_averages_DE/annual/"
H = {"User-Agent": "Mozilla/5.0 (Faktenstand-Pipeline)"}

def lade(pfad):
    r = requests.get(BASE + pfad, headers=H, timeout=60); r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text), sep=";", skiprows=1, skipinitialspace=True)
    df = df.loc[:, ~df.columns.str.startswith("Unnamed")]
    df = df.rename(columns={df.columns[0]: "jahr"}).drop(columns=[df.columns[1]])
    df["jahr"] = df.jahr.astype(int)
    return df.set_index("jahr").apply(pd.to_numeric, errors="coerce")

def schreibe(name, df, fmt):
    p = os.path.join(DATEN, name); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    df.index.name = "jahr"; neu = df.to_csv(sep=";", float_format=fmt); open(p, "w", encoding="utf-8").write(neu)
    print(("geändert " if neu != alt else "gleich   ") + name, "letzte Zeile:", df.index[-1], df.iloc[-1].to_dict())

def mit_mittel(s, name):
    out = pd.DataFrame({name: s})
    out["MITTEL30"] = s.rolling(30).mean()   # gleitendes 30-Jahres-Mittel (endet im jeweiligen Jahr)
    return out

def temperatur():
    t = lade("air_temperature_mean/regional_averages_tm_year.txt")
    if t.index[0] != 1881: raise RuntimeError("Temperatur beginnt nicht 1881")
    schreibe("kl_temperatur.csv", mit_mittel(t["Deutschland"], "DE"), "%.2f")
    m = t.loc[1961:1990].mean()
    print("  Mittel 1961–1990 DE", round(m["Deutschland"], 2), "1991–2020", round(t.loc[1991:2020, "Deutschland"].mean(), 2))

def hitze():
    h = lade("hot_days/regional_averages_txbs_year.txt")["Deutschland"]
    schreibe("kl_hitze.csv", mit_mittel(h, "HEISS"), "%.1f")

def niederschlag():
    r = lade("precipitation/regional_averages_rr_year.txt")["Deutschland"]
    schreibe("kl_niederschlag.csv", mit_mittel(r, "DE"), "%.0f")
    print("  Mittel 1961–1990", round(r.loc[1961:1990].mean()), "1991–2020", round(r.loc[1991:2020].mean()))

if __name__ == "__main__":
    fehler = 0
    for f in (temperatur, hitze, niederschlag):
        try: f()
        except Exception as e: fehler += 1; print("FEHLER dwd", f.__name__, repr(e)[:300])
    sys.exit(1 if fehler else 0)
