"""KBA FZ 10.1: Pkw-Neuzulassungen nach Antrieb, kumuliert Januar bis Berichtsmonat -> content/daten/kba_neuzulassungen_ytd.csv (Tsd.)
Aufruf: python pipeline/kba.py [monat=10] [erstes_jahr=2021] [letztes_jahr=2026]
Spalten der Excel werden an der Kopfzeile erkannt (je Antrieb Monat, Kumuliert, Anteil). Benzin = Insgesamt minus alle anderen Gruppen."""
import io, os, sys, requests, openpyxl
ROOT = os.path.join(os.path.dirname(__file__), "..")
URL = "https://www.kba.de/SharedDocs/Downloads/DE/Statistik/Fahrzeuge/FZ10/fz10_{j}_{m:02d}.xlsx?__blob=publicationFile&v=2"
H = {"User-Agent": "Mozilla/5.0 (DiZ-Pipeline)"}
SPALTEN = ["Insgesamt", "mit Dieselantrieb", "Hybrid inkl. Plug-in", "Benzin-Hybrid inkl. Plug-in", "Diesel-Hybrid inkl. Plug-in", "Hybrid ohne Plug-in", "Benzin-Hybrid ohne Plug-in", "Diesel-Hybrid ohne Plug-in", "Plug-in-Hybrid", "Benzin-Plug-in", "Diesel-Plug-in", "Elektro (BEV)"]
def summe(j, m, idx=1):
    r = requests.get(URL.format(j=j, m=m), headers=H, timeout=90); r.raise_for_status()
    wb = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)
    ws = wb[next(n for n in wb.sheetnames if n.replace(" ", "").startswith("FZ10"))]
    kopf = None
    for row in ws.iter_rows(values_only=True):
        z = [str(c) for c in row if c is not None]
        if any(x.startswith("Insgesamt") for x in z) and any("BEV" in x for x in z): kopf = [x for x in z if x not in ("Marke", "Modellreihe")]
        if row[1] and str(row[1]).startswith("NEUZULASSUNGEN INSGESAMT"):
            v = [c for c in row if c is not None][2:]   # Name und Modellreihe ('' ) entfallen
            assert kopf and kopf[0].startswith("Insgesamt") and "Dieselantrieb" in kopf[1] and "BEV" in kopf[11], f"Spaltenfolge {j}: {kopf}"
            st = 3 if len(v) >= 36 else 2   # Januar-Dateien haben nur (Monat, Anteil) je Spalte, kumuliert = Monat
            ix = idx if st == 3 else 0
            z = lambda x: int(x) if isinstance(x, (int, float)) else 0   # "-" = keine Zulassungen
            return {k: z(v[st * i + ix]) for i, k in enumerate(SPALTEN)}   # (Monat, kumuliert, Anteil) je Spalte
    raise RuntimeError(f"Summenzeile fehlt {j}")
def gruppen(s):
    ev, ph, hy, di = s["Elektro (BEV)"], s["Plug-in-Hybrid"], s["Hybrid ohne Plug-in"], s["mit Dieselantrieb"]
    return {"Elektro": ev, "Plug-in-Hybrid": ph, "Hybrid ohne Stecker": hy, "Diesel": di, "Benzin": None, "Insgesamt": s["Insgesamt"]}
def monatlich(a=2021, bis=None):
    """Monatswerte (Spalte Monat) je Antrieb seit Januar a -> content/daten/kba_neuzulassungen_monat.csv (Tsd.). Zwischenspeicher je Datei in cache/kba_monat.json, fehlende Monate werden nachgeholt."""
    import json, datetime, time
    cp = os.path.join(ROOT, "cache", "kba_monat.json"); os.makedirs(os.path.dirname(cp), exist_ok=True)
    c = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else {}
    h = datetime.date.today(); ende = bis or (h.year, h.month - 1 if h.month > 1 else 12)
    if not bis and h.month == 1: ende = (h.year - 1, 12)
    t0 = time.time(); neu = 0
    for j in range(a, ende[0] + 1):
        for m in range(1, 13):
            if (j, m) > ende: break
            k = f"{j}-{m:02d}"
            if k in c or time.time() - t0 > 140: continue
            try: c[k] = summe(j, m, 0); neu += 1
            except Exception as e: print(k, "übersprungen:", str(e)[:100])
            json.dump(c, open(cp, "w", encoding="utf-8"))
    cols = ["Elektro", "Plug-in-Hybrid", "Hybrid ohne Stecker", "Diesel", "Benzin"]
    fehlt = [f"{j}-{m:02d}" for j in range(a, ende[0] + 1) for m in range(1, 13) if (j, m) <= ende and f"{j}-{m:02d}" not in c]
    with open(os.path.join(ROOT, "content", "daten", "kba_neuzulassungen_monat.csv"), "w", encoding="utf-8") as f:
        f.write("jahr;" + ";".join(x if x != "Benzin" else "Benzin und Sonstige" for x in cols) + "\n")
        for k in sorted(c):
            g = gruppen(c[k]); g["Benzin"] = g["Insgesamt"] - g["Elektro"] - g["Plug-in-Hybrid"] - g["Hybrid ohne Stecker"] - g["Diesel"]
            f.write(f"{k};" + ";".join(str(round(g[x] / 1000, 3)) for x in cols) + "\n")
    print(f"  KBA Monatswerte: {len(c)} Monate, neu {neu}, fehlt noch {len(fehlt)}" + (f" ({fehlt[0]} bis {fehlt[-1]})" if fehlt else ""))

if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "monat":
    monatlich()
elif __name__ == "__main__":
    m = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    a = int(sys.argv[2]) if len(sys.argv) > 2 else 2021; b = int(sys.argv[3]) if len(sys.argv) > 3 else 2026
    cols = ["Elektro", "Plug-in-Hybrid", "Hybrid ohne Stecker", "Diesel", "Benzin"]
    out = os.path.join(ROOT, "content", "daten", "kba_neuzulassungen_ytd.csv")
    with open(out, "w", encoding="utf-8") as f:
        f.write("jahr;" + ";".join(c if c != "Benzin" else "Benzin und Sonstige" for c in cols) + "\n")
        for j in range(a, b + 1):
            try: s = summe(j, m)
            except Exception as e: print(j, "übersprungen:", str(e)[:120]); continue
            g = gruppen(s); g["Benzin"] = g["Insgesamt"] - g["Elektro"] - g["Plug-in-Hybrid"] - g["Hybrid ohne Stecker"] - g["Diesel"]
            f.write(f"{j};" + ";".join(str(round(g[c] / 1000, 3)) for c in cols) + "\n")
            print(j, "Jan–Monat", m, "insgesamt", g["Insgesamt"], {c: g[c] for c in cols})
