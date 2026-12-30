<p align="center"><img src="logo.png" width="120" alt="KestrelBoost logo"></p>

# KestrelBoost

![100% Open Source](https://img.shields.io/badge/100%25-Open%20Source-22d3ee) ![License: GPL v3](https://img.shields.io/badge/License-GPL%20v3-blue) ![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab) ![Platform: Windows 11](https://img.shields.io/badge/Platform-Windows%2011-0078d4)

Open-source process and gaming performance optimizer for Windows 11.

![KestrelBoost screenshot](screenshot.png)

## Download (no Python needed)
Get the Windows 64-bit `.zip` from the [latest release](https://github.com/runhavocc/kestrel-boost/releases/latest) and extract it. Keep the Kestrel app folders side by side so they can find each other.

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
