# SPDX-License-Identifier: GPL-3.0-or-later
"""KestrelBoost engine: game boost, ProBalance and RAM trimming. No Qt here."""
import sys
import collections, ctypes, json, mmap, os, re, subprocess, threading, time
from ctypes import wintypes as W
from pathlib import Path
import psutil

BASE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def find_library(base):
    """Newest Kestrel Launcher library.json in the sibling and common install folders."""
    names = ("KestrelLauncher", "GameLauncher")
    roots = (base.parent, Path(base.anchor) / "Games", Path(base.anchor))
    found = [root / name / "library.json" for root in roots for name in names]
    for name in names:  # Windows "Extract All" nests each zip in a folder of its own
        found += base.parent.parent.glob(f"{name}*/{name}/library.json")
    found = [p for p in found if p.is_file()]
    return max(found, key=lambda p: p.stat().st_mtime) if found else base.parent / names[0] / "library.json"


LIBRARY = find_library(BASE)
CPUS = list(range(psutil.cpu_count()))
LAST4 = CPUS[-4:]
PROTECTED = {"system", "system idle process", "registry", "memory compression", "secure system",
             "csrss.exe", "dwm.exe", "audiodg.exe", "svchost.exe", "explorer.exe", "smss.exe",
             "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe", "fontdrvhost.exe", "msmpeng.exe"}
BACKGROUND = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "discord.exe",
              "steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe", "battle.net.exe",
              "upc.exe", "eadesktop.exe", "galaxyclient.exe"}
PRIORITIES = {"Idle": psutil.IDLE_PRIORITY_CLASS, "Below normal": psutil.BELOW_NORMAL_PRIORITY_CLASS,
              "Normal": psutil.NORMAL_PRIORITY_CLASS, "Above normal": psutil.ABOVE_NORMAL_PRIORITY_CLASS,
              "High": psutil.HIGH_PRIORITY_CLASS}
DEFAULTS = {"enabled": True, "probalance": True, "threshold": 18, "power_plan": True, "pin_background": False,
            "io_boost": True, "trim_on_game": False, "trim_low": False, "trim_low_mb": 2048,
            "custom_games": [], "disabled_games": [], "exclude": [], "process_rules": {}, "restore_plan": ""}

norm = lambda p: os.path.normcase(os.path.normpath(p))
is_admin = lambda: bool(ctypes.windll.shell32.IsUserAnAdmin())


def attempt(fn, *a):
    try:
        return fn(*a)
    except (psutil.Error, OSError, ValueError):
        return None


def powercfg(*args):
    return subprocess.run(["powercfg", *args], capture_output=True, text=True, errors="ignore",
                          creationflags=subprocess.CREATE_NO_WINDOW).stdout


def active_plan():
    m = re.search(r"[0-9a-f]{8}-[0-9a-f-]{27}", powercfg("/getactivescheme"))
    return m.group(0) if m else ""


def fast_plan():
    plans = re.findall(r"([0-9a-f]{8}-[0-9a-f-]{27})\s+\((.*)\)", powercfg("/list"))
    for want in ("ultimate performance", "high performance"):
        for guid, name in plans:
            if want in name.lower():
                return guid
    return ""


class Memory:
    """Standby and free list sizes from the kernel memory lists (no admin needed)."""

    def read(self):
        pages = (ctypes.c_size_t * 22)()  # SYSTEM_MEMORY_LIST_INFORMATION
        status = ctypes.WinDLL("ntdll").NtQuerySystemInformation(80, pages, ctypes.sizeof(pages), None)
        vm = psutil.virtual_memory()
        return {"total": vm.total, "used": vm.total - vm.available, "available": vm.available,
                "standby": None if status else sum(pages[5:13]) * mmap.PAGESIZE,
                "free": None if status else (pages[0] + pages[1]) * mmap.PAGESIZE}


