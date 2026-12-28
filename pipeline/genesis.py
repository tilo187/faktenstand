"""GENESIS-Online (Destatis) Abruf per REST-API 2020. Token aus .zugangsdaten/genesis-token.txt (Projektordner, nicht im Repo).
Aufruf: python pipeline/genesis.py <Tabellencode> [startjahr]  -> druckt Spalten und Kopf der Tabelle
Als Modul: tabelle("12621-0001") liefert ein pandas-DataFrame (ffcsv, flaches Format)."""
import io, os, sys, zipfile, hashlib, time, requests, pandas as pd
ROOT = os.path.join(os.path.dirname(__file__), "..")
TOKEN_FILE = os.path.join(ROOT, "..", "..", ".zugangsdaten", "genesis-token.txt")
BASE = "https://genesis.destatis.de/genesisWS/rest/2020/"
BASE_REGIO = "https://www.regionalstatistik.de/genesisws/rest/2020/"   # Regionaldatenbank Deutschland, Gastzugang (GAST), keine Registrierung
CACHE = os.path.join(ROOT, "cache")
REGIO_FILE = os.path.join(ROOT, "..", "..", ".zugangsdaten", "regionalstatistik.txt")   # Zeile 1 Kennung, Zeile 2 Passwort
def _regio():
    z = open(REGIO_FILE, encoding="utf-8").read().splitlines()
    return z[0].strip(), z[1].strip()
def _token():
    return open(TOKEN_FILE, encoding="utf-8").read().strip()
def tabelle(code, maxalter_h=24, regio=False, **params):
    """Tabelle als DataFrame. Zwischenspeicher 24 h in cache/. Weitere Parameter z. B. startyear, endyear, regionalvariable."""
    p = {"name": code, "area": "all", "format": "ffcsv", "language": "de", **params}
    key = hashlib.md5(repr(sorted(p.items())).encode()).hexdigest()[:10]
    cf = os.path.join(CACHE, f"{'regio' if regio else 'genesis'}_{code}_{key}.csv")
    if os.path.exists(cf) and time.time() - os.path.getmtime(cf) < maxalter_h * 3600:
        return pd.read_csv(cf, sep=";", dtype=str)
    r = requests.post((BASE_REGIO if regio else BASE) + "data/tablefile", headers={**({"username": _regio()[0], "password": _regio()[1]} if regio else {"username": _token()}), "User-Agent": "Mozilla/5.0 (Faktenstand-Pipeline)"}, data=p, timeout=180)
    r.raise_for_status()
    if r.content[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(r.content)); raw = z.read(z.namelist()[0])
    else:
        raw = r.content
    txt = raw.decode("utf-8-sig", errors="replace")
    if "Fehler" in txt[:300] and ";" not in txt[:300]:
        raise RuntimeError(txt[:300])
    os.makedirs(CACHE, exist_ok=True)
    open(cf, "w", encoding="utf-8").write(txt)
    return pd.read_csv(io.StringIO(txt), sep=";", dtype=str)
if __name__ == "__main__":
    regio = "--regio" in sys.argv; a = [x for x in sys.argv[1:] if x != "--regio"]
    kw = {"startyear": a[1]} if len(a) > 1 else {}
    df = tabelle(a[0], regio=regio, **kw)
    print(df.shape); print(list(df.columns)); print(df.head(12).to_string()); print(df.tail(6).to_string())
