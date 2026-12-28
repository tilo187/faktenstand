"""Regionaldatenbank Deutschland (www.regionalstatistik.de, Konto in .zugangsdaten/regionalstatistik.txt).
Verfügbares Einkommen der privaten Haushalte je Einwohner nach Bundesland (VGR der Länder, Tabelle 82000-07-01-4-B).
Die Tabelle liefert Kreise: Je Kreis Einkommen (Tsd. EUR) und Einkommen je Einwohner. Daraus ergibt sich die
Einwohnerzahl, die das Rechenwerk verwendet; Land und Bund sind Summe Einkommen / Summe Einwohner.
Aufruf: python pipeline/regional.py  -> content/daten/reg_einkommen_laender.csv"""
import os, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import genesis

ROOT = os.path.join(os.path.dirname(__file__), "..")
NUTS = {"01": "DEF", "02": "DE6", "03": "DE9", "04": "DE5", "05": "DEA", "06": "DE7", "07": "DEB", "08": "DE1",
        "09": "DE2", "10": "DEC", "11": "DE3", "12": "DE4", "13": "DE8", "14": "DED", "15": "DEE", "16": "DEG"}

def einkommen():
    df = genesis.tabelle("82000-07-01-4-B", regio=True, startyear="1995")
    df = df[df["1_variable_attribute_code"].str.len() == 5].copy()
    df["v"] = pd.to_numeric(df["value"].astype(str).str.replace(",", "."), errors="coerce")
    je = df.value_variable_label.str.contains("je Einw")
    a = df[~je].set_index(["time", "1_variable_attribute_code"]).v
    p = df[je].set_index(["time", "1_variable_attribute_code"]).v
    j = pd.DataFrame({"a": a, "p": p}).dropna().reset_index()
    j["ew"] = j.a / j.p; j["land"] = j["1_variable_attribute_code"].str[:2]
    land = j.groupby(["time", "land"]).agg(a=("a", "sum"), ew=("ew", "sum"))
    pc = (land.a / land.ew).unstack()
    # nur Jahre, in denen alle 16 Länder vollständig sind
    n_kreise = j.groupby("time")["1_variable_attribute_code"].nunique()
    pc = pc[pc.notna().all(axis=1)]
    de = j.groupby("time").agg(a=("a", "sum"), ew=("ew", "sum"))
    pc["DE"] = (de.a / de.ew).reindex(pc.index)
    pc = pc.rename(columns=NUTS)[list(NUTS.values()) + ["DE"]].round(0)
    pc.index.name = "jahr"
    p_out = os.path.join(ROOT, "content", "daten", "reg_einkommen_laender.csv")
    alt = open(p_out, encoding="utf-8").read() if os.path.exists(p_out) else ""
    neu = pc.to_csv(sep=";", float_format="%.0f")
    open(p_out, "w", encoding="utf-8").write(neu)
    print(("geändert " if neu != alt else "gleich   ") + "reg_einkommen_laender.csv", f"{pc.index.min()}–{pc.index.max()}", "Kreise je Jahr:", sorted(set(n_kreise.tolist())))

def _norm(t):
    import re
    n, _, typ = t.partition(", "); typ = typ.lower()
    n = re.sub(r"\s*\(nuts \d+\)", "", n.lower()).replace("ß", "ss").replace(", stadt", "")
    n = re.sub(r"[^a-zäöüé0-9 ]", " ", n); n = re.sub(r"\s+", " ", n).strip()
    return n, ("s" if ("kreisfrei" in typ or "stadtkreis" in typ) else "l")

SONDER = {"03403": "DE943", "03455": "DE94A", "10041": "DEC01"}   # Namensabweichungen AGS -> NUTS 3

def _zuordnung(aktuell, jahr):
    """AGS (5-stellig) -> NUTS-3-Code (Eurostat 2024) über den Kreisnamen."""
    import karte
    from eurostat import fetch
    ids = list(karte.kreise("DE").keys())
    _, m = fetch("nama_10r_3gdp", {"geo": ids, "unit": "MIO_EUR", "sinceTimePeriod": str(jahr)})
    lab = m["labels"]["geo"]; E = {}
    for g in ids: E.setdefault(_norm(lab.get(g, g)), []).append(g)
    mp, fehl = {}, []
    for _, r in aktuell.drop_duplicates("1_variable_attribute_code").iterrows():
        a, l = r["1_variable_attribute_code"], r["1_variable_attribute_label"]
        k = _norm(l); c = SONDER.get(a) and [SONDER[a]] or E.get(k) or E.get((k[0], "l" if k[1] == "s" else "s"))
        if c and len(c) == 1: mp[a] = c[0]
        else: fehl.append((a, l))
    if fehl or len(mp) != len(set(mp.values())): raise RuntimeError(f"Zuordnung AGS->NUTS unvollständig: {fehl[:8]}")
    return mp