def purge_standby():
    """Empty the Windows standby list. Needs an elevated process."""
    if not is_admin():
        return False
    adv, k32 = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = W.HANDLE
    k32.CloseHandle.argtypes = [W.HANDLE]
    adv.OpenProcessToken.argtypes = [W.HANDLE, W.DWORD, ctypes.POINTER(W.HANDLE)]
    adv.AdjustTokenPrivileges.argtypes = [W.HANDLE, W.BOOL, ctypes.c_void_p, W.DWORD,
                                          ctypes.c_void_p, ctypes.c_void_p]

    class Privileges(ctypes.Structure):
        _fields_ = [("count", W.DWORD), ("low", W.DWORD), ("high", W.LONG), ("attr", W.DWORD)]

    token, tp = W.HANDLE(), Privileges(1, 0, 0, 2)
    adv.OpenProcessToken(k32.GetCurrentProcess(), 0x28, ctypes.byref(token))
    adv.LookupPrivilegeValueW(None, "SeProfileSingleProcessPrivilege", ctypes.byref(tp, 4))
    adv.AdjustTokenPrivileges(token, False, ctypes.byref(tp), 0, None, None)
    k32.CloseHandle(token)
    command = ctypes.c_int(4)  # MemoryPurgeStandbyList
    return ctypes.WinDLL("ntdll").NtSetSystemInformation(80, ctypes.byref(command), 4) == 0


def empty_working_set(pid):
    k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    k32.OpenProcess.restype = W.HANDLE
    psapi.EmptyWorkingSet.argtypes = k32.CloseHandle.argtypes = [W.HANDLE]
    h = k32.OpenProcess(0x1100, False, pid)  # query limited + set quota
    if not h:
        return False
    ok = bool(psapi.EmptyWorkingSet(h))
    k32.CloseHandle(h)
    return ok


