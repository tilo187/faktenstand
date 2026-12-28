"""Lädt dist/ in ein GitHub-Repository hoch (GitHub Pages, Branch-Deployment), ohne lokales git.

Aufruf:  python veroeffentlichen.py            zeigt, welche Dateien sich ändern würden
         python veroeffentlichen.py --push     erstellt einen Commit mit allen geänderten Dateien
         python veroeffentlichen.py --quellen [--push]   sichert den Quellcode (Skripte, Steckbriefe, CSV, Daten)
                                               im Branch "quellen" desselben Repos, ohne Zugangsdaten, Cache und dist/

Einstellungen in config.yaml unter `github:` (repo "besitzer/name", branch). Token: Datei
.zugangsdaten/github-token-faktenstand.txt im Projektordner (zwei Ebenen über website/). Fine-grained
Token nur für dieses Repo, Berechtigung "Contents: Read and write". Das Token wird nie ausgegeben.
Gelöschte Dateien in dist/ bleiben im Repo, bis sie dort entfernt werden.
"""
import base64, hashlib, os, sys, datetime
import requests, yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(ROOT, "dist")
TOKEN = os.path.join(ROOT, "..", "..", ".zugangsdaten", "github-token-faktenstand.txt")
API = "https://api.github.com"

def blob_sha(b): return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()

def dateien():
    out = {}
    for d, _, fs in os.walk(DIST):
        for f in fs:
            p = os.path.join(d, f); out[os.path.relpath(p, DIST).replace(os.sep, "/")] = open(p, "rb").read()
    out.setdefault(".nojekyll", b"")
    return out

QUELL_ORDNER = ["assets", "content", "pipeline", "data"]
QUELL_DATEIEN = ["build_site.py", "update.py", "datencheck.py", "veroeffentlichen.py", "config.yaml", "README.md", "pruefbericht.md"]
def quellen():
    """Quellcode ohne Zugangsdaten, Cache, Ausgabe, Sicherungen und Update-Läufe."""
    out = {}
    for f in QUELL_DATEIEN:
        p = os.path.join(ROOT, f)
        if os.path.exists(p): out[f] = open(p, "rb").read()
    for o in QUELL_ORDNER:
        for d, dirs, fs in os.walk(os.path.join(ROOT, o)):
            dirs[:] = [x for x in dirs if not x.startswith(("_", ".")) and x != "__pycache__"]
            for f in fs:
                if f.endswith((".pyc",)) or f.startswith("."): continue
                p = os.path.join(d, f); out[os.path.relpath(p, ROOT).replace(os.sep, "/")] = open(p, "rb").read()
    for k in list(out):
        if "zugangsdaten" in k.lower() or "token" in k.lower(): del out[k]
    return out

def main(push, quell=False):
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml"), encoding="utf-8")).get("github") or {}
    repo, branch = cfg.get("repo"), cfg.get("branch", "main")
    if quell: branch = cfg.get("quellen_branch", "quellen")
    if not repo: sys.exit("config.yaml: github.repo fehlt (z. B. besitzer/faktenstand)")
    if not os.path.exists(TOKEN): sys.exit("Token-Datei fehlt: .zugangsdaten/github-token-faktenstand.txt")
    s = requests.Session(); s.headers.update({"Authorization": "Bearer " + open(TOKEN, encoding="utf-8").read().strip(),
                                              "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    def api(m, url, **kw):
        r = s.request(m, API + url, timeout=60, **kw)
        if r.status_code >= 300: sys.exit(f"GitHub {m} {url}: {r.status_code} {r.text[:200]}")
        return r.json()
    lokal = quellen() if quell else dateien()
    ref = s.get(f"{API}/repos/{repo}/git/ref/heads/{branch}", timeout=60)
    if ref.status_code == 200:
        head = ref.json()["object"]["sha"]; base_tree = api("GET", f"/repos/{repo}/git/commits/{head}")["tree"]["sha"]
        remote = {e["path"]: e["sha"] for e in api("GET", f"/repos/{repo}/git/trees/{base_tree}?recursive=1")["tree"] if e["type"] == "blob"}
    else:
        head, base_tree, remote = None, None, {}
    neu = sorted(p for p, b in lokal.items() if remote.get(p) != blob_sha(b))
    print(f"{len(neu)} von {len(lokal)} Dateien geändert" + (": " + ", ".join(neu[:30]) + (" …" if len(neu) > 30 else "") if neu else ""))
    if not push or not neu: return
    if head is None and quell:  # neuer Branch ohne Vorgänger
        baum = []
        for p in neu:
            b = api("POST", f"/repos/{repo}/git/blobs", json={"content": base64.b64encode(lokal[p]).decode(), "encoding": "base64"})
            baum.append({"path": p, "mode": "100644", "type": "blob", "sha": b["sha"]})
        tree = api("POST", f"/repos/{repo}/git/trees", json={"tree": baum})
        c = api("POST", f"/repos/{repo}/git/commits", json={"message": f"Quellen {datetime.date.today():%d.%m.%Y}", "tree": tree["sha"], "parents": []})
        api("POST", f"/repos/{repo}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": c["sha"]})
        print("Branch", branch, "angelegt, Commit", c["sha"][:7]); return
    if head is None:  # leeres Repo: erste Datei über die Contents-API, damit der Branch entsteht
        p = neu.pop(0); api("PUT", f"/repos/{repo}/contents/{p}", json={"message": "Erster Stand", "content": base64.b64encode(lokal[p]).decode(), "branch": branch})
        head = api("GET", f"/repos/{repo}/git/ref/heads/{branch}")["object"]["sha"]; base_tree = api("GET", f"/repos/{repo}/git/commits/{head}")["tree"]["sha"]
    baum = []
    for p in neu:
        b = api("POST", f"/repos/{repo}/git/blobs", json={"content": base64.b64encode(lokal[p]).decode(), "encoding": "base64"})
        baum.append({"path": p, "mode": "100644", "type": "blob", "sha": b["sha"]})
    tree = api("POST", f"/repos/{repo}/git/trees", json={"base_tree": base_tree, "tree": baum})
    msg = f"{'Quellen' if quell else 'Update'} {datetime.date.today():%d.%m.%Y}: {len(neu)} Dateien"
    c = api("POST", f"/repos/{repo}/git/commits", json={"message": msg, "tree": tree["sha"], "parents": [head]})
    api("PATCH", f"/repos/{repo}/git/refs/heads/{branch}", json={"sha": c["sha"]})
    print("Commit", c["sha"][:7], "auf", repo, branch)

if __name__ == "__main__":
    main("--push" in sys.argv, "--quellen" in sys.argv)
