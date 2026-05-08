# Disk Analyzer

A Windows utility for finding what's eating your SSD — without putting your important files at risk.

## What it does

- **Visual treemap** — see at a glance which folders are biggest. Click to drill in, breadcrumb to drill back.
- **Smart Cleanup** — scans known-safe locations (browser caches, dev tool caches, `%TEMP%`, recycle bin, stale `node_modules`) and shows total reclaimable space. Each item is opt-in — nothing deletes automatically.
- **Large Files** — find every file ≥ N MB under any path.
- **Disks** — at-a-glance space remaining on every drive.

## Safety

- **Never deletes automatically.** Every item is a checkbox + double confirmation.
- **Recycle Bin only** — files go to Windows' recycle bin so they're recoverable. Empty it manually when you're sure.
- **Hard blocklist** — `C:\Windows\System32`, `Program Files`, `Documents`, `Desktop`, `Pictures`, `OneDrive`, etc. cannot be suggested or deleted by this tool, even if you try.
- **Locked files skip silently** — if a running app holds a file, it's left alone.

## Setup

```cmd
install.bat
```

Installs Python deps (`pywebview`, `send2trash`, `psutil`) into your user site-packages.

## Run

```cmd
run.bat
```

Or for console output / errors:

```cmd
debug.bat
```

## Usage

1. **Pick a path** — defaults to your user home (`C:\Users\you`). Use `C:\` button for the whole drive (slower).
2. **Scan** — walks the tree in parallel. Progress shown in the status bar.
3. **Treemap** — click big rectangles to drill in. Right-click a row in the table to open in Explorer.
4. **Smart Cleanup** tab — click "Find cleanup candidates", review the list, tick what you want gone, hit "Move selected to Recycle Bin".
5. **Large Files** tab — set threshold (default 1 GB), set root path, find. Tick + recycle the ones you don't need.

## Categories scanned by Smart Cleanup

| Category | Confidence | What it is |
|---|---|---|
| Temp Files | safe | `%TEMP%`, `C:\Windows\Temp` |
| Browser Caches | safe | Chrome, Edge, Firefox, Brave |
| Developer Caches | safe / likely-safe | npm, pnpm, yarn, pip, cargo, gradle, maven, nuget, go-build, pub-cache |
| Windows Update | likely-safe | `SoftwareDistribution\Download`, Delivery Optimization |
| Recycle Bin | likely-safe | `$Recycle.Bin` (empty via Windows for full effect) |
| Crash Dumps | safe | `AppData\Local\CrashDumps`, `Windows\Minidump` |
| Thumbnail Cache | review | Windows thumb/icon cache (mostly locked by Explorer) |
| Stale node_modules | likely-safe | `node_modules` not modified in 90+ days, > 50 MB |

## Files

```
disk-analyzer/
├── analyzer.py       # pywebview entry, JS API
├── scanner.py        # parallel directory walker
├── suggestions.py    # smart cleanup detectors
├── safety.py         # blocklist & precious-folder rails
├── assets/
│   ├── index.html    # UI shell
│   ├── app.css       # dark theme
│   └── app.js        # treemap + tabs + cleanup flow
├── requirements.txt
├── install.bat
├── run.bat
└── debug.bat
```

## Notes

- A full `C:\` scan can take a few minutes and may show errors for system folders we can't read — that's expected.
- The smart-cleanup scanner caps each location at 500k files to avoid stalls; if you have a single folder bigger than that, it'll show "≥ X bytes" instead of an exact total.
- Recycle Bin can't be moved to itself; for that category, use Windows' "Empty Recycle Bin" right-click menu.