def foreground():
    """(pid, is_fullscreen) of the foreground window."""
    u = ctypes.WinDLL("user32")
    u.GetForegroundWindow.restype = u.MonitorFromWindow.restype = W.HWND
    u.MonitorFromWindow.argtypes = [W.HWND, W.DWORD]
    u.GetMonitorInfoW.argtypes = [W.HANDLE, ctypes.c_void_p]
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return 0, False
    pid, rect, cls = W.DWORD(), W.RECT(), ctypes.create_unicode_buffer(64)
    u.GetWindowThreadProcessId(W.HWND(hwnd), ctypes.byref(pid))
    u.GetWindowRect(W.HWND(hwnd), ctypes.byref(rect))
    u.GetClassNameW(W.HWND(hwnd), cls, 64)

    class Info(ctypes.Structure):
        _fields_ = [("size", W.DWORD), ("monitor", W.RECT), ("work", W.RECT), ("flags", W.DWORD)]

    info = Info(ctypes.sizeof(Info))
    u.GetMonitorInfoW(u.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    m = info.monitor
    full = (cls.value not in ("Progman", "WorkerW") and rect.left <= m.left and rect.top <= m.top
            and rect.right >= m.right and rect.bottom >= m.bottom)
    return pid.value, full


class Governor:
    def __init__(self, rules_path=BASE / "rules.json", library=LIBRARY):
        self.path, self.library = Path(rules_path), Path(library)
        self.lock, self.stop_event = threading.RLock(), threading.Event()
        self.log_lines = collections.deque(maxlen=500)
        self.log_count = self.events = 0
        self.rules = json.loads(json.dumps(DEFAULTS))
        if self.path.exists():
            try:
                self.rules.update(json.loads(self.path.read_text("utf-8")))
            except (ValueError, OSError) as e:
                os.replace(self.path, self.path.with_suffix(".bad.json"))
                self.log(f"rules.json was unreadable, kept as rules.bad.json ({e})")
        self.memory = Memory()
        self.restrained, self.boosted, self.pinned, self.ruled = {}, {}, {}, set()
        self.exes, self.gaming, self.last_trim, self.scope = {}, False, 0, None
        self.snapshot = {"mode": "Starting", "cores": [0] * len(CPUS), "memory": self.memory.read(),
                         "processes": [], "games": []}
        self.restore_plan()  # recover if a previous run was killed mid-game
        self.load_library()

    def log(self, text):
        self.log_count += 1
        self.log_lines.append((self.log_count, f"{time.strftime('%H:%M:%S')}  {text}"))

    def save(self):
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.rules, indent=2), "utf-8")
            os.replace(tmp, self.path)

    def load_library(self):
        self.library_games = {}
        try:
            for g in json.loads(self.library.read_text("utf-8-sig")).get("games", []):
                if str(g.get("exe", "")).lower().endswith(".exe"):
                    self.library_games[norm(g["exe"])] = g.get("title") or Path(g["exe"]).stem
        except FileNotFoundError:
            pass
        except (ValueError, OSError, AttributeError) as e:
            self.log(f"Could not read GameLauncher library: {e}")

    def games(self):
        """All known games: normalised exe path -> title."""
        custom = {norm(p): Path(p).stem for p in self.rules["custom_games"]}
        return {**self.library_games, **custom}

    def restore_plan(self):
        if self.rules["restore_plan"]:
            powercfg("/setactive", self.rules["restore_plan"])
            self.log("Restored previous power plan")
            self.rules["restore_plan"] = ""
            self.save()

    def scan(self):
        rows, exes = [], {}
        for p in psutil.process_iter():
            try:
                with p.oneshot():
                    key = (p.pid, p.create_time())
                    name = p.name()
                    cpu = p.cpu_percent(None) / len(CPUS)
                    mem = attempt(p.memory_info)
                    nice = attempt(p.nice)
                exes[key] = self.exes[key] if key in self.exes else (attempt(p.exe) or "")
                rows.append({"p": p, "key": key, "pid": p.pid, "name": name, "exe": exes[key],
                             "cpu": 0 if p.pid == 0 else cpu, "ram": mem.rss if mem else 0, "nice": nice})
            except psutil.Error:
                continue
        self.exes = exes
        return rows

    def may_touch(self, r):
        return (r["name"].lower() not in PROTECTED and r["pid"] not in (0, 4, os.getpid())
                and (self.scope is None or r["pid"] in self.scope))

    def change(self, store, r, getter, value):
        """Set a priority or affinity, remembering the original so it can be restored."""
        p = r["p"]
        old = attempt(getattr(p, getter))
        if old is None:
            return False
        attempt(getattr(p, getter), value)
        if attempt(getattr(p, getter)) != value:
            return False
        store.setdefault((r["key"], getter), (p, old))
        return True

    def restore(self, store, keys=None):
        for k in list(store if keys is None else keys):
            entry = store.pop(k, None)
            if entry:
                p, old = entry
                if k[1] == "cpu_affinity" and old == LAST4:
                    old = CPUS  # child processes inherit our pinning
                if attempt(p.is_running):
                    attempt(getattr(p, k[1]), old)

    def release(self):
        for store in (self.restrained, self.pinned, self.boosted):
            self.restore(store)
        self.restore_plan()
        self.gaming = False

    def tick(self):
        with self.lock:
            rules, rows = self.rules, self.scan()
            games = self.games()
            off = set(map(norm, rules["disabled_games"]))
            names = {os.path.basename(g): g for g in games if g not in off}
            running, titles = [], set()
            for r in rows:
                # Anti-cheat games can hide their path, so fall back to the file name.
                path = norm(r["exe"]) if r["exe"] else names.get(r["name"].lower(), "")
                if path in games and path not in off:
                    running.append(r)
                    titles.add(games[path])
            fg_pid, full = foreground()
            fg_name = next((r["name"].lower() for r in rows if r["pid"] == fg_pid), "")
            enabled = rules["enabled"]
            active = enabled and bool(running)
            if active:
                self.boost(rows, running)
            elif self.gaming:
                self.restore(self.pinned)
                self.restore(self.boosted)
                self.restore_plan()
                self.gaming = False
                self.log("Game closed or boost paused, settings restored")
            self.apply_rules(rows)
            game_pids = {r["pid"] for r in running}
            self.probalance(rows, enabled and rules["probalance"] and (active or full), game_pids, fg_pid, fg_name)
            memory = self.memory.read()
            if (enabled and rules["trim_low"] and memory["available"] < rules["trim_low_mb"] * 2**20
                    and time.time() - self.last_trim > 60):
                self.trim(rows, game_pids | {fg_pid})
            mode = "Paused" if not enabled else "Gaming" if active else "Fullscreen" if full else "Desktop"
            self.snapshot = {"mode": mode, "cores": psutil.cpu_percent(percpu=True), "memory": memory,
                             "processes": rows, "games": sorted(titles)}

    def boost(self, rows, running):
        rules, started = self.rules, not self.gaming
        self.gaming = True
        game_pids = {r["pid"] for r in running}
        for r in running:
            if (r["key"], "nice") in self.boosted or not self.may_touch(r):
                continue
            self.restore(self.restrained, [(r["key"], "nice")])
            ok = self.change(self.boosted, r, "nice", psutil.HIGH_PRIORITY_CLASS)
            if not ok:  # remember the attempt so it is not retried and logged every tick
                self.boosted[(r["key"], "nice")] = (r["p"], r["nice"] or psutil.NORMAL_PRIORITY_CLASS)
            io = rules["io_boost"] and self.change(self.boosted, r, "ionice", psutil.IOPRIO_HIGH)
            self.change(self.boosted, r, "cpu_affinity", CPUS)
            self.log(f"Boost {r['name']}: CPU {'High' if ok else 'denied'}, I/O "
                     f"{'High' if io else 'unchanged (off, or needs admin)'}")
        if started:
            if rules["power_plan"]:
                old, new = active_plan(), fast_plan()
                if old and new and old != new:
                    rules["restore_plan"] = old
                    self.save()
                    powercfg("/setactive", new)
                    self.log("Switched to performance power plan")
            if rules["trim_on_game"]:
                self.trim(rows, game_pids)
        if not rules["pin_background"]:
            self.restore(self.pinned)
            return
        for r in rows:
            if (r["name"].lower() in BACKGROUND and r["pid"] not in game_pids and self.may_touch(r)
                    and (r["key"], "cpu_affinity") not in self.pinned
                    and "affinity" not in rules["process_rules"].get(r["name"].lower(), {})):
                self.change(self.pinned, r, "cpu_affinity", LAST4)

    def probalance(self, rows, on, game_pids, fg_pid, fg_name):
        if not on:
            self.restore(self.restrained)
            return
        limit, exclude = self.rules["threshold"], set(self.rules["exclude"])
        for r in rows:
            k, name = (r["key"], "nice"), r["name"].lower()
            skip = (not self.may_touch(r) or r["pid"] in game_pids or r["pid"] == fg_pid or name == fg_name
                    or name in exclude or "priority" in self.rules["process_rules"].get(name, {}))
            if k in self.restrained:
                if skip or r["cpu"] < limit / 2:
                    self.restore(self.restrained, [k])
                    self.log(f"ProBalance released {r['name']}")
            elif (not skip and r["cpu"] > limit and r["nice"] in (
                    psutil.NORMAL_PRIORITY_CLASS, psutil.ABOVE_NORMAL_PRIORITY_CLASS)):
                if self.change(self.restrained, r, "nice", psutil.BELOW_NORMAL_PRIORITY_CLASS):
                    self.events += 1
                    self.log(f"ProBalance restrained {r['name']} ({r['cpu']:.0f}% CPU)")
        live = {r["key"] for r in rows}
        for k in [k for k in self.restrained if k[0] not in live]:
            del self.restrained[k]

    def apply_rules(self, rows):
        """Saved per-exe priority and affinity, applied once per process."""
        for r in rows:
            rule = self.rules["process_rules"].get(r["name"].lower())
            if rule and r["key"] not in self.ruled and self.may_touch(r):
                self.ruled.add(r["key"])
                if "priority" in rule:
                    attempt(r["p"].nice, PRIORITIES[rule["priority"]])
                if "affinity" in rule:
                    attempt(r["p"].cpu_affinity, [c for c in rule["affinity"] if c in CPUS] or CPUS)

    def set_rule(self, name, field, value):
        with self.lock:
            if name.lower() in PROTECTED:
                self.log(f"{name} is a protected system process")
                return
            self.rules["process_rules"].setdefault(name.lower(), {})[field] = value
            self.ruled.clear()
            self.save()
            self.log(f"Saved {field} rule for {name}")

    def trim(self, rows=None, keep=()):
        with self.lock:
            self.last_trim = time.time()
            rows = rows or self.scan()
            before = psutil.virtual_memory().available
            count = sum(empty_working_set(r["pid"]) for r in rows if self.may_touch(r) and r["pid"] not in keep)
            purged = self.scope is None and purge_standby()
            gain = (psutil.virtual_memory().available - before) / 2**20
            self.log(f"Trimmed {count} processes, standby list {'purged' if purged else 'not purged (needs admin)'}, "
                     f"available RAM {gain:+.0f} MB")
            return count, purged

    def run(self):
        while not self.stop_event.is_set():
            try:
                self.tick()
            except Exception as e:  # keep governing, but show the error
                self.log(f"Engine error: {type(e).__name__}: {e}")
            self.stop_event.wait(1.5)

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if hasattr(self, "thread"):
            self.thread.join(10)
        with self.lock:
            self.release()
