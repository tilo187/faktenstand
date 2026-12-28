"""Kreisumrisse (NUTS 3) von GISCO/Eurostat für Kartenansichten. Zwischenspeicher in cache/ (30 Tage).
Projektion: einfache Rechteckprojektion mit cos(51°) für Deutschland, Koordinaten in einem Feld 1000 breit."""
import json, math, os, time, requests

CACHE = os.path.join(os.path.dirname(__file__), "..", "cache")
URL = "https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_{res}_{jahr}_4326_LEVL_3.geojson"

def lade(res="20M", jahr=2024):
    os.makedirs(CACHE, exist_ok=True)
    fn = os.path.join(CACHE, f"gisco_nuts3_{res}_{jahr}.geojson")
    if not (os.path.exists(fn) and time.time() - os.path.getmtime(fn) < 30 * 86400):
        r = requests.get(URL.format(res=res, jahr=jahr), timeout=120); r.raise_for_status(); open(fn, "wb").write(r.content)
    return json.load(open(fn, encoding="utf-8"))

def kreise(land="DE", res="20M"):
    """{NUTS-ID: Name} der NUTS-3-Regionen eines Landes."""
    g = lade(res)
    return {f["properties"]["NUTS_ID"]: f["properties"].get("NAME_LATN") or f["properties"].get("NUTS_NAME") for f in g["features"] if f["properties"]["CNTR_CODE"] == land}

def pfade(land="DE", res="20M", breite=1000):
    g = lade(res)
    feats = [f for f in g["features"] if f["properties"]["CNTR_CODE"] == land]
    k = math.cos(math.radians(51))
    def ringe(geom):
        if geom["type"] == "Polygon": return geom["coordinates"]
        return [r for poly in geom["coordinates"] for r in poly]
    pts = [p for f in feats for r in ringe(f["geometry"]) for p in r]
    x0 = min(p[0] for p in pts) * k; x1 = max(p[0] for p in pts) * k; y0 = min(p[1] for p in pts); y1 = max(p[1] for p in pts)
    s = breite / (x1 - x0); hoehe = round((y1 - y0) * s)
    out = {}
    for f in feats:
        teile = []
        for r in ringe(f["geometry"]):
            xy = [(round((p[0] * k - x0) * s, 1), round((y1 - p[1]) * s, 1)) for p in r]
            teile.append("M" + "L".join(f"{x:g},{y:g}" for x, y in xy) + "Z")
        out[f["properties"]["NUTS_ID"]] = "".join(teile)
    return out, [breite, hoehe]

if __name__ == "__main__":
    p, box = pfade(); print(len(p), "Regionen", box, "Zeichen:", sum(len(v) for v in p.values()))
