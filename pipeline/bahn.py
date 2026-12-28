"""Deutsche Bahn: Pünktlichkeitswerte der letzten 14 Monate (deutschebahn.com, Seite „Pünktlichkeitswerte“).
Die Seite zeigt nur ein rollierendes Fenster. Das Skript führt die Werte in content/daten/db_puenktlichkeit_monat.csv
fort: neue Monate kommen dazu, vorhandene Monate werden mit dem jüngsten Stand überschrieben, ältere bleiben stehen.
Aufruf: python pipeline/bahn.py"""
import os, re, html
import pandas as pd, requests
ROOT = os.path.join(os.path.dirname(__file__), "..")
CSV = os.path.join(ROOT, "content", "daten", "db_puenktlichkeit_monat.csv")
URL = "https://www.deutschebahn.com/de/konzern/konzernprofil/zahlen_fakten/puenktlichkeitswerte-6878476"
MON = {"Jan": 1, "Feb": 2, "Mär": 3, "Mrz": 3, "Apr": 4, "Mai": 5, "Jun": 6, "Jul": 7, "Aug": 8, "Sep": 9, "Okt": 10, "Nov": 11, "Dez": 12}
ZEILEN = {"Betriebliche Pünktlichkeit Personenverkehr": "PV", "Betriebliche Pünktlichkeit Fernverkehr": "FERN",
          "Reisendenpünktlichkeit Fernverkehr": "FERN_REISENDE", "Betriebliche Pünktlichkeit Nahverkehr": "NAH"}

def tabelle():
    r = requests.get(URL, headers={"User-Agent": "Mozilla/5.0 (Faktenstand-Pipeline)"}, timeout=60); r.raise_for_status()
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", "", r.content.decode("utf-8", "replace"))
    titel = html.unescape(re.search(r"(?s)<title[^>]*>(.*?)</title>", t).group(1)).strip()
    tb = next(x for x in re.findall(r"(?s)<table.*?</table>", t) if "Pünktlichkeit" in html.unescape(x))
    rows = [[html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"(?s)<t[hd][^>]*>(.*?)</t[hd]>", tr)] for tr in re.findall(r"(?s)<tr.*?</tr>", tb)]
    jahre = rows[1][1:]; monate = rows[2][1:]
    perioden, j = [], None
    for k, m in enumerate(monate):
        if k < len(jahre) and jahre[k]: j = int(jahre[k])
        perioden.append(f"{j}-{MON[m[:3]]:02d}")
    # Jahreswechsel prüfen: Monate müssen lückenlos aufsteigen
    p = pd.PeriodIndex(perioden, freq="M"); assert all((p[1:] - p[:-1]).map(lambda x: x.n) == 1), perioden
    d = {}
    for r in rows[3:]:
        if r and r[0] in ZEILEN: d[ZEILEN[r[0]]] = [float(x.replace(",", ".")) if x else None for x in r[1:len(perioden) + 1]]
    df = pd.DataFrame(d, index=perioden); df.index.name = "jahr"
    return df[["FERN", "FERN_REISENDE", "NAH", "PV"]], titel

def main():
    neu, titel = tabelle()
    alt = pd.read_csv(CSV, sep=";", index_col=0, dtype={"jahr": str}) if os.path.exists(CSV) else neu.iloc[0:0]
    df = pd.concat([alt[~alt.index.isin(neu.index)], neu]).sort_index()
    vorher = open(CSV, encoding="utf-8").read() if os.path.exists(CSV) else ""
    txt = df.to_csv(sep=";", float_format="%.1f"); open(CSV, "w", encoding="utf-8").write(txt)
    print(("geändert " if txt != vorher else "gleich   ") + "db_puenktlichkeit_monat.csv", df.index[0], "–", df.index[-1], df.iloc[-1].to_dict(), "|", titel)
    return df.index[-1]

if __name__ == "__main__":
    main()
