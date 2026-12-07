"""Give Jellyfin clean episode names without touching the original files.

Problem: packs named like "[Group][Title][07][1080P][HEVC-10bit]" or "第3季第7集.mp4"
are not parsed by Jellyfin, so many files collapse into one episode slot
(e.g. "10" taken from "10bit") and playback picks a random/extra/partial file.

Fix, per season folder:
  * hardlink each real episode to "<Series> - SxxEyy.<ext>" in the season folder
    (same volume, no extra space, seeding keeps working, originals untouched);
  * hardlink its external subtitles with a Jellyfin language tag;
  * hide the badly named originals from Jellyfin with `.ignore`
    (empty .ignore in a pack sub-folder = ignore that folder;
     escaped file names appended to the season folder's .ignore otherwise).

Undo: delete the "<Series> - SxxEyy.*" links and the .ignore files this script wrote
(each one starts with "# fix-episode-names").

Usage:
  python fix-episode-names.py "Z:\\LER-MEDIA\\media\\anime\\The Apothecary Diaries"   # dry run
  python fix-episode-names.py --all --apply                                          # tv + anime
"""
import argparse, os, re, statistics, sys
from pathlib import Path

ROOTS = [Path(r"Z:\LER-MEDIA\media\anime"), Path(r"Z:\LER-MEDIA\media\tv")]
VIDEO = {".mkv", ".mp4", ".avi", ".m2ts", ".ts", ".mov", ".wmv", ".rmvb"}
SUBS = {".ass", ".ssa", ".srt", ".sup", ".vtt"}
TAG = "# fix-episode-names"

SEASON_DIR = re.compile(r"^(?:season\s*|s)(\d{1,2})$", re.I)
GOOD = re.compile(r"(?i)(?:^|[^a-z0-9])s(\d{1,2})e(\d{1,3})(?!\d)")
EXTRA = re.compile(r"(?i)(?:\b|_|\[)(nc ?op\d*|nc ?ed\d*|nc\.ver|pv\d*|cm\d*|menu\d*|preview|trailer|tokuten|sample|"
                   r"特典|映像特典|菜单|预告|op\d*|ed\d*)(?:\b|_|\])")
EXTRA_DIR = re.compile(r"(?i)^(nc ?op.*|nc ?ed.*|pv|cm|menu|extras?|specials?|bonus|特典.*|sps?|scans?|cds?|fonts?)$")
NOT_EP = re.compile(r"(?i)^(\d{3,4}p|\d{1,2}bit|x26[45]|h26[45]|v\d|\d{4})$")


def parse_episode(stem: str):
    """Return (season or None, episode) from a file stem, or None."""
    m = GOOD.search(stem)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"第\s*(\d{1,2})\s*季\s*第\s*(\d{1,3})\s*[集话話]", stem)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"第\s*(\d{1,3})\s*[集话話]", stem)
    if m:
        return None, int(m.group(1))
    m = re.search(r"(?i)(?:^|[^a-z0-9])(\d{1,2})e(\d{1,3})(?!\d)", stem)  # "02E01.Chi_Eng"
    if m:
        return int(m.group(1)), int(m.group(2))
    for tok in re.findall(r"\[([^\]]+)\]", stem):  # "[Group][Title][07][1080P]"
        t = re.sub(r"(?i)v\d$", "", tok.strip())
        if re.fullmatch(r"\d{1,3}", t) and not NOT_EP.match(tok.strip()):
            return None, int(t)
    m = re.search(r"\s-\s(\d{1,3})(?:v\d)?(?:\s|\[|\(|$)", stem)  # "[Group] Title - 07 [1080p]"
    if m:
        return None, int(m.group(1))
    m = re.fullmatch(r"(?:e|ep)?(\d{1,3})", stem.strip(), re.I)  # "01.mkv"
    if m:
        return None, int(m.group(1))
    return None


