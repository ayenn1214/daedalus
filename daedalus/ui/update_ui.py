"""Updates from the GitHub repo: background check at start, a status-bar button when one is out, the update dialog
(release notes, update now / skip / later), Help ▸ Check for updates…, roll back."""
from __future__ import annotations

import os
import sys

import threading

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressDialog, QPushButton,
    QTextBrowser, QVBoxLayout,
)

from .. import __version__
from .. import updater as U


class _Bridge(QObject):
    done = Signal(object)


def _in_thread(fn, on_done):
    """Run fn on a thread; on_done(result_or_exception) on the UI thread."""
    br = _Bridge()
    br.done.connect(on_done)

    def work():
        try:
            br.done.emit(fn())
        except Exception as e:  # noqa: BLE001
            br.done.emit(e)
    t = threading.Thread(target=work, daemon=True)
    t._bridge = br                                   # keep the bridge alive
    t.start()
    return t


def settings():
    return QSettings("Daedalus", "Daedalus")


RECHECK_MS = 2 * 3600 * 1000          # while Daedalus is open: look again every 2 h …
RECHECK_AGE = 90 * 60                 # … asking GitHub only if the last answer is over 90 min old


def start_auto_check(window):
    """Called once per window at start: quiet background check (at most daily), then again every couple of hours
    while the app stays open; a status-bar button (and a one-line notice) when there's an update."""
    s = settings()
    if not s.value("update/auto", True, type=bool) or os.environ.get("DAEDALUS_SIDE_BY_SIDE") \
            or "--no-update-check" in sys.argv:
        return                                       # a test copy running side by side never updates itself
    window._update_thread = _in_thread(lambda: U.check(s), lambda r: _offer(window, r))
    if getattr(window, "_update_timer", None) is None:
        t = QTimer(window)
        t.setInterval(RECHECK_MS)
        t.timeout.connect(lambda: recheck(window))
        t.start()
        window._update_timer = t


def recheck(window):
    """Periodic check while running (skipped when auto-check was turned off since)."""
    s = settings()
    if not s.value("update/auto", True, type=bool) or getattr(window, "_update_busy", False):
        return
    window._update_busy = True

    def done(res):
        window._update_busy = False
        was = (getattr(window, "_update_info", None) or {}).get("version")
        _offer(window, res)
        if isinstance(res, dict) and res.get("version") != was:          # new while you were working
            try:
                window.statusBar().showMessage(f"Daedalus {res['version']} is out — click “Update” at the bottom right "
                                               "when you're ready", 30000)
            except RuntimeError:
                pass
    window._update_thread = _in_thread(lambda: U.check(s, max_age=RECHECK_AGE), done)


def _offer(window, res):
    if not isinstance(res, dict):
        return
    sb = window.statusBar()
    btn = getattr(window, "_update_btn", None)
    if btn is None:
        btn = QPushButton()
        btn.setFlat(True)
        btn.setCursor(Qt.PointingHandCursor)
        sb.addPermanentWidget(btn)
        window._update_btn = btn
    btn.setText(f"⬆ Update: Daedalus {res['version']}")
    btn.setToolTip("A newer Daedalus is on GitHub — click for what's new")
    window._update_info = res
    if not getattr(btn, "_wired", False):
        btn.clicked.connect(lambda: UpdateDialog(window._update_info, window).exec())
        btn._wired = True
    btn.show()


def check_now(window):
    """Help ▸ Check for updates…"""
    s = settings()
    QApplication.setOverrideCursor(Qt.WaitCursor)

    def done(res):
        QApplication.restoreOverrideCursor()
        if isinstance(res, Exception):
            return QMessageBox.warning(window, "Updates", str(res))
        if res:
            _offer(window, res)
            return UpdateDialog(res, window).exec()
        cur = U.current()
        msg = f"You have the latest Daedalus ({__version__}" + (f", {cur['commit'][:7]}" if cur["commit"] else "") + ")."
        box = QMessageBox(QMessageBox.Information, "Updates", msg, QMessageBox.Ok, window)
        backs = U.rollback_folders()
        if backs:
            rb = box.addButton(f"Roll back to {backs[0].name.removeprefix('backup-')}…", QMessageBox.ActionRole)
        box.exec()
        if backs and box.clickedButton() is rb:
            _rollback(window, backs[0])
    window._update_thread = _in_thread(lambda: U.check(s, force=True), done)


def _rollback(window, folder):
    if QMessageBox.question(window, "Roll back", f"Put back the files the last update replaced "
                            f"({folder.name.removeprefix('backup-')})? Daedalus restarts.") != QMessageBox.Yes:
        return
    from . import restart as RS
    if not RS.close_all(window):
        return QMessageBox.information(window, "Roll back", "Roll back cancelled — Daedalus is still open.")
    U.rollback(folder, relaunch_args=RS.launch_args())
    RS.hard_quit()


