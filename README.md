<p align="center"><img src="logo.png" width="120" alt="KestrelBoost logo"></p>

# KestrelBoost

![100% Open Source](https://img.shields.io/badge/100%25-Open%20Source-22d3ee) ![License: GPL v3](https://img.shields.io/badge/License-GPL%20v3-blue) ![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab) ![Platform: Windows 11](https://img.shields.io/badge/Platform-Windows%2011-0078d4) ![Downloads](https://img.shields.io/github/downloads/runhavocc/kestrel-boost/total?color=22d3ee&label=Downloads)

Open-source process and gaming performance optimizer for Windows 11.

<p align="center"><img src="demo.gif" width="960" alt="KestrelBoost demo"></p>

**[Download Windows 64-bit `.exe` (No Python Required)](https://github.com/runhavocc/kestrel-boost/releases/latest)**

Extract the zip. To link the suite apps, extract every zip into the same parent folder. The build is unsigned, so SmartScreen may warn: choose **More info**, then **Run anyway**.

![KestrelBoost screenshot](screenshot.png)

## Install from source
Requires Windows 11, Python 3.10+.

    git clone https://github.com/runhavocc/kestrel-boost.git KestrelBoost
    cd KestrelBoost
    pip install -r requirements.txt
    launch.bat

Keep the folder name `KestrelBoost`: the suite apps find each other as sibling folders.

Open-source Windows 11 process and gaming performance optimizer (GPL-3.0-or-later).

## What it does
- **Game boost:** games from Kestrel Launcher's library plus your own `.exe` files get High CPU priority and a faster power plan, restored when they close. Pinning background apps is optional.
- **ProBalance:** while gaming or fullscreen, lowers busy background processes to Below Normal and restores them afterwards. Windows system processes are never touched.
- **RAM:** trims working sets; purges the standby list when run as administrator.
- **Rules:** right-click a process for priority, core affinity, watchlist or exclusion. Saved in `rules.json`.

## Limits
- Standby purge and High I/O priority need administrator. Some anti-cheat games refuse priority changes.
- Trimming frees working sets, which Windows may page back in; it does not guarantee more FPS.
- A library entry that is only a launcher stub won't match the real game process: add the game's own `.exe`.
- Closing the window keeps it in the tray. Quit from the tray to restore everything. If it is force-killed, the power plan is restored at next start; priorities and affinity reset when those apps restart.

## FAQ

### Why does Windows SmartScreen warn on the `.exe`?

The builds are unsigned. Code-signing certificates typically cost $100-300+ a year, and this is a free open-source project. SmartScreen warns about unsigned or little-known downloads; choose **More info**, then **Run anyway**. The full Python source code is in this repository, so you can read it or run the app from source instead.

## Why This vs. Paid/Bloated Apps

| | KestrelBoost | Typical paid or account-based optimizer |
|---|---|---|
| Price | Free | Paid or freemium |
| Ads and upsells | None | Common |
| Telemetry | None | Common |
| Source code | Public, GPL v3, so you can see what it changes | Usually closed |
| Changes | Priorities and power plan are restored when a game closes | Varies |
| FPS promises | None: results depend on your PC | Often advertised |

The right-hand column describes common patterns, not any particular product.

## Part of the Kestrel Suite

| App | What it does | Windows build |
|---|---|---|
| [**Kestrel Launcher**](https://github.com/runhavocc/kestrel-launcher) | Game library that finds installed games and tracks playtime | [Download](https://github.com/runhavocc/kestrel-launcher/releases/latest) |
| [**Kestrel Hub**](https://github.com/runhavocc/kestrel-hub) | One window to launch, stop and theme the suite | [Download](https://github.com/runhavocc/kestrel-hub/releases/latest) |
| [**KestrelClip**](https://github.com/runhavocc/kestrel-clip) | Instant replay with FFmpeg and NVENC | [Download](https://github.com/runhavocc/kestrel-clip/releases/latest) |
| [**KestrelBoost**](https://github.com/runhavocc/kestrel-boost) | Process priority, power plan and RAM tool for gaming | [Download](https://github.com/runhavocc/kestrel-boost/releases/latest) |
| [**KestrelCut**](https://github.com/runhavocc/kestrel-cut) | Local AI prompt video editor | [Download](https://github.com/runhavocc/kestrel-cut/releases/latest) |