def sub_lang(name: str) -> str:
    n = name.lower()
    if re.search(r"(中英|简英|繁英|双语|雙語|chs[&_.\-]*eng|eng[&_.\-]*chs|cht[&_.\-]*eng)", n):
        return "中英双语.chi"
    if re.search(r"(sc|chs|gb|简|zh-?hans|zh-?cn)", n):
        return "简体.chi"
    if re.search(r"(tc|cht|big5|繁|zh-?hant|zh-?tw)", n):
        return "繁體.chi"
    if re.search(r"(chi|zho|zh|中)", n):
        return "chi"
    if re.search(r"(eng|\ben\b)", n):
        return "eng"
    return ""


def gi_escape(name: str) -> str:
    return "".join("\\" + c if c in "[]*?!#\\" else c for c in name)


def season_dirs(series: Path):
    for d in [series, *[p for p in series.rglob("*") if p.is_dir()]]:
        if SEASON_DIR.match(d.name) and not any(_dir_ignored(p) for p in [d, *d.parents]):
            yield d


def _dir_ignored(p: Path) -> bool:
    """An empty .ignore hides the whole folder from Jellyfin (one with patterns hides only matches)."""
    ig = p / ".ignore"
    return ig.exists() and not ig.read_text(encoding="utf-8", errors="ignore").strip()


def plan_season(series: Path, sdir: Path, prefer_pack: bool = False):
    season = int(SEASON_DIR.match(sdir.name).group(1))
    have = {}  # episode -> existing good file directly in the season folder
    for f in sdir.iterdir():
        if f.is_file() and f.suffix.lower() in VIDEO:
            m = GOOD.search(f.stem)
            if m and int(m.group(1)) == season:
                have[int(m.group(2))] = f
    loose, packs = [], {}
    for f in sdir.iterdir():
        if f.is_file() and f.suffix.lower() in VIDEO and not GOOD.search(f.stem):
            loose.append(f)
        elif f.is_dir():
            packs[f] = [p for p in f.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO
                        and not any(EXTRA_DIR.match(x.name) for x in p.relative_to(f).parents if x.name)]
    actions, hide_files, hide_dirs = [], [], []

    def take(files, offset_ok):
        parsed = []
        for f in files:
            if EXTRA.search(f.stem):
                continue
            r = parse_episode(f.stem)
            if not r or r[1] == 0 or (r[0] is not None and r[0] != season):
                continue
            parsed.append((r[1], f))
        seen.extend(f for _, f in parsed)
        if not parsed:
            return []
        eps = sorted(e for e, _ in parsed)
        if offset_ok and season > 1 and eps[0] > 1 and eps[-1] - eps[0] + 1 == len(set(eps)):
            parsed = [(e - eps[0] + 1, f) for e, f in parsed]  # absolute numbering (29-38 -> 1-10)
        best = {}
        med = statistics.median(f.stat().st_size for _, f in parsed)
        for e, f in parsed:
            if f.stat().st_size < med * 0.3:  # mini-shorts / recaps sharing numbers
                continue
            if e not in best or f.stat().st_size > best[e].stat().st_size:
                best[e] = f
        return sorted(best.items())

    seen = []  # only files we could number get hidden; unparsed ones stay visible
    for ep, f in take(loose, False):
        if ep not in have:
            actions.append((season, ep, f))
    hide_files.extend(seen)
    for pdir, files in packs.items():
        chosen = take(files, True)
        if not chosen:
            continue
        for ep, f in chosen:
            if ep not in have:
                actions.append((season, ep, f))
            elif prefer_pack:  # e.g. anime: Chinese-sub pack beats an English-only release
                actions.append((season, ep, f))
                hide_files.append(have[ep])
        hide_dirs.append(pdir)
    return actions, hide_files, hide_dirs


def link(src: Path, dst: Path, apply: bool, log):
    if dst.exists():
        return
    log.append(f"  link {dst.name}  <=  {src.relative_to(src.parents[2]) if len(src.parents) > 2 else src.name}")
    if apply:
        os.link(src, dst)


