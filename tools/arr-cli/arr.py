"""arr-cli: Fable's command-line door into the media stack (replaces arr-mcp).

Read-only by default; writes are creating Seerr requests, pushing/grabbing
releases into Z:\\LER-MEDIA, and triggering Bazarr subtitle searches.
There are deliberately no delete/remove commands (task book §13).
Config comes from env vars, falling back to D:\\My Media\\.env. Output is JSON.
"""
import argparse
import datetime as _dt
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar

ENV_FILE = r"D:\My Media\.env"
MARKER_FILE = r"Z:\LER-MEDIA\.ler-media.marker"
LER_MEDIA_ROOT = r"Z:\LER-MEDIA"
INCOMPLETE_DIR = r"Z:\LER-MEDIA\downloads\incomplete"
ADULT_GAME_CATEGORY_RANGES = ((1000, 2000), (4000, 5000), (6000, 7000))


def load_env():
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"'))


def cfg(name, default=None):
    v = os.environ.get(name, default)
    if v is None:
        die(f"missing config {name} (env or {ENV_FILE})")
    return v


class CliError(Exception):
    pass


def die(msg):
    raise CliError(msg)


def call(base, path, key=None, method="GET", body=None, headers=None, opener=None, form=False, timeout=20, key_header="X-Api-Key"):
    # Local services bind IPv4 127.0.0.1 only; avoid Windows 2s ::1 SYN timeout on 'localhost'.
    norm_base = re.sub(r"^http://localhost(?=[:/]|$)", "http://127.0.0.1", base.rstrip("/"), flags=re.I)
    url = norm_base + path
    h = dict(headers or {})
    if key:
        h[key_header] = key
    data = None
    if body is not None:
        if form:
            data = urllib.parse.urlencode(body).encode()
            h["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with (opener or urllib.request.build_opener()).open(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        die(f"{method} {url} -> HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
    except urllib.error.URLError as e:
        die(f"{method} {url} -> {e.reason}")
    if not raw.strip():
        return {"ok": True}
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def verify_ler_media_path(path_str=None):
    """Ensure capped media volume is mounted and optional path stays inside Z:\\LER-MEDIA\\."""
    if not os.path.exists(MARKER_FILE):
        die(f"storage gate failed: missing {MARKER_FILE}")
    if not path_str:
        return None
    p = str(path_str).strip()
    if p.lower().startswith("m:\\") or p.lower().startswith("m:/"):
        p = LER_MEDIA_ROOT + "\\" + p[3:]
    elif p.lower() == "m:":
        p = LER_MEDIA_ROOT
    norm = os.path.abspath(p.replace("/", "\\"))
    root_abs = os.path.abspath(LER_MEDIA_ROOT)
    if not (norm.lower() == root_abs.lower() or norm.lower().startswith(root_abs.lower() + "\\")):
        die(f"path outside capped Z:\\LER-MEDIA volume: {path_str}")
    return norm


# --- services -------------------------------------------------------------

def seerr(path, method="GET", body=None, timeout=20):
    # Requests run as the dedicated non-admin Fable user via X-Api-User.
    hdr = {"X-Api-User": cfg("SEERR_FABLE_USER_ID")} if method != "GET" else None
    return call(cfg("SEERR_URL", "http://localhost:5055"), "/api/v1" + path,
                cfg("SEERR_API_KEY"), method, body, hdr, timeout=timeout)


def arr(app, path, method="GET", body=None, timeout=30):
    port = {"sonarr": 8989, "radarr": 7878, "prowlarr": 9696}[app]
    ver = "v1" if app == "prowlarr" else "v3"
    up = app.upper()
    return call(cfg(f"{up}_URL", f"http://localhost:{port}"), f"/api/{ver}{path}",
                cfg(f"{up}_API_KEY"), method, body, timeout=timeout)


def bazarr(path, method="GET", params=None, timeout=25):
    qs = ("?" + urllib.parse.urlencode(params, doseq=True)) if params else ""
    return call(cfg("BAZARR_URL", "http://localhost:6767"), "/api" + path + qs,
                cfg("BAZARR_API_KEY"), method=method, timeout=timeout, key_header="X-API-KEY")


def jellyfin(path, timeout=15):
    token = cfg("JELLYFIN_API_KEY")
    # Jellyfin 12.4 requires Authorization: MediaBrowser Token="..." (X-Emby-Token returns 401).
    hdr = {"Authorization": f'MediaBrowser Token="{token}"'}
    return call(cfg("JELLYFIN_URL", "http://localhost:8096"), path, headers=hdr, timeout=timeout)


def qb_opener():
    base = cfg("QB_URL", "http://localhost:8090")
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    user = os.environ.get("QB_USER", "").strip()
    if user:
        res = call(base, "/api/v2/auth/login", method="POST", form=True, opener=opener,
                   body={"username": user, "password": cfg("QB_PASS")},
                   headers={"Referer": base})
        if res != "Ok.":
            die(f"qBittorrent login failed: {res}")
    return opener


def qb_call(path, method="GET", form_body=None, opener=None):
    base = cfg("QB_URL", "http://localhost:8090")
    op = opener or qb_opener()
    return call(base, "/api/v2" + path, method=method, body=form_body, opener=op, form=(form_body is not None))


def qb(path):
    return qb_call(path)


# --- commands ------------------------------------------------------------

def cmd_status(a):
    out = {}
    for name, fn in [("seerr", lambda: seerr("/status")),
                     ("sonarr", lambda: arr("sonarr", "/system/status")),
                     ("radarr", lambda: arr("radarr", "/system/status")),
                     ("prowlarr", lambda: arr("prowlarr", "/system/status")),
                     ("qbittorrent", lambda: qb("/app/version"))]:
        try:
            r = fn()
            out[name] = {"ok": True, "version": r.get("version") if isinstance(r, dict) else r}
        except CliError as e:
            out[name] = {"ok": False, "error": str(e)}
    return out


def cmd_search(a):
    q = urllib.parse.quote(a.query, safe="")
    res = seerr(f"/search?query={q}&page=1&language=zh")
    return [{"mediaType": r.get("mediaType"), "tmdbId": r.get("id"),
             "title": r.get("title") or r.get("name"),
             "original": r.get("originalTitle") or r.get("originalName"),
             "year": (r.get("releaseDate") or r.get("firstAirDate") or "")[:4],
             "inLibrary": (r.get("mediaInfo") or {}).get("status")}
            for r in res.get("results", []) if r.get("mediaType") in ("movie", "tv")]


def cmd_request(a):
    body = {"mediaType": a.type, "mediaId": a.tmdb_id}
    if a.type == "tv":
        body["seasons"] = "all" if a.seasons == "all" else [int(s) for s in a.seasons.split(",")]
    if a.dry_run:
        return {"dryRun": True, "wouldPost": body}
    r = seerr("/request", "POST", body)
    return {"requestId": r.get("id"), "status": r.get("status"), "media": r.get("media", {}).get("tmdbId")}


def cmd_requests(a):
    r = seerr(f"/request?take={a.take}&sort=added")
    return [{"id": x.get("id"), "type": x.get("type"), "status": x.get("status"),
             "tmdbId": (x.get("media") or {}).get("tmdbId"),
             "mediaStatus": (x.get("media") or {}).get("status")} for x in r.get("results", [])]


def cmd_queue(a):
    out = []
    for app in ("sonarr", "radarr"):
        for x in arr(app, "/queue?pageSize=50").get("records", []):
            out.append({"app": app, "title": x.get("title"), "status": x.get("status"),
                        "trackedState": x.get("trackedDownloadState"),
                        "left": x.get("sizeleft"), "size": x.get("size"),
                        "messages": [m.get("title") for m in x.get("statusMessages", [])]})
    return out


def cmd_torrents(a):
    return [{"name": t["name"], "state": t["state"], "progress": round(t["progress"], 4),
             "size": t["size"], "completed": t.get("completed", 0),
             "dlspeed": t.get("dlspeed", 0), "eta": t.get("eta", 8640000),
             "numSeeds": t.get("num_seeds", 0), "numLeechs": t.get("num_leechs", 0),
             "addedOn": t.get("added_on", 0), "hash": t.get("hash", ""),
             "savePath": t["save_path"]} for t in qb("/torrents/info")]


def cmd_space(a):
    root = cfg("MEDIA_ROOT", "M:\\")
    u = shutil.disk_usage(root)
    return {"root": root, "total": u.total, "used": u.used, "free": u.free}


def _collect_cat_ids(cats):
    out = set()
    for c in cats or []:
        if not isinstance(c, dict):
            continue
        cid = c.get("id")
        if isinstance(cid, int):
            out.add(cid)
        out |= _collect_cat_ids(c.get("subCategories"))
    return out


def _backed_off_indexer_ids():
    now = _dt.datetime.now(_dt.timezone.utc)
    ids = []
    for row in arr("prowlarr", "/indexerstatus") or []:
        till = row.get("disabledTill")
        iid = row.get("indexerId")
        if not iid or not till:
            continue
        try:
            dt = _dt.datetime.fromisoformat(str(till).replace("Z", "+00:00"))
            if dt > now:
                ids.append(iid)
        except ValueError:
            ids.append(iid)
    return sorted(set(ids))


def cmd_prowlarr_search(a):
    backed_off = _backed_off_indexer_ids()
    params = [("query", a.query), ("type", "search"), ("limit", str(a.limit))]
    if a.indexer_ids:
        req_ids = [int(x.strip()) for x in a.indexer_ids.split(",") if x.strip()]
        active_ids = [i for i in req_ids if i not in backed_off] or req_ids
        for iid in active_ids:
            params.append(("indexerIds", str(iid)))
    qs = urllib.parse.urlencode(params)
    raw = arr("prowlarr", f"/search?{qs}", timeout=45) or []
    clean = []
    for it in raw:
        cat_ids = _collect_cat_ids(it.get("categories"))
        if any(lo <= cid < hi for cid in cat_ids for lo, hi in ADULT_GAME_CATEGORY_RANGES):
            continue
        guid_l = (it.get("guid") or "").lower()
        info_l = (it.get("infoUrl") or "").lower()
        if "sukebei" in guid_l or "sukebei" in info_l:
            continue
        if cat_ids and not any((2000 <= cid < 3000) or (5000 <= cid < 6000) or (cid >= 100000) for cid in cat_ids):
            continue
        clean.append({
            "guid": it.get("guid"),
            "indexerId": it.get("indexerId"),
            "indexer": it.get("indexer"),
            "title": it.get("title"),
            "size": it.get("size") or 0,
            "seeders": it.get("seeders") or 0,
            "leechers": it.get("leechers") or 0,
            "protocol": it.get("protocol"),
            "publishDate": it.get("publishDate"),
            "downloadUrl": it.get("downloadUrl"),
            "magnetUrl": it.get("magnetUrl"),
            "infoHash": it.get("infoHash"),
            "infoUrl": it.get("infoUrl"),
            "categories": sorted(cat_ids),
        })
    return {"backedOffIndexerIds": backed_off, "count": len(clean), "results": clean}


def cmd_prowlarr_grab(a):
    norm_save_path = verify_ler_media_path(a.save_path)
    if a.dry_run:
        return {
            "dryRun": True,
            "guid": a.guid,
            "indexerId": a.indexer_id,
            "app": a.app,
            "title": a.title,
            "category": a.category,
            "savePath": norm_save_path or "Z:/LER-MEDIA/downloads/completed/prowlarr",
        }

    rejections = []
    # Attempt 1: push directly to Sonarr/Radarr when metadata is provided so Arr tracks & imports it.
    if a.app in ("sonarr", "radarr") and a.title and (a.download_url or a.magnet_url):
        payload = {
            "title": a.title,
            "protocol": "torrent",
            "publishDate": a.publish_date or "2026-01-01T00:00:00Z",
            "downloadUrl": a.download_url or a.magnet_url,
        }
        if a.guid:
            payload["guid"] = a.guid
        if a.magnet_url:
            payload["magnetUrl"] = a.magnet_url
        try:
            res = arr(a.app, "/release/push", method="POST", body=payload, timeout=30)
            if isinstance(res, list) and res and not res[0].get("rejected", False):
                return {"method": f"{a.app}-release-push", "accepted": True, "release": res[0].get("title")}
            if isinstance(res, list) and res:
                rejections = res[0].get("rejections") or ["rejected by " + a.app]
            else:
                rejections = [f"unexpected response from {a.app}: {res}"]
        except CliError as e:
            rejections = [str(e)]

    # Attempt 2: fallback via Prowlarr downloadclient -> qBittorrent (category=prowlarr).
    op = qb_opener()
    cur0 = qb_call("/torrents/info", opener=op) or []
    before = {t.get("hash", "").lower() for t in cur0}
    target_ih = (a.info_hash or "").strip().lower()
    # 1203：第一段推 Sonarr/Radarr 常是「其实已入队、回话超时被当失败」，再经 Prowlarr 推 qB 会 409 重复。
    # 推之前先看 qB 里是不是已经有这个种子（按 infohash 或同名），有就当成功。
    tl0 = (a.title or "").strip().lower()
    dup = next((t for t in cur0 if (target_ih and t.get("hash", "").lower() == target_ih)
                or (not target_ih and tl0 and t.get("name", "").strip().lower() == tl0)), None)
    if dup:
        return {"method": "already-in-qb", "accepted": True, "torrentHash": dup.get("hash", "").lower(),
                "release": dup.get("name"), "savePath": dup.get("save_path"), "pushRejections": rejections}
    arr("prowlarr", "/search", method="POST", body={"guid": a.guid, "indexerId": a.indexer_id}, timeout=30)

    matched_hash = None
    for _ in range(6):
        time.sleep(1)
        cur = qb_call("/torrents/info", opener=op) or []
        new_items = [t for t in cur if t.get("hash", "").lower() not in before]
        if target_ih:
            exact = [t for t in cur if t.get("hash", "").lower() == target_ih]
            if exact:
                matched_hash = exact[0]["hash"].lower()
                break
        exact_title = [t for t in new_items if not target_ih and tl0 and t.get("name", "").strip().lower() == tl0]
        if len(exact_title) == 1:
            matched_hash = exact_title[0]["hash"].lower()
            break

    if matched_hash:
        if norm_save_path:
            os.makedirs(norm_save_path, exist_ok=True)
            qb_call("/torrents/setAutoManagement", method="POST", form_body={"hashes": matched_hash, "enable": "false"}, opener=op)
            if a.category:
                qb_call("/torrents/setCategory", method="POST", form_body={"hashes": matched_hash, "category": a.category}, opener=op)
            # Keep partial data outside the library: Jellyfin probing a half-written file stores
            # broken media info ("EBML header parsing failed"). qB moves it to save_path on completion.
            os.makedirs(INCOMPLETE_DIR, exist_ok=True)
            qb_call("/torrents/setDownloadPath", method="POST", form_body={"id": matched_hash, "path": INCOMPLETE_DIR}, opener=op)
            qb_call("/torrents/setLocation", method="POST", form_body={"hashes": matched_hash, "location": norm_save_path}, opener=op)
        elif a.category:
            qb_call("/torrents/setCategory", method="POST", form_body={"hashes": matched_hash, "category": a.category}, opener=op)
        _prioritize_qb_torrent(matched_hash, op)

    return {
        "method": "prowlarr-grab" if matched_hash else "pending-confirmation",
        "accepted": bool(matched_hash),
        "torrentHash": matched_hash,
        "savePath": norm_save_path or "Z:/LER-MEDIA/downloads/completed/prowlarr",
        "pushRejections": rejections,
    }


# 1203 她定：电影/电视剧不要特典。电影包/剧集包里的花絮、无字 OP/ED、PV、菜单、Booklet/扫图、音轨 CD 一律不下（priority 0）；
# 字幕和字体包保留（.ass 渲染要字体）。动漫剧集不受影响。永远不会把全部视频都关掉。
SKIP_EXTRA_RE = re.compile(
    r"(?i)(?:(?:^|[\W_])(nc ?op\d*|nc ?ed\d*|nc\.ver|pv\d*|cm\d*|menu\d*|preview|trailers?|tokuten(?:_?\d+)?|samples?|bonus|extras?|"
    r"featurettes?|behind[ ._-]the[ ._-]scenes|deleted[ ._-]scenes|making[ ._-]of|booklet|scans?|cds?\d*|discs?\d*)(?=[\W_]|$)"
    r"|特典|映像特典|菜单|预告|花絮)"
)
SKIP_EXTRA_VIDEO_EXTS = (".mkv", ".mp4", ".avi", ".ts", ".m2ts", ".mov", ".wmv", ".rmvb")
SKIP_EXTRA_PACK_EXTS = (".rar", ".zip", ".7z", ".flac", ".mka", ".ape", ".wav", ".jpg", ".png", ".webp", ".pdf")


def wants_no_extras(save_path="", category=""):
    sp = str(save_path or "").replace("/", "\\").lower()
    cat = str(category or "").lower()
    return "\\media\\movies\\" in sp or "\\media\\tv\\" in sp or cat in ("radarr", "tv-sonarr")


def skip_extras_files(torrent_hash, files=None, opener=None):
    """把特典类文件设为不下载；返回被关掉的文件名列表。"""
    op = opener or qb_opener()
    files = files if files is not None else (qb_call(f"/torrents/files?hash={torrent_hash}", opener=op) or [])
    vids, extra_ids, names = [], [], []
    for idx, f in enumerate(files):
        fn = f.get("name") or ""
        ext = os.path.splitext(fn)[1].lower()
        if "font" in fn.lower() or ext in (".ass", ".ssa", ".srt", ".vtt", ".sup"):
            continue
        is_extra = bool(SKIP_EXTRA_RE.search("/" + fn.replace("\\", "/")))
        if ext in SKIP_EXTRA_VIDEO_EXTS:
            vids.append(is_extra)
        elif not (ext in SKIP_EXTRA_PACK_EXTS and is_extra):
            continue
        if is_extra and int(f.get("priority", 1)) != 0:
            extra_ids.append(str(f.get("index", idx)))
            names.append(fn)
    if not extra_ids or (vids and all(vids)):
        return []
    qb_call("/torrents/filePrio", method="POST", form_body={"hash": torrent_hash, "id": "|".join(extra_ids), "priority": "0"}, opener=op)
    return names


def _prioritize_qb_torrent(torrent_hash: str, opener=None):
    """Enable sequential + first/last piece priority, and prioritize early episodes & subtitles over extras."""
    op = opener or qb_opener()
    try:
        rows = qb_call(f"/torrents/info?hashes={torrent_hash}", opener=op) or []
        if rows:
            info = rows[0]
            if not info.get("seq_dl"):
                qb_call("/torrents/toggleSequentialDownload", method="POST", form_body={"hashes": torrent_hash}, opener=op)
            if not info.get("f_l_piece_prio"):
                qb_call("/torrents/toggleFirstLastPiecePrio", method="POST", form_body={"hashes": torrent_hash}, opener=op)
        files = []
        for _ in range(4):
            files = qb_call(f"/torrents/files?hash={torrent_hash}", opener=op) or []
            if files:
                break
            time.sleep(1)
        if not files:
            return
        if rows and wants_no_extras(rows[0].get("save_path"), rows[0].get("category")):
            skip_extras_files(torrent_hash, files, op)
        sub_ids, top_vid_ids = [], []
        extra_re = re.compile(r"(?i)(?:\b|_|\[)(nc ?op\d*|nc ?ed\d*|nc\.ver|pv\d*|cm\d*|menu\d*|preview|trailer|tokuten|sample|特典|映像特典|菜单|预告)(?:\b|_|\])")
        vids = []
        for idx, f in enumerate(files):
            fid = f.get("index", idx)
            fn = f.get("name") or ""
            ext = os.path.splitext(fn)[1].lower()
            if ext in (".ass", ".ssa", ".srt", ".vtt", ".sup"):
                sub_ids.append(str(fid))
            elif ext in (".mkv", ".mp4", ".avi", ".ts", ".m2ts") and not extra_re.search(fn):
                vids.append((fid, fn, int(f.get("size") or 0)))
        if sub_ids:
            qb_call("/torrents/filePrio", method="POST", form_body={"hash": torrent_hash, "id": "|".join(sub_ids), "priority": "7"}, opener=op)
        if len(vids) >= 2:
            # Multi-episode pack: prioritize the first 2 episodes at 7 and episodes 3-5 at 6 so ep 1 finishes first.
            vids.sort(key=lambda x: x[1].lower())
            top_vid_ids = [str(x[0]) for x in vids[:2]]
            mid_vid_ids = [str(x[0]) for x in vids[2:5]]
            if top_vid_ids:
                qb_call("/torrents/filePrio", method="POST", form_body={"hash": torrent_hash, "id": "|".join(top_vid_ids), "priority": "7"}, opener=op)
            if mid_vid_ids:
                qb_call("/torrents/filePrio", method="POST", form_body={"hash": torrent_hash, "id": "|".join(mid_vid_ids), "priority": "6"}, opener=op)
        elif len(vids) == 1 and len(files) > 2:
            # Movie pack with bonus videos (e.g. Tokuten): prioritize the main feature film first.
            qb_call("/torrents/filePrio", method="POST", form_body={"hash": torrent_hash, "id": str(vids[0][0]), "priority": "7"}, opener=op)
    except Exception:
        pass


def _match_query(item, q_low):
    if not q_low:
        return True
    fields = [item.get("title") or "", item.get("path") or ""]
    for alt in item.get("alternativeTitles") or []:
        if isinstance(alt, str):
            fields.append(alt)
        elif isinstance(alt, dict) and alt.get("title"):
            fields.append(alt["title"])
    return any(q_low in f.lower() for f in fields if f)


def _bazarr_trigger(endpoint, id_param, item_id):
    try:
        bazarr(endpoint, method="PATCH", params={id_param: item_id, "action": "scan-disk"})
        bazarr(endpoint, method="PATCH", params={id_param: item_id, "action": "search-missing"})
        return "triggered"
    except CliError as e:
        if "HTTP 500" in str(e):
            return "pending_disk_files"
        return f"error: {e}"


def cmd_subs(a):
    q_low = (a.query or "").strip().lower()
    out = []
    if a.radarr_id is None:
        s_rows = (bazarr("/series") or {}).get("data", [])
        for row in s_rows:
            sid = row.get("sonarrSeriesId")
            if a.series_id is not None and sid != a.series_id:
                continue
            if a.series_id is None and not _match_query(row, q_low):
                continue
            files = row.get("episodeFileCount") or 0
            trig = "not_requested"
            if a.search:
                trig = _bazarr_trigger("/series", "seriesid", sid) if files > 0 else "pending_disk_files"
            out.append({
                "type": "series",
                "id": sid,
                "title": row.get("title"),
                "profileId": row.get("profileId"),
                "filesOnDisk": files,
                "missingSubtitles": row.get("episodeMissingCount"),
                "searchTriggered": trig,
            })
    if a.series_id is None:
        m_rows = (bazarr("/movies") or {}).get("data", [])
        for row in m_rows:
            rid = row.get("radarrId")
            if a.radarr_id is not None and rid != a.radarr_id:
                continue
            if a.radarr_id is None and not _match_query(row, q_low):
                continue
            has_file = bool(row.get("path"))
            trig = "not_requested"
            if a.search:
                trig = _bazarr_trigger("/movies", "radarrid", rid) if has_file else "pending_disk_files"
            out.append({
                "type": "movie",
                "id": rid,
                "title": row.get("title"),
                "profileId": row.get("profileId"),
                "filesOnDisk": 1 if has_file else 0,
                "missingSubtitles": len(row.get("missing_subtitles") or []),
                "searchTriggered": trig,
            })
    return out


def _dir_size(path_str):
    if os.path.isfile(path_str):
        try:
            return os.path.getsize(path_str)
        except OSError:
            return 0
    total = 0
    for root, _, files in os.walk(path_str):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total


def cmd_space_candidates(a):
    verify_ler_media_path()
    sp = cmd_space(a)
    jf_map = {}
    try:
        users = jellyfin("/Users") or []
        if users:
            uid = users[0]["Id"]
            res = jellyfin(f"/Users/{uid}/Items?Recursive=true&IncludeItemTypes=Movie,Series&Fields=Path") or {}
            for it in res.get("Items", []):
                p = (it.get("Path") or "").strip().lower()
                if p:
                    ud = it.get("UserData") or {}
                    jf_map[p] = {
                        "jfName": it.get("Name"),
                        "played": bool(ud.get("Played")),
                        "unplayedCount": ud.get("UnplayedItemCount"),
                    }
    except CliError:
        pass

    candidates = []
    media_root = os.path.join(LER_MEDIA_ROOT, "media")
    for kind in ("movies", "tv", "anime", "comics"):
        kdir = os.path.join(media_root, kind)
        if not os.path.isdir(kdir):
            continue
        try:
            entries = list(os.scandir(kdir))
        except OSError:
            continue
        for ent in entries:
            sz = _dir_size(ent.path)
            if sz <= 0:
                continue
            ep_l = ent.path.lower()
            jf = jf_map.get(ep_l)
            if jf is None:
                for k, v in jf_map.items():
                    if k.startswith(ep_l + "\\") or ep_l.startswith(k + "\\"):
                        jf = v
                        break
            candidates.append({
                "kind": kind,
                "name": ent.name,
                "path": ent.path,
                "sizeBytes": sz,
                "sizeGB": round(sz / (1024 ** 3), 2),
                "played": jf["played"] if jf else None,
                "unplayedCount": jf["unplayedCount"] if jf else None,
            })

    candidates.sort(key=lambda x: (1 if x["played"] is True else 0, x["sizeBytes"]), reverse=True)
    return {
        "space": sp,
        "thresholdsGB": {"warn": 380, "strongWarn": 425, "cap": 450},
        "candidates": candidates[:a.limit],
    }


def main():
    # PowerShell 5.1 / cmd default to the ANSI code page; force UTF-8 so
    # Chinese titles never raise UnicodeEncodeError and JSON stays valid.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    load_env()
    p = argparse.ArgumentParser(prog="arr", description="Fable media-stack CLI (no delete commands)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="health/version of every service")
    s = sub.add_parser("search", help="search movies/TV via Seerr")
    s.add_argument("query")
    r = sub.add_parser("request", help="request a movie/TV show via Seerr as the Fable user")
    r.add_argument("type", choices=["movie", "tv"])
    r.add_argument("tmdb_id", type=int)
    r.add_argument("--seasons", default="all", help="'all' or e.g. 1,2 (tv only)")
    r.add_argument("--dry-run", action="store_true", help="show what would be posted")
    q = sub.add_parser("requests", help="recent Seerr requests")
    q.add_argument("--take", type=int, default=20)
    sub.add_parser("queue", help="Sonarr/Radarr download queue")
    sub.add_parser("torrents", help="qBittorrent torrents (read-only)")
    sub.add_parser("space", help="media volume capacity")

    ps = sub.add_parser("prowlarr-search", help="search Prowlarr directly (filters adult/game noise)")
    ps.add_argument("query")
    ps.add_argument("--limit", type=int, default=60)
    ps.add_argument("--indexer-ids", help="comma-separated Prowlarr indexer IDs")

    pg = sub.add_parser("prowlarr-grab", help="push release to Arr or grab via Prowlarr -> qBittorrent")
    pg.add_argument("--guid", required=True)
    pg.add_argument("--indexer-id", type=int, required=True)
    pg.add_argument("--app", choices=["sonarr", "radarr"])
    pg.add_argument("--title")
    pg.add_argument("--download-url")
    pg.add_argument("--magnet-url")
    pg.add_argument("--publish-date")
    pg.add_argument("--info-hash")
    pg.add_argument("--category", choices=["prowlarr", "tv-sonarr", "radarr"])
    pg.add_argument("--save-path")
    pg.add_argument("--dry-run", action="store_true")

    sb = sub.add_parser("subs", help="check or trigger Bazarr subtitles")
    sb.add_argument("--query", default="")
    sb.add_argument("--series-id", type=int)
    sb.add_argument("--radarr-id", type=int)
    sb.add_argument("--search", action="store_true")

    sc = sub.add_parser("space-candidates", help="read-only list of large/watched media items for user confirmation")
    sc.add_argument("--limit", type=int, default=8)

    a = p.parse_args()
    try:
        result = globals()["cmd_" + a.cmd.replace("-", "_")](a)
    except CliError as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        sys.exit(2)
    print(json.dumps({"ok": True, "data": result}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
