"""Bundesbank-Zeitreihen (saisonbereinigte Arbeitsmarktdaten auf Basis der Bundesagentur für Arbeit).
Aufruf: python pipeline/bundesbank.py   -> content/daten/bbk_arbeitsmarkt.csv (jahr;UNE;VAC, Tsd.)
Die Bundesbank-API (api.statistiken.bundesbank.de) ist aus der Arbeitsumgebung nicht erreichbar,
der CSV-Download auf www.bundesbank.de schon."""
import os, sys, requests

ROOT = os.path.join(os.path.dirname(__file__), "..")
DATEN = os.path.join(ROOT, "content", "daten")
URL = "https://api.statistiken.bundesbank.de/rest/download/{}/{}?format=csv&lang=de"   # Bundesbank-API (aktuell)
URL_ALT = "https://www.bundesbank.de/statistic-rmi/StatisticDownload?tsId={}&its_csvFormat=de&its_fileFormat=csv&mode=its"   # Ersatz, Stand eingefroren Mitte 2026
ECB = "https://data-api.ecb.europa.eu/service/data/{}?format=csvdata&startPeriod={}"
REIHEN = {
    "UNE": "BBDL1.M.DE.Y.UNE.UBA000.A0000.A01.D00.0.ABA.A",   # Arbeitslose (BA), saison- und kalenderbereinigt, Tsd.
    "VAC": "BBDL1.M.DE.Y.VAC.VBA000.A0000.A00.D00.0.ABA.A",   # Gemeldete Arbeitsstellen, saison- und kalenderbereinigt, Tsd.
}

def reihe(ts):
    flow, key = ts.split(".", 1)
    try:
        r = requests.get(URL.format(flow, key), timeout=60); r.raise_for_status()
    except Exception:
        r = requests.get(URL_ALT.format(ts), timeout=60); r.raise_for_status()
    out, stand = {}, ""
    for z in r.content.decode("utf-8-sig", errors="replace").splitlines():
        t = z.split(";")
        if t[0] in ("Stand vom", "Stand"): stand = t[1].split(" ")[0]
        if len(t) >= 2 and len(t[0]) == 7 and t[0][4] == "-" and t[1].strip() not in ("", "."):
            out[t[0]] = float(t[1].replace(".", "").replace(",", "."))
    return out, stand

def arbeitsmarkt():
    daten, staende = {}, []
    for k, ts in REIHEN.items():
        d, s = reihe(ts); daten[k] = d; staende.append(s)
    monate = sorted(set(daten["UNE"]) | set(daten["VAC"]))
    monate = [m for m in monate if m >= "2005-01"]
    p = os.path.join(DATEN, "bbk_arbeitsmarkt.csv"); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    neu = "jahr;UNE;VAC\n" + "".join(f"{m};{daten['UNE'].get(m, '')};{daten['VAC'].get(m, '')}\n" for m in monate)
    open(p, "w", encoding="utf-8").write(neu)
    print(("geändert " if neu != alt else "gleich   ") + "bbk_arbeitsmarkt.csv", "letzter Monat:", monate[-1], "Stand Bundesbank:", ", ".join(sorted(set(staende))))

ZINSEN = {  # MFI-Zinsstatistik Neugeschäft, Wohnungsbaukredite an private Haushalte; EZB-Hauptrefinanzierungssatz
    "GESAMT": "BBIM1.M.DE.B.A2C.A.C.A.2250.EUR.N",   # effektiver Jahreszins einschl. Kosten, insgesamt (SUD131)
    "F": "BBIM1.M.DE.B.A2C.F.R.A.2250.EUR.N",        # variabel oder bis 1 Jahr (SUD116)
    "I": "BBIM1.M.DE.B.A2C.I.R.A.2250.EUR.N",        # über 1 bis 5 Jahre (SUD117)
    "O": "BBIM1.M.DE.B.A2C.O.R.A.2250.EUR.N",        # über 5 bis 10 Jahre (SUD118)
    "P": "BBIM1.M.DE.B.A2C.P.R.A.2250.EUR.N",        # über 10 Jahre (SUD119)
    "VOL": "BBIM1.M.DE.B.A2C.A.B.A.2250.EUR.N",      # Neugeschäftsvolumen, Mio. EUR (SUD231)
    "MRO": "BBIN1.M.D0.ECB.ECBMIN.EUR.ME",           # EZB-Hauptrefinanzierungssatz, Monatsende (SU0202)
}

def schreibe(name, kopf, daten, ab):
    monate = sorted(set().union(*[set(daten[k]) for k in kopf])); monate = [m for m in monate if m >= ab]
    p = os.path.join(DATEN, name); alt = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    neu = "jahr;" + ";".join(kopf) + "\n" + "".join(f"{m};" + ";".join(str(daten[k].get(m, "")) for k in kopf) + "\n" for m in monate)
    open(p, "w", encoding="utf-8").write(neu)
    print(("geändert " if neu != alt else "gleich   ") + name, "letzter Monat:", monate[-1])