def fix_series(series: Path, apply: bool, prefer_pack: bool = False):
    log = []
    for sdir in season_dirs(series):
        actions, hide_files, hide_dirs = plan_season(series, sdir, prefer_pack)
        if not actions and not hide_files and not hide_dirs:
            continue
        log.append(f"[{sdir}]")
        for season, ep, f in actions:
            stem = f"{series.name} - S{season:02d}E{ep:02d}"
            link(f, sdir / f"{stem}{f.suffix.lower()}", apply, log)
            for s in f.parent.iterdir():
                if s.is_file() and s.suffix.lower() in SUBS and s.name.startswith(f.stem + ".") or \
                   (s.is_file() and s.suffix.lower() in SUBS and s.stem == f.stem):
                    mid = s.name[len(f.stem):-len(s.suffix)].strip(".")
                    lang = sub_lang(mid) or mid
                    link(s, sdir / f"{stem}.{lang}{s.suffix.lower()}" if lang else sdir / f"{stem}{s.suffix.lower()}", apply, log)
        for d in hide_dirs:
            log.append(f"  hide dir  {d.name}")
            if apply:
                (d / ".ignore").write_text("", encoding="utf-8")  # empty = ignore whole folder
        if hide_files:
            log.append(f"  hide {len(hide_files)} loose files via {sdir.name}\\.ignore")
            if apply:
                ig = sdir / ".ignore"
                old = ig.read_text(encoding="utf-8") if ig.exists() else f"{TAG}\n"
                new = [gi_escape(f.name) for f in hide_files if gi_escape(f.name) not in old]
                ig.write_text(old + "".join(n + "\n" for n in new), encoding="utf-8")
    return log


def fix_movie(mdir: Path, apply: bool):
    """If a movie folder has a pack sub-folder containing main movie + Tokuten extras, link main movie & hide pack."""
    log = []
    if any(f.is_file() and f.suffix.lower() in VIDEO for f in mdir.iterdir()):
        return log
    subdirs = [d for d in mdir.iterdir() if d.is_dir() and not _dir_ignored(d)]
    for pdir in subdirs:
        vids = [p for p in pdir.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO
                and not EXTRA.search(p.stem)
                and not any(EXTRA_DIR.match(x.name) for x in p.relative_to(pdir).parents if x.name)]
        if not vids:
            continue
        main_vid = max(vids, key=lambda p: p.stat().st_size)
        stem = mdir.name
        log.append(f"[{mdir}]")
        link(main_vid, mdir / f"{stem}{main_vid.suffix.lower()}", apply, log)
        for s in main_vid.parent.iterdir():
            if s.is_file() and s.suffix.lower() in SUBS and (s.name.startswith(main_vid.stem + ".") or s.stem == main_vid.stem):
                mid = s.name[len(main_vid.stem):-len(s.suffix)].strip(".")
                lang = sub_lang(mid) or mid
                link(s, mdir / f"{stem}.{lang}{s.suffix.lower()}" if lang else mdir / f"{stem}{s.suffix.lower()}", apply, log)
        log.append(f"  hide dir  {pdir.name}")
        if apply:
            (pdir / ".ignore").write_text("", encoding="utf-8")
    return log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("series", nargs="*", help="series folder(s)")
    ap.add_argument("--all", action="store_true", help="every series under media\\anime, media\\tv, and movie packs")
    ap.add_argument("--apply", action="store_true", help="make the links (default: dry run)")
    ap.add_argument("--prefer-pack", action="store_true", help="use the pack sub-folder even where a SxxEyy file exists (hides that file)")
    a = ap.parse_args()
    targets = [Path(s) for s in a.series]
    if a.all:
        targets += [d for r in ROOTS for d in r.iterdir() if d.is_dir()]
    for s in targets:
        for line in fix_series(s, a.apply, a.prefer_pack):
            print(line)
    if a.all:
        mroot = Path(r"Z:\LER-MEDIA\media\movies")
        if mroot.is_dir():
            for m in mroot.iterdir():
                if m.is_dir():
                    for line in fix_movie(m, a.apply):
                        print(line)
    if not a.apply:
        print("(dry run; add --apply)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