class _NotesBridge(QObject):
    done = Signal(object)


class UpdateDialog(QDialog):
    def _load_all_notes(self):
        """Every version's notes between this one and the update (fetched in the background)."""
        self._nb = _NotesBridge(self)
        self._nb.done.connect(self._show_all_notes)
        info, cur = dict(self.info), __version__
        repo = self.s.value("update/repo") or U.DEFAULT_REPO
        token = self.s.value("update/token") or None

        def work():
            try:
                res = U.notes_between(info, cur, repo, token)
            except Exception:  # noqa: BLE001
                res = None
            try:
                self._nb.done.emit(res)
            except RuntimeError:                     # dialog already closed
                pass
        threading.Thread(target=work, daemon=True).start()

    def _show_all_notes(self, res):
        if not res or not res.get("markdown"):
            if not self.info.get("notes"):
                self.notes.setMarkdown("_No release notes._")
            return
        n = len(res["versions"])
        self.notes_head.setText(f"<b>What's new since {__version__}</b> — {n} update{'s' if n != 1 else ''}"
                                + (f" ({res['versions'][-1]} → {res['versions'][0]})" if n > 1 else ""))
        self.notes.setMarkdown(res["markdown"])

    def __init__(self, info: dict, parent=None):
        super().__init__(parent)
        self.info = info
        self.s = settings()
        self.setWindowTitle("Daedalus update")
        self.resize(640, 620)
        v = QVBoxLayout(self)
        cur = U.current()
        head = QLabel(f"<b>Daedalus {info['version']}</b> is available — you have {__version__}"
                      + (f" ({cur['commit'][:7]})" if cur["commit"] else "") + ".")
        v.addWidget(head)
        self.desktop_only = cur["git_dir"] and not cur["git"]
        how = QLabel("This copy is a git checkout: updating runs git pull." if cur["git"] else
                     "This copy is managed by GitHub Desktop: open it there and click Fetch origin ▸ Pull origin, "
                     "then restart Daedalus." if self.desktop_only else
                     "Daedalus downloads the update, closes, swaps the files in (your settings, data and Python "
                     "environment stay), installs any new packages and restarts. The replaced files are kept so "
                     "you can roll back.")
        how.setWordWrap(True)
        how.setObjectName("muted")
        v.addWidget(how)
        self.notes_head = QLabel(f"<b>What's new since {__version__}</b>")
        v.addWidget(self.notes_head)
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(info.get("notes") or "_Loading what's new…_")
        v.addWidget(notes, 1)
        self.notes = notes
        self._load_all_notes()
        if info.get("url"):
            link = QLabel(f'<a href="{info["url"]}">See it on GitHub</a>')
            link.setOpenExternalLinks(True)
            v.addWidget(link)
        row = QHBoxLayout()
        row.addWidget(QLabel("Channel"))
        self.channel = QComboBox()
        for k_, lab_ in U.CHANNELS.items():
            self.channel.addItem(lab_, k_)
        self.channel.setCurrentIndex(max(0, self.channel.findData(self.s.value("update/channel") or "releases")))
        self.channel.activated.connect(lambda _i: self.s.setValue("update/channel", self.channel.currentData()))
        row.addWidget(self.channel)
        self.auto = QCheckBox("Check at start")
        self.auto.setChecked(self.s.value("update/auto", True, type=bool))
        self.auto.toggled.connect(lambda on: self.s.setValue("update/auto", on))
        row.addWidget(self.auto)
        row.addStretch(1)
        v.addLayout(row)
        b = QHBoxLayout()
        go = QPushButton("Update now")
        go.setDefault(True)
        go.clicked.connect(self.update_now)
        go.setEnabled(not self.desktop_only)
        skip = QPushButton("Skip this version")
        skip.clicked.connect(lambda: (self.s.setValue("update/skip", info["version"]), self._hide_btn(),
                                      self.reject()))
        later = QPushButton("Later")
        later.clicked.connect(self.reject)
        for w in (go, skip, later):
            b.addWidget(w)
        v.addLayout(b)

    def _hide_btn(self):
        btn = getattr(self.parent(), "_update_btn", None)
        if btn is not None:
            btn.hide()

    def update_now(self):
        cur = U.current()
        win = self.parent()
        token = self.s.value("update/token") or None
        prog = QProgressDialog("Updating Daedalus…", None, 0, 0, self)
        prog.setWindowModality(Qt.WindowModal)
        prog.show()

        if not cur["git"] and not U.writable():         # all-users install: the installer updates it (admin)
            def got(res):
                prog.close()
                if isinstance(res, Exception):
                    return QMessageBox.warning(self, "Update", f"{res}\n\nThis copy is installed for all users, so "
                                               "updates come as a new installer (it asks for administrator rights).")
                self.accept()
                U.run_setup(res)
                win.close()
            self._t = _in_thread(lambda: U.download_setup(self.info, token), got)
            return

        if cur["git"]:
            def done(res):
                prog.close()
                if isinstance(res, Exception):
                    return QMessageBox.warning(self, "Update", str(res))
                self.accept()
                if QMessageBox.question(win, "Update", f"Updated to {self.info['version']}. Restart Daedalus now?") \
                        == QMessageBox.Yes:
                    from . import restart as RS
                    if not RS.restart(win):
                        QMessageBox.information(win, "Update", "Restart cancelled — the update is installed and "
                                                               "takes effect the next time Daedalus starts.")
            self._t = _in_thread(lambda: U.git_update(self.info), done)
            return

        def done(res):
            prog.close()
            if isinstance(res, Exception):
                return QMessageBox.warning(self, "Update", str(res))
            self.accept()
            from . import restart as RS
            if not RS.close_all(win):                # e.g. Cancel on "save changes?": don't swap files under it
                return QMessageBox.information(win, "Update", "Update postponed — Daedalus is still open. Choose "
                                                             "Update now again when you're ready.")
            U.launch_helper(res, self.info, relaunch_args=RS.launch_args())
            RS.hard_quit()
        self._t = _in_thread(lambda: U.download(self.info, token), done)


