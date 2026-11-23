"""Idempotent stage-B wiring (task book §8.1, §7.7): root folders, native
qBittorrent download client + remote path mapping, recycle bin / unmonitor
settings in Sonarr and Radarr, Sonarr/Radarr apps in Prowlarr, and the
qBittorrent 'prowlarr' category + Prowlarr qBittorrent download client.
Keys come from D:\\My Media\\.env. Prints only what it changed."""
import json
import os
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar

ENV = r"D:\My Media\.env"
for line in open(ENV, encoding="utf-8"):
    if "=" in line and not line.startswith("#"):
        k, v = line.strip().split("=", 1)
        os.environ.setdefault(k, v.strip('"'))

MARKER = r"Z:\LER-MEDIA\.ler-media.marker"
PROWLARR_DOWNLOAD_DIR = r"Z:\LER-MEDIA\downloads\completed\prowlarr"
PROWLARR_SAVE = "Z:/LER-MEDIA/downloads/completed/prowlarr"
QB_HOST, QB_PORT = "host.docker.internal", 8090
QB_LOCAL_URL = os.environ.get("QB_URL", "http://localhost:8090").rstrip("/")
REMOTE, LOCAL = "Z:\\LER-MEDIA\\downloads\\", "/data/downloads/"
APPS = {
    "sonarr": dict(port=8989, root="/data/media/tv", category="tv-sonarr", catfield="tvCategory",
                   media_cfg="/config/mediamanagement"),
    "radarr": dict(port=7878, root="/data/media/movies", category="radarr", catfield="movieCategory",
                   media_cfg="/config/mediamanagement"),
}