def bip_kreise():
    """BIP je Einwohner der 400 Kreise (Tabelle 82000-01-01-4, VGR der Länder), Spalten = NUTS-3-Codes (Eurostat 2024).
    Neuere Jahre als bei Eurostat. Zuordnung AGS -> NUTS 3 über den Kreisnamen, Sonderfälle in SONDER."""
    import karte
    from eurostat import fetch
    df = genesis.tabelle("82000-01-01-4", regio=True, startyear="2015", maxalter_h=0)
    df = df[df["1_variable_attribute_code"].str.len() == 5].copy()
    df["v"] = pd.to_numeric(df["value"].astype(str).str.replace(",", "."), errors="coerce")
    jahr = df[df.value_variable_code == "BIP804"].dropna(subset=["v"]).time.max()
    aktuell = df[(df.time == jahr) & (df.value_variable_code == "BIP804")].dropna(subset=["v"])
    mp = _zuordnung(aktuell, jahr)
    p = df[(df.value_variable_code == "BIP804") & df["1_variable_attribute_code"].isin(mp)].copy()
    p["geo"] = p["1_variable_attribute_code"].map(mp)
    w = p.pivot_table(index="time", columns="geo", values="v", aggfunc="first").sort_index()
    w.index.name = "jahr"
    # Deutschland: Summe BIP / Summe Einwohner (Einwohner = BIP / BIP je Kopf)
    b = df[df.value_variable_code == "BIP802"].copy(); b["v"] = pd.to_numeric(b["value"].astype(str).str.replace(",", "."), errors="coerce")
    b = b[b["1_variable_attribute_code"].isin(mp)].pivot_table(index="time", columns="1_variable_attribute_code", values="v", aggfunc="first")
    pk = p.pivot_table(index="time", columns="1_variable_attribute_code", values="v", aggfunc="first")
    ew = (b / pk).sum(axis=1, min_count=1); w["DE"] = (b.sum(axis=1) / ew).round(0)
    out = os.path.join(ROOT, "content", "daten", "reg_bip_kreise.csv")
    w.round(0).to_csv(out, sep=";", float_format="%.0f")
    nm = pd.DataFrame({"geo": [mp[a] for a in mp], "name": [kurzname(aktuell.set_index("1_variable_attribute_code")["1_variable_attribute_label"][a]) for a in mp]})
    nm.loc[len(nm)] = ["DE", "Deutschland"]
    nm.to_csv(os.path.join(ROOT, "content", "daten", "reg_bip_kreise_namen.csv"), sep=";", index=False)
    print("reg_bip_kreise.csv", f"{w.index.min()}–{w.index.max()}", len(mp), "Kreise")

def einkommen_kreise_karte():
    """Verfügbares Einkommen der privaten Haushalte je Einwohner nach Kreisen (82000-07-01-4-B), Spalten = NUTS-3-Codes."""
    df = genesis.tabelle("82000-07-01-4-B", regio=True, startyear="2015", maxalter_h=0)
    df = df[df["1_variable_attribute_code"].str.len() == 5].copy()
    df["v"] = pd.to_numeric(df["value"].astype(str).str.replace(",", "."), errors="coerce")
    je = df.value_variable_label.str.contains("je Einw")
    jahr = df[je].dropna(subset=["v"]).time.max()
    aktuell = df[je & (df.time == jahr)].dropna(subset=["v"])
    mp = _zuordnung(aktuell, jahr)
    p = df[je & df["1_variable_attribute_code"].isin(mp)].copy(); p["geo"] = p["1_variable_attribute_code"].map(mp)
    w = p.pivot_table(index="time", columns="geo", values="v", aggfunc="first").sort_index(); w.index.name = "jahr"
    a = df[~je & df["1_variable_attribute_code"].isin(mp)].pivot_table(index="time", columns="1_variable_attribute_code", values="v", aggfunc="first")
    pk = p.pivot_table(index="time", columns="1_variable_attribute_code", values="v", aggfunc="first")
    w["DE"] = (a.sum(axis=1) / (a / pk).sum(axis=1, min_count=1)).round(0)
    w.round(0).to_csv(os.path.join(ROOT, "content", "daten", "reg_einkommen_kreise_karte.csv"), sep=";", float_format="%.0f")
    print("reg_einkommen_kreise_karte.csv", f"{w.index.min()}–{w.index.max()}", len(mp), "Kreise")

