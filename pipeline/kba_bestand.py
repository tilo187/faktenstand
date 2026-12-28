"""KBA FZ 13.1: Pkw-Bestand am 1. Januar nach Kraftstoffart, Deutschland -> content/daten/kba_pkw_bestand.csv (Mio.)
Aufruf: python pipeline/kba_bestand.py [erstes_jahr=2018] [letztes_jahr=2026]"""
import io, os, sys, requests, openpyxl
ROOT = os.path.join(os.path.dirname(__file__), "..")
URL = "https://www.kba.de/SharedDocs/Downloads/DE/Statistik/Fahrzeuge/FZ13/fz13_{j}.xlsx?__blob=publicationFile&v=2"
H = {"User-Agent": "Mozilla/5.0 (DiZ-Pipeline)"}
def pkw(j):
    r = requests.get(URL.format(j=j), headers=H, timeout=90); r.raise_for_status()
    wb = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)
    ws = wb[next(n for n in wb.sheetnames if n.replace(" ", "").startswith("FZ13.1") and "." in n and n.replace(" ", "") == "FZ13.1")]
    kopf = None; land = None; out = {}
    for row in ws.iter_rows(values_only=True):
        z = [c for c in row if c is not None]
        if not z: continue
        if kopf is None and any(str(c).startswith("Personenkraftwagen") for c in z):
            kopf = [str(c).replace("\n", " ") for c in z]; col = next(i for i, c in enumerate(kopf) if c.startswith("Personenkraftwagen")); continue
        if kopf is None: continue
        if isinstance(z[0], str) and z[0].strip() == "Deutschland" or (len(z) > 1 and z[0] == "Deutschland"): land = True
        if land:
            key = str(z[0]).strip() if len(z) > 1 and isinstance(z[1], (int, float)) else (str(z[1]).strip() if len(z) > 1 and isinstance(z[1], str) else str(z[0]).strip())
            # Zeile mit Land: [Land, Kraftstoff, Zahlen...] ; Folgezeilen: [Kraftstoff, Zahlen...]
            if str(z[0]).strip() == "Deutschland": z = z[1:]
            name = str(z[0]).strip(); nums = z[1:]
            if name.startswith("Deutschland insgesamt") or name == "insgesamt": out["Insgesamt"] = nums[col - 2]; break
            out[name] = nums[col - 2]
    return out
if __name__ == "__main__":
    a = int(sys.argv[1]) if len(sys.argv) > 1 else 2018; b = int(sys.argv[2]) if len(sys.argv) > 2 else 2026
    for j in range(a, b + 1):
        try: print(j, pkw(j))
        except Exception as e: print(j, "FEHLER", type(e).__name__, str(e)[:100])
