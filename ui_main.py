# SPDX-License-Identifier: GPL-3.0-or-later
"""KestrelBoost dashboard and system tray."""
import ctypes, sys, threading
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer, QRectF
from PyQt6.QtGui import QColor, QIcon, QPainter, QAction
from PyQt6.QtWidgets import *
from governor import BASE, CPUS, PRIORITIES, is_admin
import theme_manager


class CoreBars(QWidget):
    def __init__(self):
        super().__init__()
        self.values = [0] * len(CPUS)
        self.setMinimumSize(190, 48)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        w, h = self.width() / len(self.values), self.height()
        for i, v in enumerate(self.values):
            p.setBrush(QColor("#0f1116"))
            p.drawRoundedRect(QRectF(i * w + 1, 0, w - 3, h), 3, 3)
            p.setBrush(QColor("#ff5ca8" if v > 85 else theme_manager.accent()))
            p.drawRoundedRect(QRectF(i * w + 1, h - h * v / 100, w - 3, h * v / 100), 3, 3)


class SortItem(QTreeWidgetItem):
    def __lt__(self, other):
        c = self.treeWidget().sortColumn()
        if c in (1, 2, 3):
            return self.data(c, Qt.ItemDataRole.UserRole) < other.data(c, Qt.ItemDataRole.UserRole)
        return self.text(c).lower() < other.text(c).lower()


def button(text, slot, name=None):
    b = QPushButton(text)
    b.clicked.connect(lambda _=False: slot())
    if name:
        b.setObjectName(name)
    return b


