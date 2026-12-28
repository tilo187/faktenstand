"""OECD Data Explorer (SDMX REST, CSV). Für den G7-Vergleich. Zwischenspeicher 24 h in cache/,
weil die OECD-Schnittstelle Abrufe je Stunde begrenzt (HTTP 403/429 bei zu vielen Anfragen)."""
import hashlib, io, os, time
import requests, pandas as pd

BASE = "https://sdmx.oecd.org/public/rest/data/"
CACHE = os.path.join(os.path.dirname(__file__), "..", "cache")
ISO = {"USA": "US", "JPN": "JP", "GBR": "UK", "CAN": "CA", "DEU": "DE", "FRA": "FR", "ITA": "IT", "G7": "G7"}

def fetch(flow, key, start, max_age_h=24):
    url = f"{BASE}{flow}/{key}?startPeriod={start}"
    os.makedirs(CACHE, exist_ok=True)
    fn = os.path.join(CACHE, "oecd_" + hashlib.md5(url.encode()).hexdigest()[:12] + ".csv")
    if not (os.path.exists(fn) and time.time() - os.path.getmtime(fn) < max_age_h * 3600):
        for attempt in range(3):
            r = requests.get(url, headers={"Accept": "application/vnd.sdmx.data+csv; charset=utf-8"}, timeout=120)
            if r.status_code == 200: open(fn, "w", encoding="utf-8").write(r.text); break
            time.sleep(10 * (attempt + 1))
        else:
            if not os.path.exists(fn): raise RuntimeError(f"OECD {flow}: HTTP {r.status_code} {r.text[:200]}")
    df = pd.read_csv(fn)
    out = pd.DataFrame({"geo": df["REF_AREA"].map(lambda c: ISO.get(c, c)), "time": df["TIME_PERIOD"].astype(str), "value": df["OBS_VALUE"]})
    return out.dropna(subset=["value"]), {"label": flow, "updated": time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(fn))), "url": url, "labels": {}}
