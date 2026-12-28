"""BBSR INKAR (Gesamtdatei, Datenlizenz Deutschland – Namensnennung 2.0), seit 13.12.2026.
Tilo legt die Gesamtdatei als ZIP in 02_Input ab (inkar_JJJJ.zip, Deflate64, entpackt rund 6,6 GB).
Das Skript entpackt nichts auf die Platte, sondern liest mit `unzip -p` und filtert die nötigen Zeilen.
Aufruf: python pipeline/inkar.py [pfad/zur/inkar.zip]
- Angebotsmieten (Wiedervermietung, Kürzel m_mietpr) je Kreis und Bund -> inkar_mieten_kreise.csv
- seit 24.12.2026 weitere Kreiskarten, siehe KREISREIHEN (Kürzel -> CSV)"""
import glob, io, os, subprocess, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
ROOT = os.path.join(os.path.dirname(__file__), "..")
DATEN = os.path.join(ROOT, "content", "daten")
INPUT = os.path.join(ROOT, "..", "..", "02_Input")

def zeilen(zipdatei, kuerzel):
    p = subprocess.run(f'unzip -p "{zipdatei}" "*.csv" | LC_ALL=C grep -a ";{kuerzel};"', shell=True, capture_output=True, timeout=170)
    txt = p.stdout.decode("utf-8", errors="replace")
    if not txt: raise RuntimeError(f"INKAR: keine Zeilen für {kuerzel} ({p.stderr[:200]!r})")
    df = pd.read_csv(io.StringIO(txt), sep=";", header=None, dtype=str,
                     names=["Bereich", "ID", "Kuerzel", "Indikator", "Raumbezug", "Kennziffer", "Name", "Zeitbezug", "Wert"])
    df = df[df.Bereich == "LRB"].copy()   # Laufende Raumbeobachtung; die SDG-Zeilen sind Dubletten
    df["v"] = pd.to_numeric(df.Wert.str.replace(",", "."), errors="coerce")
    return df

def mieten(zipdatei):
    import zensus
    mp, _ = zensus.zuordnung()
    df = zeilen(zipdatei, "m_mietpr")
    k = df[df.Raumbezug == "Kreise"].copy(); k["ags"] = k.Kennziffer.str[:5]
    w = k.pivot_table(index="Zeitbezug", columns="ags", values="v", aggfunc="first")
    fehl = sorted(set(mp) - set(w.columns) - {"06415"})
    if fehl: raise RuntimeError(f"INKAR: Kreise fehlen {fehl[:5]}")
    w = w[[a for a in w.columns if a in mp]].rename(columns=mp)
    w["DE"] = df[df.Raumbezug == "Bund"].set_index("Zeitbezug").v
    w.index.name = "jahr"
    p = os.path.join(DATEN, "inkar_mieten_kreise.csv"); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    neu = w.to_csv(sep=";", float_format="%.2f"); open(p, "w", encoding="utf-8").write(neu)
    print(("geändert " if neu != alt else "gleich   ") + "inkar_mieten_kreise.csv", w.index[0], "–", w.index[-1], "Kreise:", w.shape[1] - 1, "DE:", w.DE.iloc[-1])

# Kürzel -> (CSV in content/daten, Nachkommastellen, feste Periode oder None)
KREISREIHEN = {
    "m_ek": ("arb_inkar_lohn_kreise.csv", 2, None), "q_newfBGu15_bev": ("soz_inkar_kinder_kreise.csv", 2, None),
    "a_schul_oA": ("bi_inkar_ohne_abschluss_kreise.csv", 2, None), "m_Q07_HA_DIST": ("ge_inkar_hausarzt_kreise.csv", 1, "2023"),
    "q_pfl": ("ge_inkar_pflege_kreise.csv", 2, None), "q_gewst_bev": ("fin_inkar_gewerbesteuer_kreise.csv", 2, None),
    "a_wbtlg": ("wahl_inkar_beteiligung_kreise.csv", 2, None), "a_CDUCSU": ("wahl_inkar_union_kreise.csv", 2, None), "a_AFD": ("wahl_inkar_afd_kreise.csv", 2, None),
    "a_SPD": ("wahl_inkar_spd_kreise.csv", 2, None), "a_GRÜNE": ("wahl_inkar_gruene_kreise.csv", 2, None), "a_LINKE": ("wahl_inkar_linke_kreise.csv", 2, None),
    "d_KW_BL": ("wohn_inkar_bauland_kreise.csv", 2, None), "e_bev2245_rop45": ("bev_inkar_prognose_kreise.csv", 2, None),
}
PERIODE = {"e_bev2245_rop45": "2022–2045"}   # Prognose: INKAR führt sie unter dem Jahr der Veröffentlichung

def kreisreihen(zipdatei):
    """Alle Reihen in einem Durchgang lesen (rund 40 s)."""
    import zensus
    mp, _ = zensus.zuordnung()
    df = zeilen(zipdatei, "\\(" + "\\|".join(KREISREIHEN) + "\\)")
    for kz, (datei, dez, jahr) in KREISREIHEN.items():
        d = df[df.Kuerzel == kz]
        if jahr: d = d[d.Zeitbezug == jahr]
        k = d[d.Raumbezug == "Kreise"].copy(); k["ags"] = k.Kennziffer.str[:5]
        w = k.pivot_table(index="Zeitbezug", columns="ags", values="v", aggfunc="first")
        fehl = sorted(set(mp) - set(w.columns) - {"06415"})
        if fehl or not len(w): raise RuntimeError(f"INKAR {kz}: Kreise fehlen {fehl[:5]}")
        w = w[[a for a in w.columns if a in mp]].rename(columns=mp)
        w["DE"] = d[d.Raumbezug == "Bund"].drop_duplicates("Zeitbezug").set_index("Zeitbezug").v
        if kz in PERIODE: w.index = [PERIODE[kz]]; w["DE"] = w["DE"].round(1) + 0.0   # −0,03 soll als 0,0 erscheinen
        w.index.name = "jahr"
        p = os.path.join(DATEN, datei); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
        neu = w.to_csv(sep=";", float_format=f"%.{dez}f"); open(p, "w", encoding="utf-8").write(neu)
        print(("geändert " if neu != alt else "gleich   ") + datei, w.index[0], "–", w.index[-1], "Kreise:", w.shape[1] - 1, "DE:", w.DE.iloc[-1])

if __name__ == "__main__":
    z = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob(os.path.join(INPUT, "inkar_*.zip")))[-1]
    print("Quelle:", os.path.basename(z)); mieten(z); kreisreihen(z)
