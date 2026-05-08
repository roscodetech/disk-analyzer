"""Safety rails — paths that must NEVER be auto-suggested for deletion."""
from __future__ import annotations
import os


# Hard blocklist: never delete or even suggest deletion of anything under these.
HARD_BLOCKLIST = [
    r"C:\Windows\System32",
    r"C:\Windows\SysWOW64",
    r"C:\Windows\WinSxS",
    r"C:\Windows\Boot",
    r"C:\Windows\Fonts",
    r"C:\Windows\assembly",
    r"C:\Program Files",
    r"C:\Program Files (x86)",
    r"C:\ProgramData\Microsoft\Windows Defender",
    r"C:\$Recycle.Bin\S-1-5-18",  # SYSTEM recycle
]


# User-data folders we treat as precious — no auto-suggest, even if old.
USER_PRECIOUS = [
    "Documents",
    "Desktop",
    "Pictures",
    "Videos",
    "Music",
    "Contacts",
    "Favorites",
    "Links",
    "Saved Games",
    "OneDrive",
    "Dropbox",
    "Google Drive",
    "iCloudDrive",
]


def _norm(p: str) -> str:
    return os.path.normpath(p).lower()


def is_blocked(path: str) -> bool:
    """Return True if path is under the hard blocklist."""
    p = _norm(path)
    for blocked in HARD_BLOCKLIST:
        b = _norm(blocked)
        if p == b or p.startswith(b + os.sep):
            return True
    return False


def is_precious(path: str) -> bool:
    """Return True if path is under a user precious folder."""
    p = _norm(path)
    home = _norm(os.path.expanduser("~"))
    for folder in USER_PRECIOUS:
        precious = _norm(os.path.join(home, folder))
        if p == precious or p.startswith(precious + os.sep):
            return True
    return False


def is_safe_to_delete(path: str) -> tuple[bool, str | None]:
    """Check if deletion is safe. Returns (allowed, reason_if_blocked)."""
    if not path:
        return False, "empty path"
    if is_blocked(path):
        return False, "system path (blocklisted)"
    if is_precious(path):
        return False, "user data folder (Documents/Desktop/etc.)"
    if not os.path.exists(path):
        return False, "path no longer exists"
    return True, None
