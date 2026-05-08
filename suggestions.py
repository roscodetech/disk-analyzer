"""Smart cleanup suggestions — known-safe targets only."""
from __future__ import annotations
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, asdict

from safety import is_safe_to_delete, is_blocked


@dataclass
class Suggestion:
    category: str
    label: str
    path: str
    size: int
    confidence: str  # safe | likely-safe | review
    last_modified: float | None = None
    note: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _dir_size(path: str, max_files: int = 500_000) -> tuple[int, float | None]:
    """Sum sizes under path; returns (bytes, latest_mtime). Capped to avoid runaway."""
    total = 0
    latest: float | None = None
    count = 0
    try:
        for root, _dirs, files in os.walk(path, topdown=True, onerror=lambda e: None,
                                          followlinks=False):
            for f in files:
                count += 1
                if count > max_files:
                    return total, latest
                try:
                    st = os.stat(os.path.join(root, f), follow_symlinks=False)
                    total += st.st_size
                    if latest is None or st.st_mtime > latest:
                        latest = st.st_mtime
                except OSError:
                    pass
    except OSError:
        pass
    return total, latest


# --- individual scanners ----------------------------------------------------

def _scan_temp() -> list[Suggestion]:
    out = []
    candidates = [
        ("Windows User Temp", os.environ.get("TEMP", ""), "safe"),
        ("Windows User Temp (TMP)", os.environ.get("TMP", ""), "safe"),
        ("Windows System Temp", r"C:\Windows\Temp", "safe"),
    ]
    seen: set[str] = set()
    for label, p, conf in candidates:
        if not p or not os.path.isdir(p):
            continue
        np = os.path.normpath(p).lower()
        if np in seen:
            continue
        seen.add(np)
        size, mtime = _dir_size(p)
        if size > 0:
            out.append(Suggestion(
                category="Temp Files",
                label=label,
                path=p,
                size=size,
                confidence=conf,
                last_modified=mtime,
                note="Operating system temp files. Some may be locked by running programs — that's fine, those will skip."
            ))
    return out


def _scan_browser_caches() -> list[Suggestion]:
    home = os.path.expanduser("~")
    targets = [
        ("Chrome Cache", os.path.join(home, r"AppData\Local\Google\Chrome\User Data\Default\Cache")),
        ("Chrome Code Cache", os.path.join(home, r"AppData\Local\Google\Chrome\User Data\Default\Code Cache")),
        ("Chrome GPUCache", os.path.join(home, r"AppData\Local\Google\Chrome\User Data\Default\GPUCache")),
        ("Edge Cache", os.path.join(home, r"AppData\Local\Microsoft\Edge\User Data\Default\Cache")),
        ("Edge Code Cache", os.path.join(home, r"AppData\Local\Microsoft\Edge\User Data\Default\Code Cache")),
        ("Brave Cache", os.path.join(home, r"AppData\Local\BraveSoftware\Brave-Browser\User Data\Default\Cache")),
    ]
    ff = os.path.join(home, r"AppData\Local\Mozilla\Firefox\Profiles")
    if os.path.isdir(ff):
        try:
            for prof in os.listdir(ff):
                cache = os.path.join(ff, prof, "cache2")
                if os.path.isdir(cache):
                    targets.append((f"Firefox Cache ({prof})", cache))
        except OSError:
            pass

    out = []
    for label, p in targets:
        if os.path.isdir(p):
            size, mtime = _dir_size(p)
            if size > 0:
                out.append(Suggestion(
                    category="Browser Caches",
                    label=label,
                    path=p,
                    size=size,
                    confidence="safe",
                    last_modified=mtime,
                    note="Browser cache. Will rebuild as you browse. Won't log you out."
                ))
    return out


