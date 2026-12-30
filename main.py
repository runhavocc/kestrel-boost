# SPDX-License-Identifier: GPL-3.0-or-later
"""KestrelBoost entry point. --selftest <folder> saves a screenshot of each tab and exits."""
import atexit, signal, sys, tempfile, traceback
from pathlib import Path
from PyQt6.QtCore import QLockFile, QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox
from governor import BASE, Governor
from ui_main import Window


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet((BASE / "styles.qss").read_text("utf-8"))
    test = Path(sys.argv[sys.argv.index("--selftest") + 1]) if "--selftest" in sys.argv else None
    lock = QLockFile(str(Path(tempfile.gettempdir()) / ("kestrelboost-test.lock" if test else "kestrelboost.lock")))
    if not lock.tryLock(15000 if "--wait" in sys.argv else 100):
        QMessageBox.information(None, "KestrelBoost", "KestrelBoost is already running. Check the system tray.")
        return 0
    errors = []

    def on_error(kind, value, tb):
        errors.append(value)
        text = "".join(traceback.format_exception(kind, value, tb))
        if sys.stderr:
            sys.stderr.write(text)
        with open(BASE / "error.log", "a", encoding="utf-8") as f:
            f.write(text)

    sys.excepthook = on_error
    gov = Governor(Path(tempfile.mkdtemp()) / "rules.json") if test else Governor()
    window = Window(gov, lock)
    app.aboutToQuit.connect(gov.stop)
    atexit.register(gov.stop)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    gov.start()
    window.show()
    if test:
        def shoot(i=0):
            if i == 3:
                errors.extend(line for _, line in gov.log_lines if "Engine error" in line)
                print(f"rows={window.tree.topLevelItemCount()} mode={gov.snapshot['mode']} errors={errors}")
                app.quit()
                return
            window.tabs.setCurrentIndex(i)
            QTimer.singleShot(700, lambda: (window.grab().save(str(test / f"tab{i}.png")), shoot(i + 1)))
        QTimer.singleShot(5000, shoot)
    code = app.exec()
    return 1 if errors else code


if __name__ == "__main__":
    sys.exit(main())