def api(app, port, path, method="GET", body=None, ver="v3"):
    req = urllib.request.Request(
        f"http://localhost:{port}/api/{ver}{path}", method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"X-Api-Key": os.environ[f"{app.upper()}_API_KEY"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def setfield(fields, name, value):
    for f in fields:
        if f["name"] == name:
            f["value"] = value


for app, c in APPS.items():
    p = c["port"]
    if not any(r["path"].rstrip("/") == c["root"] for r in api(app, p, "/rootfolder")):
        api(app, p, "/rootfolder", "POST", {"path": c["root"]})
        print(f"{app}: root folder {c['root']}")

    if not any(d["implementation"] == "QBittorrent" for d in api(app, p, "/downloadclient")):
        schema = next(s for s in api(app, p, "/downloadclient/schema") if s["implementation"] == "QBittorrent")
        setfield(schema["fields"], "host", QB_HOST)
        setfield(schema["fields"], "port", QB_PORT)
        setfield(schema["fields"], c["catfield"], c["category"])
        schema.update(name="qBittorrent (native)", enable=True, priority=1,
                      removeCompletedDownloads=False, removeFailedDownloads=False)
        api(app, p, "/downloadclient", "POST", schema)
        print(f"{app}: download client qBittorrent {QB_HOST}:{QB_PORT} category={c['category']}")

    if not any(m["remotePath"] == REMOTE for m in api(app, p, "/remotepathmapping")):
        api(app, p, "/remotepathmapping", "POST", {"host": QB_HOST, "remotePath": REMOTE, "localPath": LOCAL})
        print(f"{app}: remote path mapping {REMOTE} -> {LOCAL}")

    mm = api(app, p, c["media_cfg"])
    want = {"recycleBin": "/data/.recycle", "recycleBinCleanupDays": 0}
    want["autoUnmonitorPreviouslyDownloadedEpisodes" if app == "sonarr" else "autoUnmonitorPreviouslyDownloadedMovies"] = True
    if any(mm.get(k) != v for k, v in want.items()):
        mm.update(want)
        api(app, p, c["media_cfg"], "PUT", mm)
        print(f"{app}: media management {want}")

def qb_opener():
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    user = os.environ.get("QB_USER", "").strip()
    if user:
        data = urllib.parse.urlencode({"username": user, "password": os.environ.get("QB_PASS", "")}).encode()
        req = urllib.request.Request(
            f"{QB_LOCAL_URL}/api/v2/auth/login",
            data=data,
            method="POST",
            headers={"Referer": QB_LOCAL_URL, "Content-Type": "application/x-www-form-urlencoded"},
        )
        with opener.open(req, timeout=15) as r:
            res = r.read().decode("utf-8", "replace")
            if res != "Ok.":
                raise RuntimeError(f"qBittorrent login failed: {res}")
    return opener


def qb_call(opener, path, form=None):
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    headers = {"Content-Type": "application/x-www-form-urlencoded"} if form is not None else {}
    req = urllib.request.Request(f"{QB_LOCAL_URL}/api/v2{path}", data=data, method="POST" if form is not None else "GET", headers=headers)
    with opener.open(req, timeout=15) as r:
        raw = r.read().decode("utf-8", "replace")
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return raw


# Storage gate check before configuring download folder/client.
if not os.path.exists(MARKER):
    raise SystemExit(f"Storage gate failed: missing {MARKER}")
os.makedirs(PROWLARR_DOWNLOAD_DIR, exist_ok=True)

# qBittorrent 'prowlarr' category -> capped Z:/LER-MEDIA volume.
qb_op = qb_opener()
cats = qb_call(qb_op, "/torrents/categories") or {}
if "prowlarr" not in cats:
    qb_call(qb_op, "/torrents/createCategory", {"category": "prowlarr", "savePath": PROWLARR_SAVE})
    print(f"qb: created category prowlarr -> {PROWLARR_SAVE}")
elif (cats["prowlarr"].get("savePath") or "").replace("\\", "/").rstrip("/") != PROWLARR_SAVE:
    qb_call(qb_op, "/torrents/editCategory", {"category": "prowlarr", "savePath": PROWLARR_SAVE})
    print(f"qb: updated category prowlarr -> {PROWLARR_SAVE}")

# Global defaults: keep everything on the capped volume and let categories decide the
# path (manual mode made Arr grabs land in Z:\影视, outside the containers' view).
QB_PREFS = {"save_path": "Z:/LER-MEDIA/downloads/completed", "temp_path": "Z:/LER-MEDIA/downloads/incomplete",
            "auto_tmm_enabled": True, "torrent_changed_tmm_enabled": True,
            "save_path_changed_tmm_enabled": True, "category_changed_tmm_enabled": True}
qb_call(qb_op, "/app/setPreferences", {"json": json.dumps(QB_PREFS)})
stray = [t["hash"] for t in qb_call(qb_op, "/torrents/info")
         if t["category"] in ("tv-sonarr", "radarr", "prowlarr") and not t["auto_tmm"]
         and not t["save_path"].replace("\\", "/").upper().startswith(("Z:/LER-MEDIA", "M:/"))]
if stray:
    qb_call(qb_op, "/torrents/setAutoManagement", {"hashes": "|".join(stray), "enable": "true"})
    print(f"qb: auto management on for {len(stray)} torrent(s)")

# Prowlarr -> Sonarr/Radarr (full sync), addressed by compose service name.
existing = {a["implementation"] for a in api("prowlarr", 9696, "/applications", ver="v1")}
for app, c in APPS.items():
    impl = app.capitalize()
    if impl in existing:
        continue
    schema = next(s for s in api("prowlarr", 9696, "/applications/schema", ver="v1") if s["implementation"] == impl)
    setfield(schema["fields"], "prowlarrUrl", "http://prowlarr:9696")
    setfield(schema["fields"], "baseUrl", f"http://{app}:{c['port']}")
    setfield(schema["fields"], "apiKey", os.environ[f"{app.upper()}_API_KEY"])
    schema.update(name=impl, syncLevel="fullSync")
    api("prowlarr", 9696, "/applications", "POST", schema, ver="v1")
    print(f"prowlarr: app {impl} (fullSync)")

# Prowlarr -> qBittorrent (native) download client.
if not any(d["implementation"] == "QBittorrent" for d in api("prowlarr", 9696, "/downloadclient", ver="v1")):
    schema = next(s for s in api("prowlarr", 9696, "/downloadclient/schema", ver="v1") if s["implementation"] == "QBittorrent")
    setfield(schema["fields"], "host", QB_HOST)
    setfield(schema["fields"], "port", QB_PORT)
    setfield(schema["fields"], "useSsl", False)
    setfield(schema["fields"], "category", "prowlarr")
    if os.environ.get("QB_USER"):
        setfield(schema["fields"], "username", os.environ["QB_USER"])
        setfield(schema["fields"], "password", os.environ.get("QB_PASS", ""))
    schema.update(name="qBittorrent (native)", enable=True, priority=1)
    api("prowlarr", 9696, "/downloadclient", "POST", schema, ver="v1")
    print(f"prowlarr: download client qBittorrent {QB_HOST}:{QB_PORT} category=prowlarr")

print("done")