def _scan_dev_caches() -> list[Suggestion]:
    home = os.path.expanduser("~")
    targets = [
        ("npm cache", os.path.join(home, r"AppData\Roaming\npm-cache"), "safe"),
        ("npm cache (Local)", os.path.join(home, r"AppData\Local\npm-cache"), "safe"),
        ("pnpm store", os.path.join(home, r"AppData\Local\pnpm\store"), "likely-safe"),
        ("yarn cache", os.path.join(home, r"AppData\Local\Yarn\Cache"), "safe"),
        ("pip cache", os.path.join(home, r"AppData\Local\pip\Cache"), "safe"),
        ("Cargo registry cache", os.path.join(home, r".cargo\registry\cache"), "safe"),
        ("Cargo git db", os.path.join(home, r".cargo\git"), "likely-safe"),
        ("Gradle caches", os.path.join(home, r".gradle\caches"), "likely-safe"),
        ("Maven local repo", os.path.join(home, r".m2\repository"), "review"),
        ("NuGet global packages", os.path.join(home, r".nuget\packages"), "likely-safe"),
        ("Go build cache", os.path.join(home, r"AppData\Local\go-build"), "safe"),
        ("Flutter pub-cache", os.path.join(home, r"AppData\Local\Pub\Cache"), "review"),
        ("Docker WSL data", os.path.join(home, r"AppData\Local\Docker\wsl"), "review"),
    ]
    out = []
    for label, p, conf in targets:
        if os.path.isdir(p):
            size, mtime = _dir_size(p)
            if size > 0:
                out.append(Suggestion(
                    category="Developer Caches",
                    label=label,
                    path=p,
                    size=size,
                    confidence=conf,
                    last_modified=mtime,
                    note="Package manager cache. Re-downloaded on next install/build."
                ))
    return out


def _scan_windows_update() -> list[Suggestion]:
    out = []
    p = r"C:\Windows\SoftwareDistribution\Download"
    if os.path.isdir(p):
        size, mtime = _dir_size(p)
        if size > 0:
            out.append(Suggestion(
                category="Windows Update",
                label="Windows Update Downloads",
                path=p,
                size=size,
                confidence="likely-safe",
                last_modified=mtime,
                note="Windows update installer cache. Best to stop the 'Windows Update' service first; otherwise some files will be locked and skip."
            ))
    return out


def _scan_recycle_bin() -> list[Suggestion]:
    out = []
    for drive_letter in "CDEFGH":
        p = f"{drive_letter}:\\$Recycle.Bin"
        if os.path.isdir(p):
            size, _mtime = _dir_size(p)
            if size > 0:
                out.append(Suggestion(
                    category="Recycle Bin",
                    label=f"Recycle Bin ({drive_letter}:)",
                    path=p,
                    size=size,
                    confidence="likely-safe",
                    last_modified=None,
                    note="Empty via Windows for cleanest result. (We can't recycle the recycle bin — use the Empty button below.)"
                ))
    return out


def _scan_old_node_modules(roots: list[str], age_days: int = 90,
                           min_size: int = 50_000_000) -> list[Suggestion]:
    out = []
    cutoff = time.time() - age_days * 86400
    for root in roots:
        if not os.path.isdir(root):
            continue
        try:
            for dirpath, dirnames, _files in os.walk(root, followlinks=False,
                                                     onerror=lambda e: None):
                if "node_modules" in dirnames:
                    nm = os.path.join(dirpath, "node_modules")
                    try:
                        mtime = os.path.getmtime(nm)
                    except OSError:
                        dirnames.remove("node_modules")
                        continue
                    if mtime < cutoff:
                        size, _ = _dir_size(nm)
                        if size > min_size:
                            days = int((time.time() - mtime) / 86400)
                            out.append(Suggestion(
                                category="Stale node_modules",
                                label=f"node_modules in {os.path.basename(dirpath) or dirpath}",
                                path=nm,
                                size=size,
                                confidence="likely-safe",
                                last_modified=mtime,
                                note=f"Untouched {days} days. Re-run `npm install` if you return to this project."
                            ))
                    dirnames.remove("node_modules")
                # don't descend into .git for speed
                if ".git" in dirnames:
                    dirnames.remove(".git")
        except OSError:
            pass
    return out


