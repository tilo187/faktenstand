"""Liest content/*.yaml, ruft Eurostat ab, rechnet um und schreibt data/<id>.json."""
import json, os, re, sys, math
import yaml, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
from eurostat import fetch

ROOT = os.path.join(os.path.dirname(__file__), "..")
CFG = yaml.safe_load(open(os.path.join(ROOT, "config.yaml"), encoding="utf-8"))

def resolve_geo(v):
    if isinstance(v, str) and v.startswith("@"):
        out = []
        for part in v[1:].split("+"):
            if part == "nuts3_de":
                import karte; out += list(karte.kreise("DE").keys()); continue
            out += CFG[part] if part in CFG else [part]
        return out
    return v

_hicp = {}
def hicp(geos):
    need = sorted({("DE" if (g.startswith("DE") and len(g) > 2) else g) for g in geos} - set(_hicp))
    if need:
        df, _ = fetch("prc_hicp_ainr", {"geo": need, "coicop18": "TOTAL", "unit": "INX_A_AVG"})
        for g, sub in df.groupby("geo"):
            _hicp[g] = {int(t): v for t, v in zip(sub.time, sub.value)}
    return _hicp

def deflator(geo):
    g = "DE" if (geo.startswith("DE") and len(geo) > 2) else geo
    return _hicp.get(g, {})

def label_for(code, dim, meta, spec):
    labs = (spec.get("reihen") or {}).get("labels") or {}
    if code in labs: return labs[code]
    if dim == "geo" and code in CFG.get("kurznamen", {}): return CFG["kurznamen"][code]
    return meta["labels"].get(dim, {}).get(code, code)