class Window(QMainWindow):
    def __init__(self, gov, lock=None):
        super().__init__()
        self.gov, self.lock, self.items, self.rows, self.seen_log = gov, lock, {}, {}, 0
        self.setWindowTitle("KestrelBoost" + (" (administrator)" if is_admin() else ""))
        icon = QIcon(str(BASE / "launcher.ico"))
        self.setWindowIcon(icon)
        self.resize(980, 660)
        root = QWidget()
        layout = QVBoxLayout(root)
        self.setCentralWidget(root)

        cards = QHBoxLayout()
        self.mode, self.ram, self.count = QLabel(), QLabel(), QLabel()
        self.bars = CoreBars()
        for title, widget, stretch in (("Active mode", self.mode, 2), (f"{len(CPUS)} threads", self.bars, 3),
                                       ("Memory", self.ram, 3), ("ProBalance events", self.count, 2)):
            card = QFrame(objectName="card")
            v = QVBoxLayout(card)
            v.addWidget(QLabel(title, objectName="muted"))
            v.addWidget(widget, 1)
            if widget in (self.mode, self.count):
                widget.setObjectName("heroTitle")
            if isinstance(widget, QLabel):
                widget.setWordWrap(True)
            cards.addWidget(card, stretch)
        layout.addLayout(cards)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.process_tab(), "Active Processes")
        self.tabs.addTab(self.games_tab(), "Game Boost Profiles")
        self.tabs.addTab(self.settings_tab(), "ProBalance && RAM Settings")
        layout.addWidget(self.tabs, 1)

        self.tray = QSystemTrayIcon(icon, self)
        menu = QMenu(self)
        menu.addAction("Open KestrelBoost", self.reveal)
        for key in ("enabled", "probalance"):
            menu.addAction(self.checks[key + "_action"])
        menu.addAction("Trim RAM now", self.trim)
        menu.addSeparator()
        menu.addAction("Quit", QApplication.quit)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("KestrelBoost")
        self.tray.activated.connect(
            lambda reason: reason == QSystemTrayIcon.ActivationReason.Trigger and self.reveal())
        self.tray.show()

        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.theme = theme_manager.Theme(self, BASE)

    def reveal(self):
        self.showNormal()
        self.activateWindow()

    def closeEvent(self, event):
        if self.tray.isVisible() and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            self.hide()
            self.tray.showMessage("KestrelBoost", "Still running in the tray. Right-click the icon to quit.")
        else:
            QApplication.quit()

    def set_option(self, key, value):
        with self.gov.lock:
            self.gov.rules[key] = value
            self.gov.save()

    def check(self, key, text):
        box = QCheckBox(text)
        box.setChecked(self.gov.rules[key])
        box.toggled.connect(lambda on: self.set_option(key, on))
        self.checks[key] = box
        return box

    # Processes
    def process_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        self.search = QLineEdit(placeholderText="Search by name or PID", objectName="search")
        self.search.textChanged.connect(self.filter)
        v.addWidget(self.search)
        t = self.tree = QTreeWidget()
        t.setHeaderLabels(["Process", "PID", "CPU %", "RAM MB", "Priority"])
        t.setRootIsDecorated(False)
        t.setSortingEnabled(True)
        t.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        t.setColumnWidth(0, 380)
        t.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        t.customContextMenuRequested.connect(self.process_menu)
        v.addWidget(t)
        return page

    def filter(self):
        q = self.search.text().lower()
        for item in self.items.values():
            item.setHidden(q not in item.text(0).lower() and q not in item.text(1))

    def fill_processes(self, rows):
        names = {int(v): k for k, v in PRIORITIES.items()}
        names[256] = "Realtime"
        self.tree.setSortingEnabled(False)
        self.rows = {r["pid"]: r for r in rows}
        for pid in list(self.items):
            if pid not in self.rows:
                self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(self.items.pop(pid)))
        for pid, r in self.rows.items():
            item = self.items.get(pid)
            if not item:
                item = self.items[pid] = SortItem()
                self.tree.addTopLevelItem(item)
            mb = r["ram"] / 2**20
            priority = names.get(int(r["nice"]), "?") if r["nice"] is not None else "Protected"
            for c, text in enumerate((r["name"], str(pid), f"{r['cpu']:.1f}", f"{mb:,.0f}", priority)):
                item.setText(c, text)
            for c, value in ((1, pid), (2, r["cpu"]), (3, mb)):
                item.setData(c, Qt.ItemDataRole.UserRole, value)
        self.tree.setSortingEnabled(True)
        self.filter()

    def process_menu(self, pos):
        item = self.tree.itemAt(pos)
        r = item and self.rows.get(int(item.text(1)))
        if not r:
            return
        menu = QMenu(self)
        sub = menu.addMenu("Priority")
        for label in PRIORITIES:
            sub.addAction(label, lambda label=label: self.gov.set_rule(r["name"], "priority", label))
        menu.addAction("Core affinity…", lambda: self.affinity(r))
        watch = menu.addAction("Add to game watchlist", lambda: self.add_game(r["exe"]))
        watch.setEnabled(bool(r["exe"]))
        menu.addAction("Exclude from ProBalance", lambda: self.exclude(r["name"]))
        menu.addAction("Forget saved rule", lambda: self.forget(r["name"]))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def affinity(self, r):
        try:
            current = r["p"].cpu_affinity()
        except Exception:
            current = CPUS
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Core affinity: {r['name']}")
        grid = QGridLayout(dialog)
        boxes = []
        for i in CPUS:
            boxes.append(QCheckBox(f"Thread {i}"))
            boxes[i].setChecked(i in current)
            grid.addWidget(boxes[i], i // 4, i % 4)
        ok = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok.accepted.connect(dialog.accept)
        ok.rejected.connect(dialog.reject)
        grid.addWidget(ok, len(CPUS) // 4 + 1, 0, 1, 4)
        if dialog.exec():
            chosen = [i for i in CPUS if boxes[i].isChecked()]
            if chosen:
                self.gov.set_rule(r["name"], "affinity", chosen)

    def exclude(self, name):
        with self.gov.lock:
            if name.lower() not in self.gov.rules["exclude"]:
                self.set_option("exclude", self.gov.rules["exclude"] + [name.lower()])
        self.fill_excluded()

    def forget(self, name):
        with self.gov.lock:
            self.gov.rules["process_rules"].pop(name.lower(), None)
            self.gov.save()
        self.gov.log(f"Removed saved rule for {name}; it keeps its current values until restarted")

    # Games
    def games_tab(self):
        self.checks = {}
        page = QWidget()
        v = QVBoxLayout(page)
        for key, text in (("power_plan", "Use Ultimate or High performance power plan while gaming"),
                          ("io_boost", "Raise game I/O priority (needs administrator)"),
                          ("pin_background", "Pin browsers, Discord and launchers to the last 4 threads"),
                          ("trim_on_game", "Trim RAM when a game starts")):
            v.addWidget(self.check(key, text))
        self.game_list = QListWidget()
        v.addWidget(self.game_list, 1)
        row = QHBoxLayout()
        row.addWidget(button("Add game .exe", self.browse, "primary"))
        row.addWidget(button("Remove selected", self.remove_game, "danger"))
        row.addWidget(button("Reload GameLauncher library", self.reload))
        row.addStretch()
        v.addLayout(row)
        for key, text in (("enabled", "Gaming Mode watching"), ("probalance", "ProBalance")):
            action = self.checks[key + "_action"] = QAction(text, self, checkable=True)
            action.setChecked(self.gov.rules[key])
            action.toggled.connect(lambda on, key=key: self.set_option(key, on))
        self.fill_games()
        self.game_list.itemChanged.connect(self.toggle_game)
        return page

    def fill_games(self):
        self.game_list.blockSignals(True)
        self.game_list.clear()
        off = self.gov.rules["disabled_games"]
        for path, title in sorted(self.gov.games().items(), key=lambda g: g[1].lower()):
            item = QListWidgetItem(title, self.game_list)
            item.setToolTip(path)
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setCheckState(Qt.CheckState.Unchecked if path in off else Qt.CheckState.Checked)
        self.game_list.blockSignals(False)

    def toggle_game(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        off = set(self.gov.rules["disabled_games"]) - {path}
        if item.checkState() == Qt.CheckState.Unchecked:
            off.add(path)
        self.set_option("disabled_games", sorted(off))

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a game", str(Path.home()), "Programs (*.exe)")
        if path:
            self.add_game(path)

    def add_game(self, path):
        path = str(Path(path))
        if Path(path).name.lower() not in ("explorer.exe", "svchost.exe", "dwm.exe", "csrss.exe"):
            if path not in self.gov.rules["custom_games"]:
                self.set_option("custom_games", self.gov.rules["custom_games"] + [path])
            self.fill_games()
            self.gov.log(f"Watching {Path(path).name}")

    def remove_game(self):
        from governor import norm
        item = self.game_list.currentItem()
        if not item:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        keep = [p for p in self.gov.rules["custom_games"] if norm(p) != path]
        if len(keep) == len(self.gov.rules["custom_games"]):
            self.gov.log("Library games can't be removed here; untick them instead")
        self.set_option("custom_games", keep)
        self.fill_games()

    def reload(self):
        with self.gov.lock:
            self.gov.load_library()
        self.fill_games()

    # Settings
    def slider(self, layout, key, text, low, high, step, unit):
        label = QLabel()
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(low // step, high // step)
        s.setValue(self.gov.rules[key] // step)
        show = lambda v: label.setText(f"{text}: {v * step}{unit}")
        show(s.value())
        s.valueChanged.connect(show)
        s.valueChanged.connect(lambda v: self.set_option(key, v * step))
        layout.addWidget(label)
        layout.addWidget(s)

    def settings_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(self.check("enabled", "Gaming Mode watching"))
        v.addWidget(self.check("probalance", "ProBalance"))
        self.slider(v, "threshold", "Restrain background processes above (share of total CPU)", 5, 60, 1, "%")
        v.addWidget(self.check("trim_low", "Auto-trim when available RAM is low"))
        self.slider(v, "trim_low_mb", "Low RAM threshold", 512, 8192, 256, " MB")
        row = QHBoxLayout()
        row.addWidget(button("Trim RAM now", self.trim, "primary"))
        if not is_admin():
            row.addWidget(button("Restart as administrator", self.elevate))
        row.addStretch()
        self.excluded = QLabel(objectName="muted", wordWrap=True)
        row.addWidget(self.excluded)
        row.addWidget(button("Clear exclusions", lambda: (self.set_option("exclude", []), self.fill_excluded())))
        v.addLayout(row)
        self.fill_excluded()
        self.log_view = QPlainTextEdit(readOnly=True)
        self.log_view.setMaximumBlockCount(500)
        v.addWidget(self.log_view, 1)
        return page

    def fill_excluded(self):
        if hasattr(self, "excluded"):
            self.excluded.setText("Excluded: " + (", ".join(self.gov.rules["exclude"]) or "none"))

    def trim(self):
        threading.Thread(target=self.gov.trim, daemon=True).start()

    def elevate(self):
        if self.lock:
            self.lock.unlock()
        frozen = getattr(sys, "frozen", False)
        exe = Path(sys.executable) if frozen else Path(sys.executable).with_name("pythonw.exe")
        params = "--wait" if frozen else f'"{BASE / "main.py"}" --wait'
        result = ctypes.windll.shell32.ShellExecuteW(None, "runas", str(exe), params,
                                                     str(BASE), 1)
        if result > 32:
            QApplication.quit()
        elif self.lock:
            self.lock.tryLock()

    def refresh(self):
        s = self.gov.snapshot
        m, gb = s["memory"], 2**30
        self.mode.setText(s["mode"])
        self.mode.setToolTip(", ".join(s["games"]))
        self.bars.values = s["cores"]
        self.bars.setToolTip("\n".join(f"Thread {i}: {v:.0f}%" for i, v in enumerate(s["cores"])))
        self.bars.update()
        part = lambda v: "n/a" if v is None else f"{v / gb:.1f} GB"
        self.ram.setText(f"In use {part(m['used'])} of {part(m['total'])}\n"
                         f"Standby {part(m['standby'])}\nFree {part(m['free'])}")
        self.count.setText(str(self.gov.events))
        for number, line in list(self.gov.log_lines):
            if number > self.seen_log:
                self.log_view.appendPlainText(line)
                self.seen_log = number
        for key in ("enabled", "probalance"):
            self.checks[key + "_action"].setChecked(self.gov.rules[key])
            self.checks[key].setChecked(self.gov.rules[key])
        if self.isVisible() and not QApplication.activePopupWidget():
            self.fill_processes(s["processes"])