def _scan_crash_dumps() -> list[Suggestion]:
    home = os.path.expanduser("~")
    targets = [
        os.path.join(home, r"AppData\Local\CrashDumps"),
        r"C:\Windows\Minidump",
        r"C:\Windows\LiveKernelReports",
    ]
    out = []
    for p in targets:
        if os.path.isdir(p):
            size, mtime = _dir_size(p)
            if size > 0:
                out.append(Suggestion(
                    category="Crash Dumps",
                    label=os.path.basename(p) or p,
                    path=p,
                    size=size,
                    confidence="safe",
                    last_modified=mtime,
                    note="Diagnostic dumps from crashed programs. Safe to delete."
                ))
    return out


def _scan_thumbnail_cache() -> list[Suggestion]:
    home = os.path.expanduser("~")
    p = os.path.join(home, r"AppData\Local\Microsoft\Windows\Explorer")
    out = []
    if os.path.isdir(p):
        size = 0
        latest: float | None = None
        try:
            for f in os.listdir(p):
                if f.startswith("thumbcache_") or f.startswith("iconcache_"):
                    fp = os.path.join(p, f)
                    try:
                        st = os.stat(fp)
                        size += st.st_size
                        if latest is None or st.st_mtime > latest:
                            latest = st.st_mtime
                    except OSError:
                        pass
        except OSError:
            pass
        if size > 0:
            # Note: we suggest the dir but deletion will skip locked files (Explorer holds them).
            out.append(Suggestion(
                category="Thumbnail Cache",
                label="Windows thumbnail / icon cache",
                path=p,
                size=size,
                confidence="review",
                last_modified=latest,
                note="Most files here are locked by Explorer; close Explorer windows before cleaning."
            ))
    return out


def _scan_delivery_optimization() -> list[Suggestion]:
    p = r"C:\Windows\SoftwareDistribution\DeliveryOptimization"
    out = []
    if os.path.isdir(p):
        size, mtime = _dir_size(p)
        if size > 0:
            out.append(Suggestion(
                category="Windows Update",
                label="Delivery Optimization cache",
                path=p,
                size=size,
                confidence="likely-safe",
                last_modified=mtime,
                note="Cached Windows Update / app downloads shared with peers."
            ))
    return out


SCANNERS = [
    _scan_temp,
    _scan_browser_caches,
    _scan_dev_caches,
    _scan_windows_update,
    _scan_delivery_optimization,
    _scan_recycle_bin,
    _scan_crash_dumps,
    _scan_thumbnail_cache,
]


def scan_all(extra_roots: list[str] | None = None) -> list[Suggestion]:
    """Run all suggestion scanners in parallel. Sorted by size desc."""
    out: list[Suggestion] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(s) for s in SCANNERS]
        if extra_roots:
            futures.append(pool.submit(_scan_old_node_modules, extra_roots))
        for f in as_completed(futures):
            try:
                out.extend(f.result())
            except Exception:
                pass

    # defensive filter: never include hard-blocked paths
    out = [s for s in out if not is_blocked(s.path)]
    out.sort(key=lambda s: s.size, reverse=True)
    return out


def find_large_files(root: str, min_size: int = 1_000_000_000,
                     limit: int = 100) -> list[Suggestion]:
    """Find files >= min_size bytes under root. Excludes blocklisted paths."""
    found: list[Suggestion] = []
    try:
        for dirpath, dirnames, files in os.walk(root, followlinks=False,
                                                onerror=lambda e: None):
            # prune blocklisted dirs
            dirnames[:] = [d for d in dirnames if not is_blocked(os.path.join(dirpath, d))]
            for f in files:
                fp = os.path.join(dirpath, f)
                try:
                    st = os.stat(fp, follow_symlinks=False)
                    if st.st_size >= min_size:
                        found.append(Suggestion(
                            category="Large Files",
                            label=f,
                            path=fp,
                            size=st.st_size,
                            confidence="review",
                            last_modified=st.st_mtime,
                            note="Large file — review before deleting."
                        ))
                except OSError:
                    pass
    except OSError:
        pass
    found.sort(key=lambda s: s.size, reverse=True)
    return found[:limit]
