"""Disk Analyzer — pywebview entry point."""
from __future__ import annotations
import os
import subprocess
import sys
import threading
import traceback
from pathlib import Path

import webview
from send2trash import send2trash

import scanner
import suggestions
import safety


HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"


def _format_size(n: float) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(n) < 1024.0:
            return f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} PB"


class API:
    def __init__(self) -> None:
        self._tree: scanner.Node | None = None
        self._tree_root: str | None = None
        self._scan_done = True
        self._scan_error: str | None = None
        self._scan_progress_path = ""
        self._scan_files_seen = 0
        self._scan_lock = threading.Lock()
        self._window: webview.Window | None = None

    def set_window(self, w: webview.Window) -> None:
        self._window = w

    # ---------------- folder picker / disk info ----------------

    def pick_folder(self) -> str | None:
        if not self._window:
            return None
        try:
            result = self._window.create_file_dialog(
                webview.FOLDER_DIALOG, allow_multiple=False
            )
        except Exception:
            return None
        if result:
            return result[0]
        return None

    def home_dir(self) -> str:
        return os.path.expanduser("~")

    def disk_info(self) -> list[dict]:
        try:
            import psutil
        except ImportError:
            return []
        out = []
        for p in psutil.disk_partitions(all=False):
            try:
                u = psutil.disk_usage(p.mountpoint)
                out.append({
                    "device": p.device,
                    "mountpoint": p.mountpoint,
                    "fstype": p.fstype,
                    "total": u.total,
                    "used": u.used,
                    "free": u.free,
                    "percent": u.percent,
                })
            except OSError:
                pass
        return out

    # ---------------- scan (async with progress) ----------------

    def scan_async(self, path: str) -> dict:
        if not path or not os.path.isdir(path):
            return {"error": f"Not a directory: {path}"}
        with self._scan_lock:
            if not self._scan_done:
                return {"error": "scan already in progress"}
            self._scan_done = False
            self._scan_error = None
            self._scan_progress_path = ""
            self._scan_files_seen = 0
            self._tree = None
            self._tree_root = path
        threading.Thread(target=self._do_scan, args=(path,), daemon=True).start()
        return {"started": True}

    def _do_scan(self, path: str) -> None:
        try:
            def on_progress(current: str, count: int) -> None:
                self._scan_progress_path = current
                self._scan_files_seen = count

            tree = scanner.scan(path, on_progress=on_progress)
            with self._scan_lock:
                self._tree = tree
                self._scan_done = True
        except Exception as e:
            with self._scan_lock:
                self._scan_error = f"{type(e).__name__}: {e}"
                self._scan_done = True
                traceback.print_exc()

    def scan_status(self) -> dict:
        with self._scan_lock:
            return {
                "done": self._scan_done,
                "current": self._scan_progress_path,
                "files_seen": self._scan_files_seen,
                "error": self._scan_error,
            }

    def scan_result(self, max_depth: int = 2) -> dict:
        with self._scan_lock:
            if not self._scan_done:
                return {"error": "scan not done"}
            if self._scan_error:
                return {"error": self._scan_error}
            if not self._tree:
                return {"error": "no tree"}
            return {"tree": self._tree.to_dict(max_depth=max_depth)}

    def get_children(self, path: str, max_depth: int = 1) -> dict:
        with self._scan_lock:
            tree = self._tree
        if not tree:
            return {"error": "no scan yet"}
        node = scanner.find_node(tree, path)
        if not node:
            return {"error": f"path not in current scan: {path}"}
        return {"node": node.to_dict(max_depth=max_depth)}

    # ---------------- suggestions ----------------

    def get_suggestions(self) -> dict:
        try:
            extra = [self._tree_root] if self._tree_root else []
            results = suggestions.scan_all(extra_roots=extra)
            return {"suggestions": [s.to_dict() for s in results]}
        except Exception as e:
            return {"error": f"{type(e).__name__}: {e}"}

    def find_large(self, root: str, min_mb: int = 1000) -> dict:
        try:
            if not os.path.isdir(root):
                return {"error": f"Not a directory: {root}"}
            results = suggestions.find_large_files(
                root, min_size=int(min_mb) * 1024 * 1024
            )
            return {"items": [s.to_dict() for s in results]}
        except Exception as e:
            return {"error": str(e)}

    # ---------------- deletion (Recycle Bin) ----------------

    def delete_to_trash(self, paths: list[str]) -> dict:
        deleted: list[dict] = []
        skipped: list[dict] = []
        errors: list[dict] = []
        bytes_freed = 0
        for p in paths:
            allowed, reason = safety.is_safe_to_delete(p)
            if not allowed:
                skipped.append({"path": p, "reason": reason or "blocked"})
                continue
            try:
                size = _path_size(p)
                send2trash(p)
                deleted.append({"path": p, "size": size})
                bytes_freed += size
            except Exception as e:
                errors.append({"path": p, "error": str(e)})
        return {
            "deleted": deleted,
            "skipped": skipped,
            "errors": errors,
            "bytes_freed": bytes_freed,
        }

    def delete_contents_to_trash(self, path: str) -> dict:
        """Delete the *contents* of a directory to recycle bin (not the dir itself).
        Use this for things like Temp where the folder must remain."""
        if not os.path.isdir(path):
            return {"error": "not a directory"}
        allowed, reason = safety.is_safe_to_delete(path)
        if not allowed:
            return {"error": f"blocked: {reason}"}
        deleted: list[dict] = []
        errors: list[dict] = []
        bytes_freed = 0
        try:
            entries = list(os.scandir(path))
        except OSError as e:
            return {"error": str(e)}
        for entry in entries:
            try:
                size = _path_size(entry.path)
                send2trash(entry.path)
                deleted.append({"path": entry.path, "size": size})
                bytes_freed += size
            except Exception as e:
                errors.append({"path": entry.path, "error": str(e)})
        return {
            "deleted": deleted,
            "errors": errors,
            "bytes_freed": bytes_freed,
        }

    def open_in_explorer(self, path: str) -> bool:
        try:
            if os.path.isfile(path):
                # /select, must be a single token glued to the quoted path
                subprocess.Popen(f'explorer /select,"{path}"')
            elif os.path.isdir(path):
                os.startfile(path)
            else:
                return False
            return True
        except Exception:
            return False

    def format_size(self, n: float) -> str:
        return _format_size(float(n))


def _path_size(path: str) -> int:
    """Best-effort size of a path (file or dir)."""
    try:
        if os.path.isfile(path):
            return os.path.getsize(path)
        total = 0
        for root, _dirs, files in os.walk(path, followlinks=False,
                                          onerror=lambda e: None):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
        return total
    except OSError:
        return 0


def _load_html() -> str:
    html = (ASSETS / "index.html").read_text(encoding="utf-8")
    css = (ASSETS / "app.css").read_text(encoding="utf-8")
    js = (ASSETS / "app.js").read_text(encoding="utf-8")
    return html.replace("/*CSS*/", css).replace("/*JS*/", js)


def main() -> None:
    api = API()
    html = _load_html()
    window = webview.create_window(
        "Disk Analyzer",
        html=html,
        js_api=api,
        width=1320,
        height=860,
        min_size=(940, 620),
        text_select=True,
    )
    api.set_window(window)
    debug = "--debug" in sys.argv
    webview.start(debug=debug)


if __name__ == "__main__":
    main()
