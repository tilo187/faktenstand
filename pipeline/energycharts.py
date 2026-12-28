"""Energy-Charts (Fraunhofer ISE): oeffentliche Nettostromerzeugung je Jahr in TWh -> content/daten/en_strommix_netto.csv
Aufruf: python pipeline/energycharts.py [erstes_jahr] [letztes_jahr]   (Nettostromerzeugung)
        python pipeline/energycharts.py zubau                          (installierte Leistung Wind/Solar + EEG-Ziele -> en_zubau.csv)"""
import os, sys, requests
ROOT = os.path.join(os.path.dirname(__file__), "..")
GRUPPEN = {
    "Braunkohle": ["Fossil brown coal / lignite"],
    "Steinkohle und Kuppelgase": ["Fossil hard coal", "Fossil coal-derived gas"],
    "Erdgas": ["Fossil gas"],
    "Kernenergie": ["Nuclear"],
    "Wind": ["Wind onshore", "Wind offshore"],
    "Photovoltaik": ["Solar"],
    "Biomasse": ["Biomass"],
    "Wasserkraft": ["Hydro Run-of-River", "Hydro water reservoir"],
    "Sonstige (Öl, Abfall, Pumpspeicher u. a.)": ["Fossil oil", "Waste", "Geothermal", "Others", "Hydro pumped storage"],
}
def jahr(y):
    r = requests.get("https://api.energy-charts.info/public_power", params={"country": "de", "start": f"{y}-01-01", "end": f"{y}-12-31"}, timeout=180)
    r.raise_for_status(); j = r.json()
    dt = (j["unix_seconds"][1] - j["unix_seconds"][0]) / 3600.0
    tw = {p["name"]: sum(v for v in p["data"] if v is not None) * dt / 1e6 for p in j["production_types"]}
    return {g: round(sum(tw.get(n, 0.0) for n in ns), 1) for g, ns in GRUPPEN.items()}
def zubau(ab=2010):
    """Installierte Leistung (GW, jaehrlich, Stand je Jahresende, laufendes Jahr = aktueller Stand) und EEG-Zielpfad aus Energy-Charts installed_power."""
    r = requests.get("https://api.energy-charts.info/installed_power", params={"country": "de", "time_step": "yearly", "installation_decommission": "false"}, timeout=120)
    r.raise_for_status(); j = r.json(); T = [int(t) for t in j["time"]]
    P = {p["name"]: dict(zip(T, p["data"])) for p in j["production_types"]}
    def zielpfad(name):  # EEG 2023, Paragraf 4: Stuetzjahre 2024/26/28/30, dazwischen linear
        st = {y: v for y, v in P[name].items() if v is not None}; ys = sorted(st); out = {}
        for y in range(ys[0], ys[-1] + 1):
            lo = max(k for k in ys if k <= y); hi = min(k for k in ys if k >= y)
            out[y] = st[lo] if lo == hi else st[lo] + (st[hi] - st[lo]) * (y - lo) / (hi - lo)
        return out
    zw = zielpfad("Wind onshore planned (EEG 2023)"); zs = zielpfad("Solar planned (EEG 2023)")
    # Wind auf See: Gesetz nennt nur 2030 (mindestens 30 GW, WindSeeG); Linie vom aktuellen Stand geradlinig zum Ziel, keine amtliche Zwischenvorgabe
    off = {y: v for y, v in P["Wind offshore"].items() if v is not None}; y0 = max(off); zo = {y: off[y0] + (30.0 - off[y0]) * (y - y0) / (2030 - y0) for y in range(y0, 2031)}
    cols = [("Wind an Land", P["Wind onshore"]), ("Wind auf See", P["Wind offshore"]), ("Solar (Modulleistung)", P["Solar DC"]), ("EEG-Ziel Wind an Land", zw), ("EEG-Ziel Solar", zs), ("Ziel Wind auf See", zo)]
    out = os.path.join(ROOT, "content", "daten", "en_zubau.csv")
    with open(out, "w", encoding="utf-8") as f:
        f.write("jahr;" + ";".join(c for c, _ in cols) + "\n")
        for y in range(ab, 2031):
            f.write(f"{y};" + ";".join("" if d.get(y) is None else str(round(d[y], 3)) for _, d in cols) + "\n")
    print(open(out, encoding="utf-8").read())
if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "zubau":
        zubau(); sys.exit()
    a = int(sys.argv[1]) if len(sys.argv) > 1 else 2018; b = int(sys.argv[2]) if len(sys.argv) > 2 else 2025
    rows = {y: jahr(y) for y in range(a, b + 1)}
    cols = list(GRUPPEN)
    out = os.path.join(ROOT, "content", "daten", "en_strommix_netto.csv")
    with open(out, "w", encoding="utf-8") as f:
        f.write("jahr;" + ";".join(cols) + "\n")
        for y, r in rows.items(): f.write(f"{y};" + ";".join(str(r[c]) for c in cols) + "\n")
    for y, r in rows.items():
        t = sum(r.values()); ee = sum(r[k] for k in ("Wind", "Photovoltaik", "Biomasse", "Wasserkraft"))
        print(y, round(t, 1), "TWh, Erneuerbare", round(ee / t * 100, 1), "%")
