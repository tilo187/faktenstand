"""Destatis-Grafikdaten: liest die CSV hinter den interaktiven Grafiken auf www.destatis.de
(Attribut data-chart-csvurl) und schreibt die CSV in content/daten neu.
Aufruf: python pipeline/destatis_csv.py
GENESIS bleibt dafür unnötig. Die Fertigstellungen (wohn_bau.csv, Spalte FERTIG) erscheinen nur
einmal im Jahr in einer Pressemitteilung (Mai) und werden von Hand nachgetragen; das Skript meldet,
wenn sie fehlen."""
import csv, io, os, re, sys, requests

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATEN = os.path.join(ROOT, "content", "daten")
H = {"User-Agent": "Mozilla/5.0 (Faktenstand-Pipeline)"}
SEITEN = {
    "genehmigte-wohnungen-monat": "https://www.destatis.de/DE/Themen/Branchen-Unternehmen/Bauen/_inhalt.html",
    "real-nominallohnindex": "https://www.destatis.de/DE/Themen/Arbeit/Verdienste/Realloehne-Nominalloehne/_inhalt.html",
    "real-nominallohnindex-quartal": "https://www.destatis.de/DE/Themen/Arbeit/Verdienste/Realloehne-Nominalloehne/_inhalt.html",
    "mindestsicherung-laender": "https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Soziales/Mindestsicherung/_inhalt.html",
    "pflege-beduerftige-insgesamt": "https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Gesundheit/Pflege/_inhalt.html",
}
LAENDER = {"Baden-Württemberg": "DE1", "Bayern": "DE2", "Berlin": "DE3", "Brandenburg": "DE4", "Bremen": "DE5", "Hamburg": "DE6",
           "Hessen": "DE7", "Mecklenburg-Vorpommern": "DE8", "Niedersachsen": "DE9", "Nordrhein-Westfalen": "DEA",
           "Rheinland-Pfalz": "DEB", "Saarland": "DEC", "Sachsen": "DED", "Sachsen-Anhalt": "DEE", "Schleswig-Holstein": "DEF", "Thüringen": "DEG"}

def csv_url(stem):
    html = requests.get(SEITEN[stem], headers=H, timeout=60).text
    for u in re.findall(r'data-chart-csvurl="([^"]+)"', html):
        u = u.replace("&amp;", "&")
        if re.search(r"/" + re.escape(stem) + r"\.csv", u): return u
    raise RuntimeError(f"keine CSV {stem} auf {SEITEN[stem]}")

def lade(stem):
    r = requests.get(csv_url(stem), headers=H, timeout=60); r.raise_for_status()
    t = r.content.decode("utf-8-sig", errors="replace")
    return [row for row in csv.reader(io.StringIO(t), delimiter=";") if row][1:]

def zahl(s): return float(s.replace(".", "").replace(",", ".")) if "," in s else float(s)

def schreibe(name, kopf, zeilen):
    p = os.path.join(DATEN, name); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    neu = ";".join(kopf) + "\n" + "\n".join(";".join(str(x) for x in z) for z in zeilen) + "\n"
    open(p, "w", encoding="utf-8").write(neu)
    print(("geändert " if neu != alt else "gleich   ") + name, "letzte Zeile:", zeilen[-1][0])
    return neu != alt

def wohnungsbau():
    rows = lade("genehmigte-wohnungen-monat")
    mon = [(f"{d[:4]}-{d[5:7]}", zahl(o)) for d, o, *_ in rows]
    schreibe("wohn_genehm_monat.csv", ["jahr", "GENEHM"], mon)
    # Jahreswerte: vorhandene Zeilen bleiben (Tabellenwerte haben Vorrang), neue vollständige Jahre als Monatssumme
    p = os.path.join(DATEN, "wohn_bau.csv")
    alt = {r["jahr"]: r for r in csv.DictReader(open(p, encoding="utf-8"), delimiter=";")}
    summen = {}
    for m, v in mon: summen.setdefault(m[:4], []).append(v)
    for j, vs in summen.items():
        if len(vs) == 12 and (j not in alt or not alt[j]["GENEHM"]):
            alt.setdefault(j, {"jahr": j, "FERTIG": "", "GENEHM": ""})["GENEHM"] = str(round(sum(vs) * 1000))
            print("  neues Genehmigungsjahr aus Monatssumme:", j)
    zeilen = [[j, alt[j]["FERTIG"], alt[j]["GENEHM"]] for j in sorted(alt)]
    schreibe("wohn_bau.csv", ["jahr", "FERTIG", "GENEHM"], zeilen)
    if not zeilen[-1][1]: print("  HINWEIS: Fertigstellungen", zeilen[-1][0], "fehlen (Destatis-PM im Mai, von Hand nachtragen)")

def reallohn():
    a = lade("real-nominallohnindex")
    schreibe("arb_reallohn.csv", ["jahr", "REAL", "NOMINAL", "VPI"], [[r[0]] + [zahl(x) for x in r[1:4]] for r in a])
    q = lade("real-nominallohnindex-quartal")
    schreibe("arb_reallohn_q.csv", ["jahr", "REAL", "NOMINAL", "VPI"],
             [[f"{r[0][:4]}-Q{(int(r[0][5:7]) - 1) // 3 + 1}"] + [zahl(x) for x in r[1:4]] for r in q])

def mindestsicherung():
    rows = lade("mindestsicherung-laender")
    p = os.path.join(DATEN, "soz_mindest_laender.csv")
    kopf, werte = [l.strip().split(";") for l in open(p, encoding="utf-8")][:2]
    alt = dict(zip(kopf, werte))
    neu = {LAENDER[n.strip()]: zahl(v) for n, v in rows}
    geaendert = any(abs(neu[k] - float(alt.get(k, "nan"))) > 1e-9 for k in neu)
    if geaendert:
        print("  HINWEIS: Mindestsicherungsquoten haben sich geändert. Neues Berichtsjahr? Jahr und Bundeswert (Spalte DE) von Hand prüfen:", p)
    schreibe("soz_mindest_laender.csv", ["jahr"] + list(neu) + ["DE"], [[alt["jahr"]] + list(neu.values()) + [alt["DE"]]])

def pflege():
    rows = lade("pflege-beduerftige-insgesamt")
    schreibe("ge_pflegebeduerftige.csv", ["jahr", "PFLEGE"], [[r[0].strip('"'), zahl(r[1])] for r in rows])

if __name__ == "__main__":
    fehler = 0
    for f in (wohnungsbau, reallohn, mindestsicherung, pflege):
        try: f()
        except Exception as e: fehler += 1; print("FEHLER", f.__name__, repr(e)[:200])
    sys.exit(1 if fehler else 0)