def _karte_csv(code, waehle, out, von, bis, je_jahr=False, de=None):
    """Kreiswerte einer Regionalstatistik-Tabelle als CSV (Zeilen Jahr, Spalten NUTS 3). waehle(df) liefert die Zeilen des Merkmals."""
    teile, bunde = [], []
    for j in (range(von, bis + 1) if je_jahr else [None]):
        kw = {"startyear": str(j), "endyear": str(j)} if je_jahr else {"startyear": str(von)}
        d = genesis.tabelle(code, regio=True, maxalter_h=24, **kw)
        bund = waehle(d[d["1_variable_attribute_code"] == "DG"].copy()); bund["v"] = pd.to_numeric(bund["value"].astype(str).str.replace(",", "."), errors="coerce"); bund["time"] = bund["time"].str[:4]
        bunde.append(bund)
        d = waehle(d[d["1_variable_attribute_code"].str.len() == 5].copy())
        d["v"] = pd.to_numeric(d["value"].astype(str).str.replace(",", "."), errors="coerce"); d["time"] = d["time"].str[:4]
        teile.append(d)
    df = pd.concat(teile, ignore_index=True)
    jahr = df.dropna(subset=["v"]).time.max()
    mp = _zuordnung(df[df.time == jahr].dropna(subset=["v"]).drop_duplicates("1_variable_attribute_code"), jahr)
    p = df[df["1_variable_attribute_code"].isin(mp)].copy(); p["geo"] = p["1_variable_attribute_code"].map(mp)
    w = p.pivot_table(index="time", columns="geo", values="v", aggfunc="first").sort_index(); w.index.name = "jahr"
    w["DE"] = pd.concat(bunde).drop_duplicates("time", keep="first").set_index("time").v.reindex(w.index)
    w.round(1).to_csv(os.path.join(ROOT, "content", "daten", out), sep=";", float_format="%.1f")
    print(out, f"{w.index.min()}–{w.index.max()}", len(mp), "Kreise")

def alq_kreise():
    """Arbeitslosenquote (alle zivilen Erwerbspersonen), Jahresdurchschnitt, 13211-02-05-4; Deutschland aus derselben Tabelle."""
    def waehle(d): return d[d.value_variable_label.str.contains("auf alle zivile") & d["2_variable_attribute_label"].isna()]
    _karte_csv("13211-02-05-4", waehle, "reg_alq_kreise.csv", 2015, 2025, je_jahr=True)

def alter_kreise():
    """Durchschnittsalter der Bevölkerung am 31.12. (insgesamt), 12411-07-01-4."""
    _karte_csv("12411-07-01-4", lambda d: d[d["2_variable_attribute_label"] == "Insgesamt"], "reg_alter_kreise.csv", 2015, 2025)

def kurzname(lab):
    for suf, vor in ((", kreisfreie Stadt", ""), (", Stadtkreis", ""), (", Landkreis", "Lkr. "), (", Kreis", "Kreis "), (", Regionalverband", "Regionalverband "), (", Region", "Region ")):
        if suf in lab:
            name = lab.split(suf)[0]
            return (vor + name).strip()
    return lab.split(",")[0].strip()

def kreise(n=10):
    """Höchste und niedrigste Werte je Einwohner im neuesten Jahr (Kreise und kreisfreie Städte) plus Deutschland."""
    df = genesis.tabelle("82000-07-01-4-B", regio=True, startyear="2020")
    df = df[df["1_variable_attribute_code"].str.len() == 5].copy()
    df["v"] = pd.to_numeric(df["value"].astype(str).str.replace(",", "."), errors="coerce")
    je = df.value_variable_label.str.contains("je Einw")
    jahr = df[je].dropna(subset=["v"]).time.max()
    k = df[je & (df.time == jahr)].dropna(subset=["v"])
    a = df[~je & (df.time == jahr)].set_index("1_variable_attribute_code").v
    k = k.set_index("1_variable_attribute_code")
    ew = (a / k.v).sum(); de = round(a.sum() / ew)
    k["name"] = k["1_variable_attribute_label"].map(kurzname)
    doppelt = k["name"].duplicated(keep=False)
    k.loc[doppelt, "name"] = k.loc[doppelt, "1_variable_attribute_label"].str.split(",").str[0] + " (" + k.loc[doppelt, "1_variable_attribute_label"].str.split(", ").str[1] + ")"
    k = k.sort_values("v", ascending=False)
    wahl = pd.concat([k.head(n), k.tail(n)])
    cols = list(wahl["name"]) + ["Deutschland"]
    vals = [str(int(round(x))) for x in wahl.v] + [str(int(de))]
    p_out = os.path.join(ROOT, "content", "daten", "reg_einkommen_kreise.csv")
    open(p_out, "w", encoding="utf-8").write("jahr;" + ";".join(cols) + "\n" + jahr + ";" + ";".join(vals) + "\n")
    print("reg_einkommen_kreise.csv", jahr, "Kreise:", len(k), "höchster:", wahl.iloc[0]["name"], int(wahl.iloc[0].v), "niedrigster:", wahl.iloc[-1]["name"], int(wahl.iloc[-1].v))

if __name__ == "__main__":
    fehler = 0
    for f in (einkommen, kreise, bip_kreise, einkommen_kreise_karte):
        try: f()
        except Exception as e: fehler += 1; print("FEHLER regional", f.__name__, repr(e)[:200])
    sys.exit(1 if fehler else 0)