def build_chart(spec):
    qs = spec["quelle"] if isinstance(spec["quelle"], list) else [spec["quelle"]]
    parts, metas = [], []
    for q in qs:
        if q.get("csv"):
            raw = pd.read_csv(os.path.join(ROOT, "content", "daten", q["csv"]), sep=";", dtype={"jahr": str})
            d0 = raw.melt(id_vars="jahr", var_name=spec["reihen"]["dim"], value_name="value").dropna(subset=["value"]).rename(columns={"jahr": "time"})
            m0 = {"label": q.get("titel", ""), "updated": q.get("stand", ""), "url": q.get("url", ""), "labels": {}}
            if q.get("namen"):
                nm = pd.read_csv(os.path.join(ROOT, "content", "daten", q["namen"]), sep=";", dtype=str)
                m0["labels"][spec["reihen"]["dim"]] = dict(zip(nm.geo, nm.name))
            parts.append(d0); metas.append((q, m0, {})); continue
        if q.get("oecd"):
            import oecd
            o = q["oecd"]; d0, m0 = oecd.fetch(o["flow"], o["key"], o["start"])
            parts.append(d0); metas.append((q, m0, {"geo": list((spec.get("reihen") or {}).get("labels", {}).keys())})); continue
        f = {k: resolve_geo(v) for k, v in q["filter"].items()}
        d0, m0 = fetch(q["dataset"], f)
        if q.get("als"):
            d0 = d0[["time", "value"]].copy(); d0["reihe"] = q["als"]
        parts.append(d0); metas.append((q, m0, f))
    df = pd.concat(parts, ignore_index=True)
    q, meta, filt = metas[0]
    rdim = spec["reihen"]["dim"]
    zeit = spec.get("zeit", "jahr")
    df = df.copy()
    if zeit == "halbjahr_mittel":
        df["year"] = df.time.str[:4].astype(int)
        cnt = df.groupby([rdim, "year"]).value.transform("count")
        df = df[cnt == 2].groupby([rdim, "year"], as_index=False).value.mean()
        periode = None
    elif zeit == "monat":
        df["year"] = df.time  # Monatslabel JJJJ-MM, wird unten in Dezimaljahr umgerechnet
        periode = "monat"
    elif zeit == "quartal":
        df["year"] = df.time  # Quartalslabel JJJJ-Qn, wird unten in Dezimaljahr umgerechnet
        periode = "quartal"
    elif zeit in ("halbjahr_letztes", "perioden"):
        df["year"] = df.time  # keep semester label
        periode = "halbjahr"
    else:
        df["year"] = df.time.astype(int)
        periode = None
    su = spec.get("summe_ueber")
    if su:
        keys = [c for c in df.columns if c not in ("value", su)]
        df = df.groupby(keys, as_index=False).value.sum()
    qt = spec.get("quote")
    if qt:
        zl = qt["zaehler"] if isinstance(qt["zaehler"], list) else [qt["zaehler"]]
        keys = [c for c in df.columns if c not in ("value", qt["dim"], "time")]
        num = df[df[qt["dim"]].isin(zl)].groupby(keys, as_index=False).value.sum()
        den = df[df[qt["dim"]] == qt["nenner"]][keys + ["value"]].rename(columns={"value": "den"})
        df = num.merge(den, on=keys); df["value"] = df.value / df.den * 100
    wide = df.pivot_table(index="year", columns=rdim, values="value", aggfunc="first")
    _tag = lambda i: i.map(lambda s: f"{s[6:]}-{s[3:5]}-{s[:2]}" if isinstance(s, str) and re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", s) else s)
    wide = wide.sort_index(key=_tag if wide.index.dtype == object else None)   # Stichtage TT.MM.JJJJ (Swapkurve) nach Datum
    if spec.get("je_einwohner"):
        pdf, _ = fetch("demo_gind", {"geo": list(wide.columns), "indic_de": "JAN"})
        pw = pdf.pivot_table(index="time", columns="geo", values="value"); pw.index = pw.index.astype(int)
        pw = pw.reindex(index=wide.index, columns=wide.columns)
        wide = wide / pw * spec["je_einwohner"]
    if periode is None and spec.get("start"):
        wide = wide[wide.index >= spec["start"]]
    gruppen = spec["reihen"].get("gruppen")
    if gruppen:
        g = pd.DataFrame(index=wide.index)
        for lab, codes in gruppen.items():
            s = pd.Series(0.0, index=wide.index); ok = pd.Series(False, index=wide.index)
            for c in codes:
                neg = c.startswith("-"); c = c.lstrip("-")
                if c in wide:
                    s = s + (-1 if neg else 1) * wide[c].fillna(0)
                    ok = (ok & wide[c].notna()) if (rdim == "reihe" and c != codes[0].lstrip("-")) else (ok | wide[c].notna())
            g[lab] = s.where(ok)
        rest = spec["reihen"].get("rest")
        if rest and rest["code"] in wide:
            g[rest["label"]] = (wide[rest["code"]] - g.sum(axis=1, min_count=1)).clip(lower=0)
        g = g.dropna(how="all")
        wide = g
        codes = list(wide.columns); labels = {c: c for c in codes}
    else:
        order = spec["reihen"].get("labels", {}).keys() if spec["reihen"].get("labels") and not spec.get("karte") else None
        geo_order = filt.get("geo") if rdim == "geo" else None
        codes = [c for c in (list(order) if order else (geo_order if isinstance(geo_order, list) else list(wide.columns))) if c in wide.columns]
        labels = {c: label_for(c, rdim, meta, spec) for c in codes}
        if spec.get("karte"):
            import re as _re
            def _kurz(t):
                t = _re.sub(r" \(NUTS 20\d\d\)$", "", t)
                if t.endswith(", Landkreis"): return "Lkr. " + t[:-11]
                return _re.sub(r", (Kreisfreie Stadt|Stadtkreis)$", "", t)
            labels = {c: _kurz(v) for c, v in labels.items()}
    wide = wide[codes]
    if spec.get("vorjahr") and periode == "monat":   # Vergleichslinie: Wert desselben Monats ein Jahr zuvor
        idx = list(wide.index); vj = []
        for m in idx:
            alt = f"{int(m[:4]) - 1}{m[4:]}"
            vj.append(wide.at[alt, codes[0]] if alt in wide.index else float("nan"))
        wide = wide.copy(); wide["VJ"] = vj; codes = codes + ["VJ"]; labels["VJ"] = spec["vorjahr"]
    jv = spec.get("jahresvergleich")
    if jv and periode == "monat":   # Jahre als Linien über die Monate Januar bis Dezember (x = 1..12)
        c0 = codes[0]; ser = wide[c0].dropna(); ser = ser[ser.index >= f"{jv['von']}-01"]
        jahre = sorted({m[:4] for m in ser.index}, reverse=True)
        neu = pd.DataFrame(index=range(1, 13))
        for j in jahre:
            neu[j] = [ser.get(f"{j}-{mm:02d}", float("nan")) for mm in range(1, 13)]
        codes = list(jahre); labels = {j: j for j in jahre}
        if jv.get("mittel"):
            a, b = jv["mittel"]; cols = [str(y) for y in range(a, b + 1) if str(y) in neu.columns]
            neu["MITTEL"] = neu[cols].mean(axis=1); codes.append("MITTEL"); labels["MITTEL"] = f"Durchschnitt {a}–{b}"
        wide = neu[codes]; periode = None
        if spec.get("skala"): pass
    if spec.get("skala"): wide = wide * spec["skala"]
    if spec.get("rebase"):
        b = spec["rebase"]; wide = wide / wide.loc[b] * 100
    if spec.get("index_basis"):
        b = spec["index_basis"]; abs_wide = wide.copy() * spec.get("skala_absolut", 1); wide = wide / wide.loc[b] * 100
    else:
        abs_wide = None
    ergaenzt, eg_quellen = {}, []
    for eg in (spec.get("ergaenzung") or []):
        if periode is not None: break
        # Bei index_basis stehen in der CSV Absolutwerte (Einheit wie die Quelle); der Index wird auf das Basisjahr der Quelle bezogen
        ib = spec.get("index_basis")
        e = pd.read_csv(os.path.join(ROOT, "content", "daten", eg["csv"]), sep=";", dtype={"jahr": str})
        for _, row in e.iterrows():
            yr = int(row["jahr"])
            for c in e.columns[1:]:
                if c not in wide.columns or pd.isna(row[c]): continue
                if yr not in wide.index:
                    wide.loc[yr] = float("nan")
                    if abs_wide is not None: abs_wide.loc[yr] = float("nan")
                if pd.isna(wide.at[yr, c]):  # Eurostat hat Vorrang
                    if ib:
                        a = float(row[c]) * spec.get("skala_absolut", 1)
                        abs_wide.at[yr, c] = a; wide.at[yr, c] = a / abs_wide.at[ib, c] * 100
                    else:
                        wide.at[yr, c] = float(row[c])
                    ergaenzt.setdefault(c, []).append(yr)
        wide = wide.sort_index()
        if abs_wide is not None: abs_wide = abs_wide.sort_index()
        eg_quellen.append({"dataset": eg.get("tabelle", ""), "titel": eg.get("titel", ""), "aktualisiert": eg.get("stand", ""), "url": eg.get("url", ""), "name": eg.get("name", ""), "ergaenzung": True, "hinweis": eg.get("hinweis", "")})
    ref = spec.get("referenz")
    if ref in codes:
        codes = [ref] + [c for c in codes if c != ref]
    if periode == "monat":
        years = [round(int(y[:4]) + (int(y[5:7]) - 1) / 12, 4) for y in wide.index]   # Dezimaljahr: Linienachse bleibt numerisch
    elif periode == "quartal":
        # Dezimaljahr + 0,001 als Kennung fuer Quartale (Monate liegen nie auf diesem Versatz)
        years = [round(int(y[:4]) + (int(y[6]) - 1) / 4 + 0.001, 4) for y in wide.index]
    else:
        years = [str(y) if periode else int(y) for y in wide.index]
    def col(frame, c):
        return [None if (v is None or (isinstance(v, float) and math.isnan(v))) else round(float(v), 6) for v in frame[c]]
    qa = qs[0].get("csv_absolut") if qs else None   # zweite Kennzahl aus eigener CSV (Schalter „Werte“, Beschriftung über werte_labels)
    if qa and abs_wide is None:
        ta = pd.read_csv(os.path.join(ROOT, "content", "daten", qa), sep=";", dtype={"jahr": str}).set_index("jahr")
        ta.index = [type(wide.index[0])(x) for x in ta.index]
        abs_wide = ta.reindex(index=wide.index, columns=codes)
    values = {"nominal": {c: col(wide, c) for c in codes}}
    if abs_wide is not None:
        values["absolut"] = {c: col(abs_wide, c) for c in codes}
    geld = spec.get("geld")
    if geld is not None and periode is None and rdim == "geo":
        hicp(codes)
        py = CFG["preisjahr"]; basis = geld.get("basisjahr")
        real = {}
        for c in codes:
            d = deflator(c); out = []
            for y, v in zip(wide.index, values["nominal"][c]):
                if v is None or y not in d or (basis and basis not in d) or (not basis and py not in d):
                    out.append(None); continue
                out.append(round(v * (d[basis] if basis else d[py]) / d[y], 6))
            real[c] = out
        values["real"] = real
    # Standardjahr fuer Balken: juengste Periode mit mindestens 80 % der Reihen
    std = None
    for i in range(len(years) - 1, -1, -1):
        n = sum(1 for c in codes if values["nominal"][c][i] is not None)
        if n >= 0.8 * len(codes): std = years[i]; break
    out = {k: v for k, v in spec.items() if k not in ("quelle",)}
    if spec.get("karte"):
        import karte
        out["geo"], out["geo_box"] = karte.pfade("DE")
    if rdim == "geo" and "auswahl" not in spec and spec.get("referenz") != "DE":
        out["standard_auswahl"] = CFG.get("standard_auswahl", [])
    out.update({
        "years": years, "periode": periode or "jahr", "standardjahr": std,
        "series": [{"code": c, "label": labels[c]} for c in codes],
        "ergaenzt": ergaenzt, "values": values, "preisjahr": CFG["preisjahr"] if "real" in values else None,
        "quelle": [({"dataset": qq["oecd"]["flow"].split(",")[1], "titel": qq.get("titel", "OECD Data Explorer"), "aktualisiert": mm["updated"], "url": qq.get("url", "https://data-explorer.oecd.org/"), "api": mm["url"], "name": "OECD"} if qq.get("oecd") else
                    {"dataset": qq["dataset"], "titel": mm["label"], "aktualisiert": mm["updated"],
                    "url": f"https://ec.europa.eu/eurostat/databrowser/view/{qq['dataset']}/default/table?lang=de",
                    "api": mm["url"], "name": "Eurostat"} if not qq.get("csv") else
                    {"dataset": qq.get("tabelle", ""), "titel": qq.get("titel", ""), "aktualisiert": qq.get("stand", ""), "url": qq.get("url", ""), "name": qq.get("name", "")})
                   for qq, mm, _ in metas] + eg_quellen,
    })
    return out

def build_sankey(spec):
    """Einnahmen -> Staat -> Ausgaben (COFOG) fuer den Gesamtstaat, in Mrd. Euro je Jahr."""
    geo = spec.get("geo", "DE")
    rev_items = ["TR", "TE", "D61REC", "D5REC", "D51A_C1REC", "D51B_C2REC", "D2REC", "D211REC", "D91REC"]
    rv, m1 = fetch("gov_10a_main", {"geo": geo, "unit": "MIO_EUR", "sector": "S13", "na_item": rev_items})
    KIND = {
        "GF01": {"GF0101": "Regierung, Parlamente, Finanz- und Steuerverwaltung", "GF0102": "Wirtschaftshilfe für das Ausland", "GF0103": "Allgemeine Dienste",
                 "GF0104": "Grundlagenforschung", "GF0105": "Angewandte Forschung", "GF0106": "Sonstige Verwaltung", "GF0108": "Transfers zwischen staatlichen Ebenen"},
        "GF02": {"GF0201": "Militärische Verteidigung", "GF0202": "Zivile Verteidigung", "GF0203": "Militärhilfe für das Ausland", "GF0204": "Forschung (Verteidigung)", "GF0205": "Sonstige Verteidigung"},
        "GF03": {"GF0301": "Polizei", "GF0302": "Feuerwehr", "GF0303": "Gerichte", "GF0304": "Justizvollzug", "GF0305": "Forschung (Sicherheit)", "GF0306": "Sonstige Sicherheit"},
        "GF04": {"GF0401": "Allgemeine Wirtschafts- und Arbeitsmarktangelegenheiten", "GF0402": "Land- und Forstwirtschaft, Fischerei", "GF0403": "Brennstoffe und Energie",
                 "GF0404": "Bergbau, Industrie, Bau", "GF0405": "Verkehr", "GF0406": "Kommunikation", "GF0407": "Andere Wirtschaftsbereiche", "GF0408": "Forschung (Wirtschaft)", "GF0409": "Sonstige Wirtschaft"},
        "GF05": {"GF0501": "Abfallwirtschaft", "GF0502": "Abwasserwirtschaft", "GF0503": "Luftreinhaltung, Lärmschutz", "GF0504": "Natur- und Landschaftsschutz", "GF0505": "Forschung (Umwelt)", "GF0506": "Sonstiger Umweltschutz"},
        "GF06": {"GF0601": "Wohnungsbau", "GF0602": "Raumordnung", "GF0603": "Wasserversorgung", "GF0604": "Straßenbeleuchtung", "GF0605": "Forschung (Wohnen)", "GF0606": "Sonstiges Wohnungswesen"},
        "GF07": {"GF0701": "Arzneimittel, medizinische Geräte", "GF0702": "Ambulante Behandlung", "GF0703": "Krankenhäuser", "GF0704": "Öffentlicher Gesundheitsdienst", "GF0705": "Forschung (Gesundheit)", "GF0706": "Sonstiges Gesundheitswesen"},
        "GF08": {"GF0801": "Sport und Erholung", "GF0802": "Kultur", "GF0803": "Rundfunk und Verlagswesen", "GF0804": "Religion und andere Gemeinschaften", "GF0805": "Forschung (Kultur)", "GF0806": "Sonstiges"},
        "GF09": {"GF0901": "Kitas und Grundschulen", "GF0902": "Weiterführende Schulen", "GF0903": "Postsekundäre Bildung", "GF0904": "Hochschulen", "GF0905": "Nicht zuordenbare Bildung",
                 "GF0906": "Hilfsdienste (u. a. Schülerbeförderung)", "GF0907": "Forschung (Bildung)", "GF0908": "Sonstiges Bildungswesen"},
        "GF10": {"GF1001": "Krankheit und Erwerbsunfähigkeit", "GF1002": "Alter (v. a. Renten, Pensionen)", "GF1003": "Hinterbliebene", "GF1004": "Familie und Kinder",
                 "GF1005": "Arbeitslosigkeit", "GF1006": "Wohnen (u. a. Wohngeld)", "GF1007": "Soziale Ausgrenzung, anderweitig nicht erfasst", "GF1008": "Forschung (Soziales)", "GF1009": "Sonstige soziale Sicherung"},
    }
    ZCODE = {"GF01": "Z_VERW", "GF02": "Z_VERT", "GF03": "Z_SICH", "GF04": "Z_WIRT", "GF05": "Z_UMW", "GF06": "Z_WOHN", "GF07": "Z_GES", "GF08": "Z_KULT", "GF09": "Z_BIL", "GF10": "Z_SOZ"}
    cof = ["GF01", "GF0107", "GF02", "GF03", "GF04", "GF05", "GF06", "GF07", "GF08", "GF09", "GF10"] + [k for d in KIND.values() for k in d]
    ex, m2 = fetch("gov_10a_exp", {"geo": geo, "unit": "MIO_EUR", "sector": "S13", "na_item": "TE", "cofog99": cof})
    gdp, m3 = fetch("nama_10_gdp", {"geo": geo, "unit": "CP_MEUR", "na_item": "B1GQ"})
    pop, m4 = fetch("demo_gind", {"geo": geo, "indic_de": "AVG"})
    R = rv.pivot_table(index="time", columns="na_item", values="value"); R.index = R.index.astype(int)
    X = ex.pivot_table(index="time", columns="cofog99", values="value"); X.index = X.index.astype(int)
    G = {int(t): v for t, v in zip(gdp.time, gdp.value)}; P = {int(t): v for t, v in zip(pop.time, pop.value)}
    main = ["GF01", "GF0107", "GF02", "GF03", "GF04", "GF05", "GF06", "GF07", "GF08", "GF09", "GF10"]
    years = sorted(y for y in set(R.dropna().index) & set(X.dropna(subset=main).index) & set(G) & set(P) if y >= spec.get("start", 1995))
    def r(y, k): return float(R.loc[y, k])
    def x(y, k): return float(X.loc[y, k])
    Q = [("Q_SOZ", "Sozialbeiträge", lambda y: r(y, "D61REC")),
         ("Q_EST", "Lohn- und Einkommensteuer", lambda y: r(y, "D51A_C1REC")),
         ("Q_MWST", "Mehrwertsteuer", lambda y: r(y, "D211REC")),
         ("Q_PROD", "Weitere Verbrauch- und Produktionssteuern (u. a. Energie-, Grundsteuer)", lambda y: r(y, "D2REC") - r(y, "D211REC")),
         ("Q_KST", "Steuern auf Unternehmensgewinne", lambda y: r(y, "D51B_C2REC")),
         ("Q_DIR", "Sonstige Steuern (u. a. Erbschaftsteuer)", lambda y: r(y, "D5REC") - r(y, "D51A_C1REC") - r(y, "D51B_C2REC") + r(y, "D91REC")),
         ("Q_SONST", "Sonstige Einnahmen (Gebühren, Verkäufe, Zinsen)", lambda y: r(y, "TR") - r(y, "D61REC") - r(y, "D5REC") - r(y, "D2REC") - r(y, "D91REC")),
         ("Q_DEF", "Neuverschuldung (Defizit)", lambda y: max(0.0, r(y, "TE") - r(y, "TR")))]
    Z = [("Z_SOZ", "Soziale Sicherung", lambda y: x(y, "GF10")),
         ("Z_GES", "Gesundheit", lambda y: x(y, "GF07")),
         ("Z_WIRT", "Wirtschaft und Verkehr", lambda y: x(y, "GF04")),
         ("Z_BIL", "Bildung", lambda y: x(y, "GF09")),
         ("Z_VERW", "Allgemeine Verwaltung", lambda y: x(y, "GF01") - x(y, "GF0107")),
         ("Z_ZINS", "Zinsen auf Staatsschulden", lambda y: x(y, "GF0107")),
         ("Z_SICH", "Öffentliche Ordnung und Sicherheit", lambda y: x(y, "GF03")),
         ("Z_VERT", "Verteidigung", lambda y: x(y, "GF02")),
         ("Z_KULT", "Freizeit, Sport, Kultur, Religion", lambda y: x(y, "GF08")),
         ("Z_UMW", "Umweltschutz", lambda y: x(y, "GF05")),
         ("Z_WOHN", "Wohnungswesen und kommunale Einrichtungen", lambda y: x(y, "GF06")),
         ("Z_UEB", "Überschuss", lambda y: max(0.0, r(y, "TR") - r(y, "TE")))]
    def ser(defs, grp):
        return [{"code": c, "label": l, "gruppe": grp, "v": [round(max(0.0, f(y)) / 1000, 3) for y in years]} for c, l, f in defs]
    nodes = ser(Q, "quelle") + ser(Z, "ziel")
    for par, kids in KIND.items():
        for k, lab in kids.items():
            if k not in X.columns: continue
            v = [round(max(0.0, float(X.loc[y, k])) / 1000, 3) if y in X.index and X.loc[y, k] == X.loc[y, k] else None for y in years]
            if all((x_ or 0) < 0.05 for x_ in v): continue
            nodes.append({"code": "K_" + k, "label": lab, "gruppe": "kind", "eltern": ZCODE[par], "v": v})
    out = {k: v for k, v in spec.items() if k != "quelle"}
    out.update({
        "years": years, "periode": "jahr", "standardjahr": years[-1],
        "series": [{"code": n["code"], "label": n["label"], "gruppe": n["gruppe"], **({"eltern": n["eltern"]} if "eltern" in n else {})} for n in nodes],
        "values": {"nominal": {n["code"]: n["v"] for n in nodes}},
        "bip": [round(G[y] / 1000, 3) for y in years], "bev": [round(P[y]) for y in years],
        "einnahmen": [round(r(y, "TR") / 1000, 3) for y in years], "ausgaben": [round(r(y, "TE") / 1000, 3) for y in years],
        "preisjahr": None,
        "quelle": [{"dataset": ds, "titel": mm["label"], "aktualisiert": mm["updated"],
                    "url": f"https://ec.europa.eu/eurostat/databrowser/view/{ds}/default/table?lang=de", "api": mm["url"], "name": "Eurostat"}
                   for ds, mm in [("gov_10a_main", m1), ("gov_10a_exp", m2), ("nama_10_gdp", m3), ("demo_gind", m4)]],
    })
    return out

def main(only=None):
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    for slug in CFG["themen"]:
        topic = yaml.safe_load(open(os.path.join(ROOT, "content", slug + ".yaml"), encoding="utf-8"))
        for spec in topic["grafiken"]:
            if only and spec["id"] not in only: continue
            try:
                d = build_sankey(spec) if spec.get("typ") == "sankey" else build_chart(spec)
                json.dump(d, open(os.path.join(ROOT, "data", spec["id"] + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
                print("OK ", spec["id"], d["years"][0], "-", d["years"][-1], len(d["series"]), "Reihen", "| Standardjahr", d["standardjahr"], flush=True)
            except Exception as e:
                print("ERR", spec["id"], repr(e)[:300], flush=True)

if __name__ == "__main__":
    main(sys.argv[1:] or None)
