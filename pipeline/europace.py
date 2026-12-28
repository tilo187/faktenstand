"""Europace Hauspreisindex EPX hedonic (monatlich, August 2005 = 100).
Aufruf: python pipeline/europace.py  -> content/daten/eu_epx.csv (jahr;WHG;NEU;BEST;GES)
Die Reihe steht als HTML-Tabelle auf europace.de/epx-hedonic/. Nutzung kostenfrei mit Quellenangabe Europace."""
import os, re, requests

DATEN = os.path.join(os.path.dirname(__file__), "..", "content", "daten")
URL = "https://europace.de/epx-hedonic/"

def epx():
    h = requests.get(URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=90); h.raise_for_status()
    zeilen = []
    for tab in re.findall(r"<table.*?</table>", h.text, re.S):
        for r in re.findall(r"<tr.*?</tr>", tab, re.S):
            z = [re.sub(r"\s+", "", re.sub(r"<[^>]+>|&nbsp;|­", "", c)) for c in re.findall(r"<t[dh].*?</t[dh]>", r, re.S)]
            if len(z) >= 6 and z[0].isdigit() and z[1].isdigit():
                zeilen.append((int(z[0]), int(z[1]), [float(x.replace(".", "").replace(",", ".")) for x in z[2:6]]))
    if len(zeilen) < 200: raise RuntimeError(f"EPX-Tabelle unvollständig: {len(zeilen)} Zeilen")
    zeilen.sort()
    ok = [(y, m) for y, m, _ in zeilen]
    assert len(set(ok)) == len(ok), "doppelte Monate"
    assert all(50 < v < 400 for _, _, w in zeilen for v in w), "Wert außerhalb des plausiblen Bereichs"
    with open(os.path.join(DATEN, "eu_epx.csv"), "w", encoding="utf-8") as f:
        f.write("jahr;WHG;NEU;BEST;GES\n")
        for y, m, w in zeilen: f.write(f"{y}-{m:02d};" + ";".join(f"{v:.2f}" for v in w) + "\n")
    print(f"  EPX: {len(zeilen)} Monate, zuletzt {zeilen[-1][0]}-{zeilen[-1][1]:02d}, Gesamtindex {zeilen[-1][2][3]}")

if __name__ == "__main__":
    epx()