# ------------------------------------------------------------------ channels and test versions
def set_channel(window, channel: str):
    """Help ▸ Update channel: remember it and look for that channel's newest version now."""
    s = settings()
    if (s.value("update/channel") or "releases") == channel:
        return
    s.setValue("update/channel", channel)
    s.setValue("update/last_check", 0)
    s.setValue("update/available", "")
    msg = {"releases": "Stable releases from now on.",
           "beta": "Beta from now on: test builds, a step ahead of the releases.",
           "main": "Development from now on: every commit, may be unfinished."}.get(channel, channel)
    try:
        window.statusBar().showMessage(f"Update channel: {U.CHANNELS.get(channel, channel)} — {msg}", 8000)
    except Exception:  # noqa: BLE001
        pass
    check_now(window)


class SideBySideDialog(QDialog):
    """Run a test version (beta or development) next to this one, without changing this install."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Try a test version side by side")
        self.resize(560, 300)
        v = QVBoxLayout(self)
        intro = QLabel("Downloads a test version into its own folder and starts it next to this one. This install "
                       "isn't changed — close the test copy to go back. It uses the same Python packages, your "
                       "settings and your data, so save your work in this copy first.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        row = QHBoxLayout()
        row.addWidget(QLabel("Version"))
        self.channel = QComboBox()
        self.channel.addItem(U.CHANNELS["beta"], "beta")
        self.channel.addItem(U.CHANNELS["main"], "main")
        self.channel.currentIndexChanged.connect(lambda *_: self._state())
        row.addWidget(self.channel, 1)
        v.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status, 1)
        b = QHBoxLayout()
        self.fetch = QPushButton("Download newest and start")
        self.fetch.setDefault(True)
        self.fetch.clicked.connect(self.download_and_start)
        self.start = QPushButton("Start the copy I have")
        self.start.clicked.connect(self.start_existing)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        for w in (self.fetch, self.start, close):
            b.addWidget(w)
        v.addLayout(b)
        self._state()

    def chan(self) -> str:
        return self.channel.currentData()

    def _state(self):
        have = U.side_by_side_installed(self.chan())
        self.start.setEnabled(bool(have))
        self.status.setText(f"You have {self.channel.currentText()} {have['version']} side by side "
                            f"({have['folder']})." if have else f"No {self.channel.currentText()} copy yet.")

    def download_and_start(self):
        s = settings()
        repo = s.value("update/repo") or U.DEFAULT_REPO
        token = s.value("update/token") or None
        ch = self.chan()
        prog = QProgressDialog(f"Downloading {U.CHANNELS[ch]}…", None, 0, 0, self)
        prog.setWindowModality(Qt.WindowModal)
        prog.show()

        def work():
            info = U.latest(repo, ch, token)
            return info, U.side_by_side(info, token)

        def done(res):
            prog.close()
            if isinstance(res, Exception):
                self.status.setText(f"Couldn't get it: {res}")
                return
            info, folder = res
            self._state()
            self._launch(folder, info["version"])
        self._t = _in_thread(work, done)

    def start_existing(self):
        have = U.side_by_side_installed(self.chan())
        if have:
            self._launch(have["folder"], have["version"])

    def _launch(self, folder, version):
        try:
            U.launch_side_by_side(folder)
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"Couldn't start it: {e}")
            return
        self.status.setText(f"Started {self.channel.currentText()} {version} — it opens in its own window "
                            "(the title says it's a test copy).")


def side_by_side_dialog(window):
    SideBySideDialog(window).exec()