def ecb_monatsende(key, start="1999-01-01"):
    """EZB-Tageswerte (z. B. Einlagensatz) -> Wert am Monatsende."""
    import csv, io
    r = requests.get(ECB.format(key, start), timeout=90); r.raise_for_status()
    out = {}
    for row in csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))):
        if row.get("OBS_VALUE") not in (None, ""): out[row["TIME_PERIOD"][:7]] = float(row["OBS_VALUE"])   # sortiert, letzter Tag des Monats gewinnt
    return out

def zinsen():
    d, staende = {}, set()
    for k, ts in ZINSEN.items():
        d[k], s = reihe(ts); staende.add(s)
    try:
        d["DFR"] = ecb_monatsende("FM/D.U2.EUR.4F.KR.DFR.LEV")
        heute = __import__("datetime").date.today().strftime("%Y-%m")
        d["DFR"].pop(heute, None)   # laufender Monat ist noch kein Monatsende
    except Exception as e:
        d["DFR"] = {}; print("  EZB-Einlagensatz nicht abrufbar:", repr(e)[:120])
    schreibe("bbk_bauzinsen.csv", ["GESAMT", "F", "I", "O", "P"], d, "2003-01")
    schreibe("bbk_baukredite.csv", ["VOL"], d, "2003-01")
    if d["DFR"]:
        heute = __import__("datetime").date.today().strftime("%Y-%m")
        d["MRO"] = {m: v for m, v in d["MRO"].items() if m < heute}
    # Leitzinsbeschlüsse nach dem letzten Bundesbank-Stand: von Hand gepflegt (ezb_leitzins_manuell.csv), Bundesbank und EZB haben Vorrang.
    # Steht dort der laufende Monat, bleibt er stehen (Beschluss gilt schon, nächste Sitzung erst später)
    import csv
    pm = os.path.join(DATEN, "ezb_leitzins_manuell.csv")
    if os.path.exists(pm):
        for r in csv.DictReader(open(pm, encoding="utf-8"), delimiter=";"):
            for s in ("MRO", "DFR"):
                if d["DFR"] and r.get(s): d[s].setdefault(r["jahr"], float(r[s]))
    schreibe("bbk_leitzins.csv", ["MRO", "DFR"], d, "1999-01")
    print("  Stand Bundesbank:", ", ".join(sorted(staende)))

def ezb_reihe(key, start="2003-01"):
    import csv, io
    r = requests.get(ECB.format(key, start), timeout=90); r.raise_for_status()
    return {row["TIME_PERIOD"]: float(row["OBS_VALUE"]) for row in csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))) if row.get("OBS_VALUE")}

MIR = {   # EZB-Zinsstatistik (MIR), Deutschland und Euroraum
    "zi_sparzinsen.csv": {"TAG": "MIR/M.DE.B.L21.A.R.A.2250.EUR.N", "FEST1": "MIR/M.DE.B.L22.F.R.A.2250.EUR.N",
                          "FEST2": "MIR/M.DE.B.L22.H.R.A.2250.EUR.N", "SPAR": "MIR/M.DE.B.L23.D.R.A.2250.EUR.N"},
    "zi_unternehmen.csv": {"DE": "MIR/M.DE.B.A2I.AM.R.A.2240.EUR.N", "EA": "MIR/M.U2.B.A2I.AM.R.A.2240.EUR.N",
                           "VAR": "MIR/M.DE.B.A2A.F.R.A.2240.EUR.N", "LANG": "MIR/M.DE.B.A2A.J.R.A.2240.EUR.N"},
}

def mir():
    for datei, reihen in MIR.items():
        d = {k: ezb_reihe(v) for k, v in reihen.items()}
        schreibe(datei, list(reihen), d, "2003-01")

ZINSSTRUKTUR = {   # Zinsstrukturkurve (Svensson-Methode), Monatswerte
    "PF5": "BBSIS.M.I.ZST.ZI.EUR.S122.B.A100.R05XX.R.A.A._Z._Z.A",    # Hypotheken- und Öffentliche Pfandbriefe, 5 Jahre RLZ
    "PF10": "BBSIS.M.I.ZST.ZI.EUR.S122.B.A100.R10XX.R.A.A._Z._Z.A",   # Pfandbriefe, 10 Jahre RLZ
    "BU5": "BBSIS.M.I.ZST.ZI.EUR.S1311.B.A604.R05XX.R.A.A._Z._Z.A",   # Börsennotierte Bundeswertpapiere, 5 Jahre RLZ
    "BU10": "BBSIS.M.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A",  # Bundeswertpapiere, 10 Jahre RLZ
}

def zinsstruktur():
    d, staende = {}, set()
    for k, ts in ZINSSTRUKTUR.items():
        d[k], s = reihe(ts); staende.add(s)
    schreibe("bbk_zinsstruktur.csv", list(ZINSSTRUKTUR), d, "2000-01")
    print("  Stand Bundesbank Zinsstruktur:", ", ".join(sorted(staende)))

if __name__ == "__main__":
    fehler = 0
    for f in (arbeitsmarkt, zinsen, zinsstruktur, mir):
        try: f()
        except Exception as e: fehler += 1; print("FEHLER bundesbank", f.__name__, repr(e)[:200])
    sys.exit(1 if fehler else 0)
