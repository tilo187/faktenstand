"""Eurostat Statistics API (JSON-stat 2.0) -> tidy pandas DataFrame, with on-disk cache."""
import json, hashlib, itertools, os, time, urllib.parse
import requests, pandas as pd

BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
CACHE = os.path.join(os.path.dirname(__file__), "..", "cache")

def _url(dataset, params):
    q = []
    for k, v in params.items():
        for x in (v if isinstance(v, (list, tuple)) else [v]):
            q.append((k, x))
    q.append(("format", "JSON")); q.append(("lang", "de"))
    return BASE + dataset + "?" + urllib.parse.urlencode(q)

def fetch_raw(dataset, params, max_age_h=24):
    url = _url(dataset, params)
    os.makedirs(CACHE, exist_ok=True)
    fn = os.path.join(CACHE, dataset + "_" + hashlib.md5(url.encode()).hexdigest()[:10] + ".json")
    if os.path.exists(fn) and time.time() - os.path.getmtime(fn) < max_age_h * 3600:
        return json.load(open(fn, encoding="utf-8")), url
    for attempt in range(4):
        r = requests.get(url, timeout=120)
        if r.status_code == 200:
            d = r.json()
            if "warning" in d and d.get("value") in (None, {}):
                pass
            json.dump(d, open(fn, "w", encoding="utf-8"))
            return d, url
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Eurostat {dataset}: HTTP {r.status_code} {r.text[:300]}")

def fetch(dataset, params):
    d, url = fetch_raw(dataset, params)
    ids, size = d["id"], d["size"]
    cats = []
    for dim in ids:
        idx = d["dimension"][dim]["category"]["index"]
        order = sorted(idx, key=lambda k: idx[k]) if isinstance(idx, dict) else idx
        cats.append(order)
    vals = d.get("value", {})
    rows = []
    strides = [1] * len(size)
    for i in range(len(size) - 2, -1, -1):
        strides[i] = strides[i + 1] * size[i + 1]
    for k, v in (vals.items() if isinstance(vals, dict) else enumerate(vals)):
        if v is None: continue
        k = int(k); rec = {}
        for j, dim in enumerate(ids):
            rec[dim] = cats[j][(k // strides[j]) % size[j]]
        rec["value"] = v
        rows.append(rec)
    df = pd.DataFrame(rows)
    meta = {"label": d.get("label"), "updated": d.get("updated"), "url": url,
            "labels": {dim: d["dimension"][dim]["category"].get("label", {}) for dim in ids}}
    return df, meta
