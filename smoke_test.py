"""Smoke test. Acts only on processes it starts; switches the power plan briefly and restores it."""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
import psutil
import governor as G

tmp = Path(tempfile.mkdtemp())
failed = []


def check(label, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {label}  {detail}")
    if not ok:
        failed.append(label)


cores = psutil.cpu_percent(interval=0.5, percpu=True)
check("per-core readings", len(cores) == len(G.CPUS), [round(c) for c in cores])
g = G.Governor(tmp / "rules.json")
m = g.memory.read()
check("standby/free RAM", m["standby"] is not None and m["free"] is not None,
      {k: f"{v / 2**30:.1f}GB" for k, v in m.items() if v is not None})
check("GameLauncher import", not G.LIBRARY.exists() or bool(g.library_games), f"{len(g.library_games)} games")

fake, discord = tmp / "fakegame.exe", tmp / "discord.exe"
for target in (fake, discord):
    shutil.copy(r"C:\Windows\System32\ping.exe", target)
quiet = dict(stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
game = subprocess.Popen([fake, "-t", "127.0.0.1"], **quiet)
chat = subprocess.Popen([discord, "-t", "127.0.0.1"], **quiet)
busy = subprocess.Popen([sys.executable, "-c", "while True: pass"], **quiet)
plan = G.active_plan()
try:
    pg, pc, pb = (psutil.Process(p.pid) for p in (game, chat, busy))
    g.scope = {game.pid, chat.pid, busy.pid}
    g.rules.update(custom_games=[str(fake)], threshold=4, pin_background=True)
    g.tick()
    time.sleep(2)
    g.tick()
    check("game detected", g.snapshot["mode"] == "Gaming", g.snapshot["games"])
    check("game CPU priority High", pg.nice() == psutil.HIGH_PRIORITY_CLASS)
    check("background app pinned", pc.cpu_affinity() == G.LAST4, pc.cpu_affinity())
    check("ProBalance restrains busy process", pb.nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS,
          f"events={g.events}")
    print("      power plan during game:", G.active_plan(), "was", plan)
    print("      I/O priority:", pg.ionice(), "admin:", G.is_admin())
    game.kill()
    game.wait()
    g.tick()
    check("busy priority restored", pb.nice() == psutil.NORMAL_PRIORITY_CLASS)
    check("pinned app restored", pc.cpu_affinity() == G.CPUS)
    check("power plan restored", G.active_plan() == plan)
    count, purged = g.trim()
    check("working set trim", count >= 1, f"trimmed={count} purge skipped in test")
finally:
    g.release()
    for p in (game, chat, busy):
        p.kill()

g.set_rule("example.exe", "priority", "High")
saved = json.loads((tmp / "rules.json").read_text("utf-8"))
check("rules.json persistence", saved["process_rules"]["example.exe"] == {"priority": "High"}
      and G.Governor(tmp / "rules.json").rules["threshold"] == 4)
for line in g.log_lines:
    print("      log:", line[1])
print("FAILED:" if failed else "ALL PASSED", ", ".join(failed))
sys.exit(1 if failed else 0)
