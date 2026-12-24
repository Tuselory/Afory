
# Made by Tuseloryy
# Python 3.12.0
# 2026.8.0-beta-1

import os
import sys
import json
import getpass
import subprocess
import platform
import webbrowser
import random
import yt_dlp
import shutil
import traceback
import datetime
import cookiechecker
import sounddevice as sd
from pynput import keyboard
from mutagen.mp3 import MP3
from pygame import mixer
from multiprocessing import Process, Queue, freeze_support
from PyQt5 import QtCore, QtGui, QtWidgets

yt_dlp.YoutubeDL({'quiet': True}).cache.remove()

def resource_path(filename):
    if getattr(sys, 'frozen', False):
        base_path = os.path.dirname(sys.executable)
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))

    return os.path.join(base_path, filename)

script_version = "2026.8.0-beta-1"

def qt_message_handler(mode, context, message):
    if mode == QtCore.QtDebugMsg:
        prefix = "[DEBUG]"
    elif mode == QtCore.QtWarningMsg:
        prefix = "[WARNING]"
    elif mode == QtCore.QtCriticalMsg:
        prefix = "[CRITICAL]"
    elif mode == QtCore.QtFatalMsg:
        prefix = "[FATAL]"
    else:
        prefix = "[INFO]"

    sys.stderr.write(f"{prefix} {message}\n")

QtCore.qInstallMessageHandler(qt_message_handler)

def crash_handler(exc_type, exc_value, exc_traceback):
    n = f"Crashlog-{datetime.datetime.now().strftime('%Y-%m-%d-%H.%M.%S')}"

    crash = f"""
----Crashlog----

Crash time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
Message:

{''.join(traceback.format_exception(exc_type, exc_value, exc_traceback))}
"""
    with open(os.path.expanduser(f"~/Afory/crashlogs/{n}.txt"), "w", encoding="utf-8") as f:
        f.write(crash)
        sys.exit(1)

# sys.excepthook = crash_handler

if platform.system().strip() == "Darwin":
    import Quartz
    keyboard.Listener._EVENTS = (
        Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown)
        | Quartz.CGEventMaskBit(Quartz.kCGEventKeyUp)
        | Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged))

def ytdlp_download_process(url, ydl_opts, result_queue, log_queue):
    RELOAD_ERROR_MARKERS = ("page needs to be reloaded", "unplayable")
    PLAYER_CLIENT_FALLBACKS = [None, "tv_embedded,web_safari", "android,web"]

    try:
        def hook(d):
            if d.get("status") == "downloading":
                downloaded = d.get("_percent_str", "0%").strip()
                log_queue.put(("progress", downloaded))

        last_error = None

        for attempt, client_override in enumerate(PLAYER_CLIENT_FALLBACKS, start=1):
            opts = dict(ydl_opts)
            opts["progress_hooks"] = [hook]

            if client_override:
                extractor_args = dict(opts.get("extractor_args", {}))
                youtube_args = dict(extractor_args.get("youtube", {}))
                youtube_args["player_client"] = client_override.split(",")
                extractor_args["youtube"] = youtube_args
                opts["extractor_args"] = extractor_args

            try:
                print(opts)
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                    file_path = ydl.prepare_filename(info)
                    final_path = os.path.splitext(file_path)[0] + ".mp3"

                result_queue.put(("success", final_path, url))
                return
            except Exception as e:
                last_error = e
                msg = str(e).lower()
                if any(marker in msg for marker in RELOAD_ERROR_MARKERS):
                    log_queue.put(("progress", f"retry {attempt}/{len(PLAYER_CLIENT_FALLBACKS)}"))
                    continue
                break

        result_queue.put(("error", str(last_error)))

    except Exception as e:
        result_queue.put(("error", str(e)))
    finally:
        log_queue.put(("done", None))

def cookiefile_generation_process(result_queue, output_path):
    try:
        path = cookiechecker.generate_cookiefile(output_path)
        result_queue.put(("success", path))
    except Exception as e:
        result_queue.put(("error", str(e)))

class ConsoleRedirect(QtCore.QObject):
    text_written = QtCore.pyqtSignal(str)

    def __init__(self, original_stream):
        super().__init__()
        self.original_stream = original_stream if (original_stream and hasattr(original_stream, 'write')) else None

    def write(self, text):
        if self.original_stream:
            try:
                self.original_stream.write(text)
                self.original_stream.flush()
            except Exception:
                pass

        try:
            self.text_written.emit(text)
        except Exception:
            pass

    def flush(self):
        if self.original_stream and hasattr(self.original_stream, 'flush'):
            try:
                self.original_stream.flush()
            except Exception:
                pass

    def fileno(self):
        if self.original_stream and hasattr(self.original_stream, 'fileno'):
            try:
                return self.original_stream.fileno()
            except Exception:
                pass
        return -1

    def isatty(self):
        if self.original_stream and hasattr(self.original_stream, 'isatty'):
            try:
                return self.original_stream.isatty()
            except Exception:
                pass
        return False

    def writable(self):
        return True

    @property
    def encoding(self):
        if self.original_stream and hasattr(self.original_stream, 'encoding'):
            return self.original_stream.encoding
        return 'utf-8'

class QuietLogger:
    def debug(self, msg): pass

    def warning(self, msg): pass

    def error(self, msg): pass

class YTDLPWorker(QtCore.QObject):
    progress = QtCore.pyqtSignal(int)
    finished = QtCore.pyqtSignal(str, str)
    error = QtCore.pyqtSignal(str)
    log = QtCore.pyqtSignal(str)

    def __init__(self, url, ydl_opts, downloading_t):
        super().__init__()
        self.url = url
        self.ydl_opts = ydl_opts
        self.download_t = downloading_t
        self.process = None
        self.result_queue = Queue()
        self.log_queue = Queue()
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.check_queue)

    def run(self):
        self.process = Process(
            target=ytdlp_download_process,
            args=(self.url, self.ydl_opts, self.result_queue, self.log_queue)
        )
        self.process.start()
        self.timer.start(100)

    def check_queue(self):
        try:
            while not self.log_queue.empty():
                msg_type, data = self.log_queue.get_nowait()
                print(msg_type, data)
                if msg_type == "progress":
                    self.log.emit(f"{data}")
                elif msg_type == "done":
                    pass

            if not self.result_queue.empty():
                result = self.result_queue.get_nowait()

                if result[0] == "success":
                    final_path, url = result[1], result[2]
                    self.finished.emit(final_path, url)
                elif result[0] == "error":
                    error_msg = result[1]
                    self.error.emit(error_msg)
                self.stop()

        except Exception as e:
            self.error.emit(str(e))
            self.stop()

    def stop(self):
        self.timer.stop()
        if self.process and self.process.is_alive():
            self.process.terminate()
            self.process.join(timeout=5)
            if self.process.is_alive():
                self.process.kill()

class CookieFileWorker(QtCore.QObject):
    finished = QtCore.pyqtSignal(object)
    error = QtCore.pyqtSignal(str)

    def __init__(self, output_path):
        super().__init__()
        self.output_path = output_path
        self.process = None
        self.result_queue = Queue()
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.check_queue)

    def run(self):
        self.process = Process(target=cookiefile_generation_process, args=(self.result_queue, self.output_path))
        self.process.start()
        self.timer.start(100)

    def check_queue(self):
        try:
            if not self.result_queue.empty():
                status, data = self.result_queue.get_nowait()

                if status == "success":
                    self.finished.emit(data)
                else:
                    self.error.emit(data)

                self.stop()
        except Exception as e:
            self.error.emit(str(e))
            self.stop()

    def stop(self):
        self.timer.stop()
        if self.process and self.process.is_alive():
            self.process.terminate()
            self.process.join(timeout=5)
            if self.process.is_alive():
                self.process.kill()

class DownloadManager(QtCore.QObject):
    queue_changed = QtCore.pyqtSignal()
    active_changed = QtCore.pyqtSignal(str)

    def __init__(self, max_threads=2):
        super().__init__()
        self.queue = []
        self.active_threads = []
        self.max_threads = max_threads

    def add(self, url, ydl_opts, downloading_t, callbacks):
        task = {
            "url": url,
            "opts": ydl_opts,
            "downloading_t": downloading_t,
            "callbacks": callbacks
        }

        self.queue.append(task)
        self.queue_changed.emit()
        self._try_start_next()

    def _try_start_next(self):
        if len(self.active_threads) >= self.max_threads:
            return

        if not self.queue:
            return

        task = self.queue.pop(0)

        thread = QtCore.QThread()
        worker = YTDLPWorker(task["url"], task["opts"], task["downloading_t"])
        worker.moveToThread(thread)

        thread.started.connect(worker.run)

        worker.finished.connect(task["callbacks"]["finished"])
        worker.error.connect(task["callbacks"]["error"])
        worker.log.connect(task["callbacks"]["log"])

        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)

        thread.finished.connect(lambda: self._on_thread_finished(thread, worker))

        self.active_threads.append(thread)

        thread.start()

    def _on_thread_finished(self, thread, worker):
        if thread in self.active_threads:
            self.active_threads.remove(thread)

        worker.deleteLater()
        thread.deleteLater()

        self._try_start_next()

    def clear(self):
        self.queue.clear()

class PlPopup(QtWidgets.QFrame):
    def __init__(self, font, repeat_pl_t, dont_repeat_pl_t, rename_t, pl_name):
        super().__init__()

        self.font = font
        self.repeat_pl_t = repeat_pl_t
        self.dont_repeat_pl_t = dont_repeat_pl_t
        self.rename_t = rename_t
        self.pl_name = pl_name

        self.setWindowFlags(
            QtCore.Qt.Popup |
            QtCore.Qt.FramelessWindowHint
        )

        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        container = QtWidgets.QFrame()

        container.setStyleSheet("""
        QFrame {
            background: #292934;
            border-radius: 10px;
        }

        QPushButton {
            border: none;
            color: white;
            font-size: 12px;
            text-align: left;
            padding: 8px;
            background: transparent;
        }

        QPushButton:hover {
            background: #3a3a48;
            border-radius: 5px;
        }
        """)

        print(window.pl_repeat)

        inner = QtWidgets.QVBoxLayout(container)
        btn = QtWidgets.QPushButton(self.repeat_pl_t if not window.pl_repeat else dont_repeat_pl_t)
        btn.setFont(self.font)
        btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        btn.clicked.connect(
            lambda checked, t=repeat_pl_t, t2=dont_repeat_pl_t: self.funcs(t) if not window.pl_repeat else self.funcs(
                t2))
        inner.addWidget(btn)

        if pl_name != "All":
            btn2 = QtWidgets.QPushButton(self.rename_t)
            btn2.setFont(self.font)
            btn2.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
            btn2.clicked.connect(lambda checked, t=rename_t: self.funcs(t))
            inner.addWidget(btn2)

        layout.addWidget(container)

    def funcs(self, t):
        if t == self.repeat_pl_t:
            window.start_repeat_playlist()
            self.destroy()
        elif t == self.dont_repeat_pl_t:
            window.stop_repeat_playlist()
            self.destroy()
        elif t == self.rename_t:
            window.rename_playlist_dialog(self.pl_name)
            self.destroy()

class DeletePopup(QtWidgets.QFrame):
    def __init__(self, font, delete_from_playlist_t, delete_from_drive_t, del_path):
        super().__init__()

        self.font = font
        self.delete_from_playlist_t = delete_from_playlist_t
        self.delete_from_drive_t = delete_from_drive_t
        self.del_path = del_path

        self.setWindowFlags(
            QtCore.Qt.Popup |
            QtCore.Qt.FramelessWindowHint
        )

        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        container = QtWidgets.QFrame()

        container.setStyleSheet("""
        QFrame {
            background: #292934;
            border-radius: 10px;
        }

        QPushButton {
            border: none;
            color: white;
            font-size: 12px;
            text-align: left;
            padding: 8px;
            background: transparent;
        }

        QPushButton:hover {
            background: #3a3a48;
            border-radius: 5px;
        }
        """)

        inner = QtWidgets.QVBoxLayout(container)

        for text in [
            self.delete_from_playlist_t,
            self.delete_from_drive_t
        ]:
            btn = QtWidgets.QPushButton(text)
            btn.setFont(self.font)
            btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
            btn.clicked.connect(lambda checked, t=text: self.funcs(t))
            inner.addWidget(btn)

        layout.addWidget(container)

    def funcs(self, t):
        if t == self.delete_from_playlist_t:
            print("del_playlist")
            window.delete_from_playlist(self.del_path)
        elif t == self.delete_from_drive_t:
            print("del_drive")
            window.delete_current_track(self.del_path)

class SeekSlider(QtWidgets.QSlider):
    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.track_length_ms = 0
        self.setMouseTracking(True)

    def format_time(self, seconds):
        minutes = int(seconds) // 60
        seconds = int(seconds) % 60
        return f"{minutes:02d}:{seconds:02d}"

    def get_hover_time(self, x):
        ratio = x / max(1, self.width())
        value = ratio * self.track_length_ms
        return value / 1000

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            val = QtWidgets.QStyle.sliderValueFromPosition(
                self.minimum(),
                self.maximum(),
                event.x(),
                self.width()
            )

            self.setValue(val)
            self.sliderMoved.emit(val)
            self.setSliderDown(True)
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        hover_seconds = self.get_hover_time(event.x())
        text = self.format_time(hover_seconds)
        QtWidgets.QToolTip.showText(
            event.globalPos(),
            text,
            self
        )

        if self.isSliderDown() and event.buttons() & QtCore.Qt.LeftButton:
            val = QtWidgets.QStyle.sliderValueFromPosition(
                self.minimum(),
                self.maximum(),
                event.x(),
                self.width()
            )

            self.setValue(val)
            self.sliderMoved.emit(val)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.setSliderDown(False)
            self.sliderReleased.emit()
            return
        super().mouseReleaseEvent(event)

class InfoWindow(QtWidgets.QDialog):
    def __init__(self, url, track_url_t, source_url_t, open_in_browser_t, copy_t, copy_callback, font, parent=None):
        super().__init__(parent)

        self.url = url
        self.copy_callback = copy_callback

        self.setWindowTitle(track_url_t)
        self.setFixedSize(450, 180)
        self.setWindowFlags(self.windowFlags() | QtCore.Qt.WindowStaysOnTopHint)
        self.setWindowModality(QtCore.Qt.ApplicationModal)

        layout = QtWidgets.QVBoxLayout(self)
        label = QtWidgets.QLabel(source_url_t)
        label.setFont(font)
        label.setAlignment(QtCore.Qt.AlignCenter)
        layout.addWidget(label)

        self.url_entry = QtWidgets.QLineEdit()
        self.url_entry.setText(url)
        self.url_entry.setReadOnly(True)
        self.url_entry.setFixedWidth(380)
        self.url_entry.setFont(font)
        layout.addWidget(self.url_entry, alignment=QtCore.Qt.AlignCenter)

        btn_frame = QtWidgets.QWidget()
        btn_layout = QtWidgets.QHBoxLayout(btn_frame)
        btn_layout.setContentsMargins(0, 0, 0, 0)

        open_btn = QtWidgets.QPushButton(open_in_browser_t)
        open_btn.setFixedWidth(150)
        open_btn.clicked.connect(lambda: webbrowser.open(url))
        open_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        open_btn.setFont(font)

        copy_btn = QtWidgets.QPushButton(copy_t)
        copy_btn.setFixedWidth(100)
        copy_btn.setStyleSheet("QPushButton {\n"
                               "   background-color: #7d7d7d;\n"
                               "   color: white;\n"
                               "}"
                               "QPushButton:hover {\n"
                               "   background-color: #595959\n"
                               "}")
        copy_btn.clicked.connect(self.copy_link)
        copy_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        copy_btn.setFont(font)

        btn_layout.addWidget(open_btn)
        btn_layout.addWidget(copy_btn)

        layout.addWidget(btn_frame, alignment=QtCore.Qt.AlignCenter)

        self.setStyleSheet("""
            QDialog {
                background-color: #1d1f28;
                color: white;
            }
            QLabel {
                color: white;
            }
            QLineEdit {
                background-color: #2b2f45;
                color: white;
                border-radius: 6px;
                padding: 6px;
            }
            QPushButton {
                background-color: #32323c;
                color: white;
                border-radius: 6px;
                padding: 6px;
            }
            QPushButton:hover {
                background-color: #444452;
            }
        """)

    def copy_link(self):
        self.copy_callback(self.url)

class DragButton(QtWidgets.QPushButton):
    def __init__(self, path, parent_window, row=None):
        super().__init__()
        self.path = path
        self.parent_window = parent_window
        self.row = row
        self.drag_start_position = QtCore.QPoint()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.drag_start_position = event.pos()

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not (event.buttons() & QtCore.Qt.LeftButton):
            return

        if (
                event.pos() - self.drag_start_position
        ).manhattanLength() < QtWidgets.QApplication.startDragDistance():
            return

        drag = QtGui.QDrag(self)

        mime_data = QtCore.QMimeData()
        mime_data.setText(self.path)

        drag.setMimeData(mime_data)

        row = self.row

        opacity_effect = None
        if row is not None:
            pixmap = row.grab()

            ghost = QtGui.QPixmap(pixmap.size())
            ghost.fill(QtCore.Qt.transparent)

            painter = QtGui.QPainter(ghost)
            painter.setOpacity(0.85)
            painter.drawPixmap(0, 0, pixmap)
            painter.end()

            drag.setPixmap(ghost)
            drag.setHotSpot(event.pos() + self.pos())
            opacity_effect = QtWidgets.QGraphicsOpacityEffect(row)
            row.setGraphicsEffect(opacity_effect)
            opacity_effect.setOpacity(0.35)
            row.raise_()

        if self.parent_window is not None:
            self.parent_window._dragging_path = self.path

        drag.exec_(QtCore.Qt.MoveAction)

        if self.parent_window is not None:
            self.parent_window._dragging_path = None

        if row is not None:
            try:
                row.setGraphicsEffect(None)
            except RuntimeError:
                pass

class TrackFr(QtWidgets.QFrame):
    def enterEvent(self, event):
        print("true")
        super().enterEvent(event)

    def leaveEvent(self, event):
        print("false")
        super().leaveEvent(event)

class MacButton(QtWidgets.QToolButton):
    def __init__(self, btn_type, icon_path=None, parent=None):
        super().__init__(parent)

        self.icon_path = icon_path
        self.btn_type = btn_type

        self.setFixedSize(12, 12)
        self.setIconSize(QtCore.QSize(9, 9))

        self.setIcon(QtGui.QIcon(icon_path))

        self.update_style()

    def update_style(self):
        self.setStyleSheet(f"""
            QToolButton {{
                background-color: #777777;
                border: none;
                border-radius: 6px;
            }}

            QToolButton:hover {{
                background-color: #777777;
            }}

            QToolButton:pressed {{
                background-color: #777777;
            }}
        """)

    def enterEvent(self, event):
        if self.btn_type == "close":
            color = "red"
        else:
            color = "yellow"
        self.setStyleSheet(f"""
            QToolButton {{
                background-color: {color};
                border: none;
                border-radius: 6px;
            }}

            QToolButton:hover {{
                background-color: {color};
            }}

            QToolButton:pressed {{
                background-color: {color};
            }}
        """)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setStyleSheet(f"""
            QToolButton {{
                background-color: #777777;
                border: none;
                border-radius: 6px;
            }}

            QToolButton:hover {{
                background-color: #777777;
            }}

            QToolButton:pressed {{
                background-color: #777777;
            }}
        """)
        super().leaveEvent(event)

class TitleBar(QtWidgets.QWidget):
    def __init__(self, parent):
        super().__init__(parent)

        self.parent_window = parent
        self.drag_position = None

        self.setFixedHeight(42)

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 12)
        layout.setSpacing(8)

        self.close_button = MacButton(
            "close",
            resource_path("assets/icons/close-black.png")
        )
        self.close_button.clicked.connect(self.parent_window.on_close)

        self.minimize_button = MacButton(
            "minimize",
            resource_path("assets/icons/minimize-black.png")
        )
        self.minimize_button.clicked.connect(
            self.parent_window.showMinimized
        )

        layout.addWidget(self.close_button)
        layout.addWidget(self.minimize_button)

        layout.addStretch()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.drag_position = (
                    event.globalPos() -
                    self.parent_window.frameGeometry().topLeft()
            )

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (
                event.buttons() == QtCore.Qt.LeftButton
                and self.drag_position is not None
        ):
            self.parent_window.move(
                event.globalPos() - self.drag_position
            )

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.drag_position = None
        super().mouseReleaseEvent(event)

class MainWindow(QtWidgets.QMainWindow):
    next_signal = QtCore.pyqtSignal()
    previous_signal = QtCore.pyqtSignal()
    play_pause_signal = QtCore.pyqtSignal()
    volume_up_signal = QtCore.pyqtSignal()
    volume_down_signal = QtCore.pyqtSignal()
    rtd_signal = QtCore.pyqtSignal()

    def __init__(self):
        super().__init__()

        self.cookiefile_path = None
        self.cookiefile_ready = False
        self.cookiefile_worker = None
        self.pending_download_url = None
        QtCore.QTimer.singleShot(300, self.start_cookiefile_generation)

        if build_os == "Darwin":
            self.save_file = f"/Users/{username}/Afory/playlists_data.json"
            self.settings_file = f"/Users/{username}/Afory/settings_data.json"
            self.link_file = f"/Users/{username}/Afory/links_data.json"
            self.colors_file = f"/Users/{username}/Afory/colors.json"
            self.icons_file = f"/Users/{username}/Afory/icons_data.json"
        else:
            self.save_file = f"C:/Users/{username}/Afory/playlists_data.json"
            self.settings_file = f"C:/Users/{username}/Afory/settings_data.json"
            self.link_file = f"C:/Users/{username}/Afory/links_data.json"
            self.colors_file = f"C:/Users/{username}/Afory/colors.json"
            self.icons_file = f"C:/Users/{username}/Afory/icons_data.json"

        self.next_signal.connect(self.set_next)
        self.previous_signal.connect(self.set_previous)
        self.play_pause_signal.connect(self.toggle_play_pause)
        self.volume_up_signal.connect(
            lambda: self.adjust_volume_step(0.1)
        )
        self.volume_down_signal.connect(
            lambda: self.adjust_volume_step(-0.1)
        )
        self.rtd_signal.connect(self.refresh_tracks_display)

        self.save_folder = self.load_save_folder()

        hotkeys = keyboard.GlobalHotKeys({
            '<alt>+<space>': self.play_pause_signal.emit,
            '<alt>+<right>': self.next_signal.emit,
            '<alt>+<left>': self.previous_signal.emit,
            '<alt>+<up>': self.volume_up_signal.emit,
            '<alt>+<down>': self.volume_down_signal.emit,
        })

        hotkeys.start()

        self.stdout_redirect = ConsoleRedirect(sys.stdout)
        self.stderr_redirect = ConsoleRedirect(sys.stderr)
        self.stdin_redirect = ConsoleRedirect(sys.stdin)
        self.stdout_redirect.text_written.connect(self.append_console)
        self.stderr_redirect.text_written.connect(self.append_console_error)
        self.stdin_redirect.text_written.connect(self.append_console_in)
        sys.stdout = self.stdout_redirect
        sys.stderr = self.stderr_redirect

        self.links = self.load_links()
        self.playlists = self.load_data()
        self.settings = self.load_settings()
        self.colors = self.load_colors()
        self.icons = self.load_icons()
        self.download_manager = DownloadManager(max_threads=1)
        self.console_buffer = []
        self.current_playlist_name = "All"
        self.current_track_path = None
        self.current_track_name = None
        self.length = 1
        self.console = None
        self.current_music_num = 0
        self.current_view_length = 0
        self.loop = False
        self.pl_repeat = False
        self.is_played = False
        self.is_stopped = True
        self.is_repeat = False
        self.is_paused = False
        self.is_shuffle = False
        self.current_playlist = None
        self.setObjectName("Mainwindow")
        self.text_color = self.colors.get("text_color")
        self.output_device = self.settings.get("output_device", None)

        if self.output_device is not None:
            os.environ["SDL_AUDIO_DEVICE_NAME"] = str(self.output_device)

        try:
            mixer.init()
        except:
            found = False
            devices = sd.query_devices()
            names = []

            for i, device in enumerate(devices):
                if device["max_output_channels"] > 0:
                    names.append(device["name"])

            for d in names:
                os.environ["SDL_AUDIO_DEVICE_NAME"] = d
                try:
                    mixer.init()
                    found = True
                    break
                except:
                    continue

            if not found:
                QtWidgets.QMessageBox.critical(self, "", "Fatal error:\nProgram did not found any output devices on your device.\nApplication will be closed.")
                sys.exit(0)

        print(self.save_folder)

        self.main_font = QtGui.QFont()
        self.main_font.setFamily("Comic Sans MS")
        self.main_font.setPointSize(int(self.settings.get("font_size", 12)))

        if self.settings.get("font"):
            self.main_font.setFamily(self.settings.get("font", "Comic Sans MS"))

        self.setWindowIcon(QtGui.QIcon(resource_path("assets/icon.ico")))

        self.setFixedSize(825, 575)
        mixer.music.set_volume(self.settings.get("volume", 0.7))

        self.space_shortcut = QtWidgets.QShortcut(QtGui.QKeySequence("Space"), self)
        self.space_shortcut.activated.connect(self.toggle_play_pause)

        self.left_shortcut = QtWidgets.QShortcut(QtGui.QKeySequence("Left"), self)
        self.left_shortcut.activated.connect(self.set_previous)

        self.right_shortcut = QtWidgets.QShortcut(QtGui.QKeySequence("Right"), self)
        self.right_shortcut.activated.connect(self.set_next)

        # These prints for testing stdout, skip them.

        print("pygame 2.6.1 (SDL 2.28.4, Python 3.12.0)")
        print("Hello from the pygame community. https://www.pygame.org/contribute.html")

        self.playlists_t = "Playlists"
        self.new_playlist = "New Playlist"
        self.del_playlist = "Delete playlist"
        self.select_playlist_t = "Select playlist"
        self.add_mp3 = "Add MP3"
        self.download_from_YT = "Web download"
        self.del_from_list = "Delete track"
        self.track_not_selected = "Track not selected"
        self.settings_t = "Settings"
        self.select_playlist_and_track = "Select playlist and track to start"
        self.new_playlist_nop = "New playlist"
        self.enter_playlist_name = "Enter playlist name:"
        self.warning = "Warning"
        self.playlist_already_exists = "This playlist already exists"
        self.error = "Error"
        self.cant_delete_main = "Cant delete main list"
        self.deleting = "Deleting"
        self.delete_playlist_t = "Delete playlist"
        self.file_not_found = "File not found (possibly deleted from disk)"
        self.track_deleted = "Track deleted"
        self.file_no_longer_exists = "The file no longer exists at the specified path."
        self.select_track = "Select track"
        self.playback = "Playback:"
        self.playback_on_pause = "Playback on pause:"
        self.playlist_ended = "Playlist ended"
        self.playback_stopped = "Playback stopped"
        self.settings_op = "Settings"
        self.design_theme = "Design theme:"
        self.volum = "Volume"
        self.open_download_folder = "Open downloads folder"
        self.tutorial = "Tutorial"
        self.developerss = "Developers:"
        self.tutorial_does_not_exists = "Tutorial does not currently exist."
        self.supported_links = "Supported Links: YT, Newgrounds, Soundcloud"
        self.track_loading = "Track loading..."
        self.done = "✅ Done"
        self.lang = "Language:"
        self.click_stop_then_select = "Click stop, then select new track to play"
        self.shuffle_text = "Shuffle"
        self.stop_loading = "Stop download"
        self.loading_stopped = "Loading stopped"
        self.loop_text = "Repeat"
        self.del_loop_then_select = "Turn off repeat, then select new track"
        self.dont_repeat = "Dont repeat"
        self.show_tooltip_text = "Show slider tip"
        self.are_you_sure_delete_track = "Are you sure want to delete this track?"
        self.rename_text = "Rename"
        self.renaming_text = "Renaming"
        self.new_name = "New name:"
        self.track_url_t = "Track URL"
        self.source_url_t = "Source (URL):"
        self.open_in_browser_t = "Open in Browser"
        self.copy_t = "Copy"
        self.copied_t = "Copied!"
        self.enter_new_name_for_t = "Enter new name for"
        self.renaming_playlist_t = "Rename playlist"
        self.see_keybinds_t = "See keybinds"
        self.keybinds_t = "Keybinds"
        self.first_keybind_t = "alt + arrow right/left: next/previous track"
        self.second_keybind_t = "alt + space: play/pause"
        self.third_keybind_t = "alt + arrow up/down: adjust volume"
        self.works_even_not_in_app_t = "These keybinds works even if you are not in app"
        self.keybinds_note = "You need to access app the accessibility"
        self.current_index_t = "Current index: "
        self.enter_new_index_t = "Enter new index "
        self.track_index_done_t = "Track index is set to "
        self.add_playlist_tooltip = "Creates new playlist"
        self.delete_playlist_tooltip = "Deletes playlist"
        self.settings_tooltip = "Settings..."
        self.add_mp3_tooltip = "Adds audio from hard disk to playlist"
        self.web_download_tooltip = "Downloading from link"
        self.shuffle_tooltip = "Shuffles current playlist"
        self.repeat_tooltip = "Repeats current track"
        self.play_pause_tooltip = "Play / pause"
        self.prev_track_tooltip = "Previous track"
        self.next_track_tooltip = "Next track"
        self.playlist_select_tooltip = "Select this playlist"
        self.nothing_to_display = "Nothing to display"
        self.select_track_tooltip = "Select this track"
        self.link_tooltip = "Shows used link"
        self.delete_track_tooltip = "Delete..."
        self.rename_tooltip = "Rename..."
        self.move_tooltip = "Move..."
        self.cant_rename_when_use = "Error: Cant rename track while in use. Please deselect this track."
        self.cant_delete_when_use = "Error: Cant delete track while in use. Please deselect this track."
        self.console_t = "Console"
        self.open_console_t = "Open console"
        self.console_already_opened = "Console already opened"
        self.delete_from_playlist_t = "Delete from playlist"
        self.delete_from_drive_t = "Delete from drive"
        self.warning_lost_tracks = "Warning: Lost tracks detected."
        self.lost_tracks_t = "Lost tracks:"
        self.lost_tracks_exp = "It means that path to these tracks does not exist."
        self.manually_adding = "You can add lost tracks manually by using Add mp3 button."
        self.application_font = "Application font:"
        self.web_download_t = "Download..."
        # new:
        self.dont_show_again_t = "Dont show again"
        self.change_save_folder_t = "Change save folder"
        self.colors_config_t = "Colors config"
        self.islands_color_t = "Islands color"
        self.bg_color_t = "Background color"
        self.reset_to_default_t = "Reset to default"
        self.font_size_t = "Text size:"
        self.save_folder_changed_t = "Save folder changed: "
        self.select_save_folder_t = "Select save folder"
        self.icon_pick_tooltip = "Change icon for track"
        self.change_icon_t = "Change icon"
        self.open_image_t = "Open image"
        self.recommended_size_t = "Recommended icon size: "
        self.text_color_t = "Text color"
        self.repeat_pl_t = "Repeat Playlists"
        self.dont_repeat_pl_t = "Dont repeat Playlists"
        self.shuffle_warn = "Warning: Playlists are shuffled."
        self.shuffle_warn2 = "If you will make changes to any playlists,"
        self.shuffle_warn3 = "you can lose your first playlist form."
        self.btn_make_pl_normal_t = "Make playlist in first form"
        self.make_change_anyway_t = "Make change anyway"
        self.cancel_t = "Cancel"
        self.current_icon_path_t = "Current icon:"
        self.delete_icon_t = "Delete icon"
        self.no_login_error1 = "ERROR: Could not found youtube login in these browsers:"
        self.browsers_t = "Microsoft Edge, Safari, Firefox, Chrome, Brave."
        self.no_login_error2 = "Login into your youtube account in any of these browsers."
        self.finding_browsers_t = "Finding youtube login..."
        self.cant_rename_with_these_sym = "Cant rename track with these symbols:"
        self.output_device_t = "Output device:"
        self.file_t = "File"
        self.window_t = "Window"
        self.minimize_t = "Minimize"

        self.setWindowFlags(
            QtCore.Qt.Window |
            QtCore.Qt.FramelessWindowHint
        )

        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)

        self.setupUi()
        self.setupQSS()
        self.setupText()
        self.setupIcons()
        self.setupTooltip()
        self.update_playlist_menu()
        self.refresh_tracks_display()
        self.loop_timer = QtCore.QTimer()
        self.loop_timer.timeout.connect(self.start_loop)
        self.loop_timer.start(10)
        self.apply_lang()

        self.tray = QtWidgets.QSystemTrayIcon(self)
        self.tray.setIcon(QtGui.QIcon(resource_path("assets/icons/settings.png")))
        self.tray.setToolTip("Afory")

        self.tray_menu = QtWidgets.QMenu()

        self.show_action = self.tray_menu.addAction("Show")
        self.hide_action = self.tray_menu.addAction("Hide")

        self.tray_menu.addSeparator()

        self.play_pause_action = self.tray_menu.addAction("Play / pause")
        self.previous_action = self.tray_menu.addAction("Previous track")
        self.next_action = self.tray_menu.addAction("Next track")

        self.tray_menu.addSeparator()

        self.exit_action = self.tray_menu.addAction("Exit")

        self.show_action.triggered.connect(self.show_window)
        self.hide_action.triggered.connect(self.hide_window)
        self.play_pause_action.triggered.connect(self.toggle_play_pause)
        self.previous_action.triggered.connect(self.previous_signal.emit)
        self.next_action.triggered.connect(self.next_signal.emit)
        self.exit_action.triggered.connect(self.exit_application)

        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self.tray_activated)

        self.tray.show()

        if build_os == "Darwin":
            self.setWindowTitle("")
        else:
            self.setWindowTitle("Afory")
        self.show()

    def tray_activated(self, reason):
        if reason == QtWidgets.QSystemTrayIcon.DoubleClick:
            self.show_window()

    def closeEvent(self, event):
        self.hide()
        event.ignore()

    def show_window(self):
        self.show()
        self.setWindowState(
            self.windowState() & ~QtCore.Qt.WindowMinimized
        )
        self.activateWindow()
        self.raise_()

        if build_os == "Darwin":
            from AppKit import NSApplication, NSApplicationActivateIgnoringOtherApps
            try:
                NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            except:
                pass

    def hide_window(self):
        self.hide()

    def exit_application(self):
        self.tray.hide()
        self.tray = None
        QtWidgets.QApplication.quit()
        sys.exit(0)

    def adjust_volume_step(self, step):
        current_vol = self.settings.get("volume")
        new_vol = current_vol + step
        if new_vol >= 1.0:
            new_vol = 1.0
        elif new_vol <= 0.0:
            new_vol = 0.0
        print(new_vol)
        self.settings["volume"] = new_vol
        self.volume_slider.setValue(int(new_vol * 1000))
        mixer.music.set_volume(new_vol)
        self.save_settings()

    def setupUi(self):
        bg_color = self.colors.get("bg_color")
        self.setStyleSheet("QMainWindow {"
                           f"background-color: {bg_color};"
                           "}"
                           "#btn{\n"
                           "    border-radius: 5px;\n"
                           "    background-color: transparent;\n"
                           f"    color: {self.text_color};\n"
                           "    text-align: left\n"
                           "}\n"
                           "#btn:hover{\n"
                           "    background-color: transparent;\n"
                           "}\n"
                           "#move_btn{\n"
                           "    border-radius: 5px;\n"
                           "    background-color: transparent;\n"
                           "    color: white;\n"
                           "}\n"
                           "#move_btn:hover {\n"
                           "    background-color: transparent;\n"
                           "}\n"
                           "#ren_btn{\n"
                           "    border-radius: 5px;\n"
                           "    background-color: transparent;\n"
                           "    color: white;\n"
                           "}\n"
                           "#ren_btn:hover {\n"
                           "    background-color: transparent;\n"
                           "}\n"
                           "#del_btn{\n"
                           "    border-radius: 5px;\n"
                           "    background-color: transparent;\n"
                           "    color: white;\n"
                           "}\n"
                           "#del_btn:hover {\n"
                           "    background-color: transparent;\n"
                           "}\n"
                           "#link_btn{\n"
                           "    border-radius: 5px;\n"
                           "    background-color: transparent;\n"
                           "    color: white;\n"
                           "}\n"
                           "#link_btn:hover {\n"
                           "    background-color: transparent;\n"
                           "}\n"
                           """
                           #track_row{
                                       background-color: "#2b2f45";
                                       border-radius: 5px;
                                   }
                           """)

        container = QtWidgets.QWidget()
        container.setObjectName("container")

        container.setStyleSheet(f"""
            QWidget#container {{
                background-color: {bg_color};
                border-radius: 15px;
            }}
        """)

        self.setCentralWidget(container)

        layout2 = QtWidgets.QVBoxLayout(container)
        layout2.setContentsMargins(0, 0, 0, 0)
        layout2.setSpacing(0)

        self.title_bar = TitleBar(self)
        layout2.addWidget(self.title_bar)

        content = QtWidgets.QWidget()
        content.setStyleSheet("""
            background: transparent;
        """)

        layout2.addWidget(content)

        shadow = QtWidgets.QGraphicsDropShadowEffect()
        shadow.setBlurRadius(40)
        shadow.setOffset(0, 10)
        shadow.setColor(QtGui.QColor(0, 0, 0, 80))

        shadow = QtWidgets.QGraphicsDropShadowEffect()
        shadow.setBlurRadius(20)
        shadow.setXOffset(0)
        shadow.setYOffset(0)
        shadow.setColor(QtGui.QColor(0, 0, 0, 90))

        shadow_s = QtWidgets.QGraphicsDropShadowEffect()
        shadow_s.setBlurRadius(30)
        shadow_s.setXOffset(5)
        shadow_s.setYOffset(5)
        shadow_s.setColor(QtGui.QColor(0, 0, 0, 90))

        shadow_l = QtWidgets.QGraphicsDropShadowEffect()
        shadow_l.setBlurRadius(30)
        shadow_l.setXOffset(5)
        shadow_l.setYOffset(5)
        shadow_l.setColor(QtGui.QColor(0, 0, 0, 90))

        island_color = self.colors.get("islands_color")

        self.version_label = QtWidgets.QLabel(self)
        self.version_label.setStyleSheet(f"color: {self.text_color}; background-color: transparent")
        self.version_label.setText(f"App version: {script_version}")
        self.version_label.setGeometry(QtCore.QRect(50, 8, 150, 15))
        self.version_label.setFont(self.main_font)

        self.sidebar = QtWidgets.QFrame(self)
        self.sidebar.setGeometry(QtCore.QRect(10, 25, 201, 540))
        self.sidebar.setAutoFillBackground(False)
        self.sidebar.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.sidebar.setFrameShadow(QtWidgets.QFrame.Raised)
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setGraphicsEffect(shadow_s)
        self.sidebar.setStyleSheet(f"background-color: {island_color};\n"
                                   "border-color: transparent;\n"
                                   "border-radius: 10px;")

        self.leftbar = QtWidgets.QFrame(self)
        self.leftbar.setGeometry(QtCore.QRect(221, 25, 593, 540))
        self.leftbar.setAutoFillBackground(False)
        self.leftbar.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.leftbar.setFrameShadow(QtWidgets.QFrame.Raised)
        self.leftbar.setObjectName("leftbar")
        self.leftbar.setGraphicsEffect(shadow_l)
        self.leftbar.setStyleSheet(f"""
            background-color: {island_color};
            border-radius: 10px;
        """)

        self.add_playlist_btn = QtWidgets.QPushButton(self.sidebar)
        self.add_playlist_btn.setGeometry(QtCore.QRect(10, 60, 181, 31))
        self.add_playlist_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.add_playlist_btn.setToolTip(self.add_playlist_tooltip)
        self.add_playlist_btn.setObjectName("add_playlist_btn")
        self.add_playlist_btn.setGraphicsEffect(shadow)
        self.add_playlist_btn.clicked.connect(self.add_playlist)
        self.add_playlist_btn.setFont(self.main_font)
        self.afory_label = QtWidgets.QLabel(self.sidebar)
        self.afory_label.setGeometry(QtCore.QRect(25, 15, 150, 31))
        self.afory_label.setAlignment(QtCore.Qt.AlignCenter)
        font = QtGui.QFont()
        font.setFamily("Arial")
        font.setPointSize(20)
        font.setBold(True)
        font.setWeight(75)
        self.afory_label.setFont(font)
        self.afory_label.setObjectName("afory_label")
        self.delete_playlist_btn = QtWidgets.QPushButton(self.sidebar)
        self.delete_playlist_btn.setGeometry(QtCore.QRect(10, 100, 181, 31))
        self.delete_playlist_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.delete_playlist_btn.setToolTip(self.delete_playlist_tooltip)
        self.delete_playlist_btn.setObjectName("delete_playlist_btn")
        self.delete_playlist_btn.clicked.connect(self.delete_playlist)
        shadow2 = QtWidgets.QGraphicsDropShadowEffect()
        self.delete_playlist_btn.setFont(self.main_font)
        shadow2.setBlurRadius(20)
        shadow2.setXOffset(0)
        shadow2.setYOffset(0)
        shadow2.setColor(QtGui.QColor(0, 0, 0, 90))
        self.delete_playlist_btn.setGraphicsEffect(shadow2)
        self.playlists_frame = QtWidgets.QScrollArea(self.sidebar)
        self.playlists_frame.setStyleSheet("""
            background-color: transparent;
            border-radius: 5px;""")
        self.playlists_frame.setWidgetResizable(True)
        self.playlists_frame.setGeometry(QtCore.QRect(10, 140, 181, 335))
        self.playlist_container = QtWidgets.QWidget()
        self.playlist_layout = QtWidgets.QVBoxLayout(self.playlist_container)
        self.playlist_layout.setSpacing(2)
        self.playlist_layout.setContentsMargins(0, 0, 0, 0)
        self.playlists_frame.setWidget(self.playlist_container)
        self.playlists_frame.setWidget(self.playlist_container)
        self.scrollAreaWidgetContents = QtWidgets.QWidget()
        self.scrollAreaWidgetContents.setGeometry(QtCore.QRect(0, 0, 181, 381))
        self.scrollAreaWidgetContents.setObjectName("scrollAreaWidgetContents")
        self.playlist_btns_frame = QtWidgets.QFrame(self.scrollAreaWidgetContents)
        self.playlist_btns_frame.setGeometry(QtCore.QRect(10, 10, 161, 31))
        self.playlist_btns_frame.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.playlist_btns_frame.setFrameShadow(QtWidgets.QFrame.Raised)
        self.playlist_btns_frame.setObjectName("playlist_btns_frame")
        self.playlist = QtWidgets.QPushButton(self.playlist_btns_frame)
        self.playlist.setGeometry(QtCore.QRect(0, 0, 121, 32))
        self.playlist.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.playlist.setObjectName("playlist")
        self.rename_p_btn = QtWidgets.QPushButton(self.playlist_btns_frame)
        self.rename_p_btn.setGeometry(QtCore.QRect(130, 0, 31, 32))
        self.rename_p_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.rename_p_btn.setObjectName("rename_p_btn")
        shadow3 = QtWidgets.QGraphicsDropShadowEffect()
        shadow3.setBlurRadius(35)
        shadow3.setXOffset(0)
        shadow3.setYOffset(8)
        shadow3.setColor(QtGui.QColor(0, 0, 0, 90))
        self.settings_btn = QtWidgets.QPushButton(self.sidebar)
        self.settings_btn.setGeometry(QtCore.QRect(10, 485, 181, 31))
        self.settings_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.settings_btn.setToolTip(self.settings_tooltip)
        self.settings_btn.setObjectName("settings_btn")
        self.settings_btn.setGraphicsEffect(shadow3)
        self.settings_btn.clicked.connect(self.settings_open)
        self.settings_btn.setFont(self.main_font)
        self.Tracks_frame = QtWidgets.QScrollArea(self)
        self.Tracks_frame.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }

            QScrollArea > QWidget > QWidget {
                background: transparent;
            }

            QScrollBar:vertical {
                background: transparent;
                width: 8px;
            }

            QScrollBar::handle:vertical {
                background: white;
                border-radius: 4px;
                min-height: 30px;
            }

            QScrollBar::handle:vertical:hover {
                background: #dddddd;
            }

            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0px;
                background: transparent;
                border: none;
            }

            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {
                background: transparent;
            }
        """)
        self.Tracks_frame.setGeometry(QtCore.QRect(230, 85, 571, 280))
        self.Tracks_frame.setWidgetResizable(True)
        self.tracks_container = QtWidgets.QWidget()

        self.tracks_layout = QtWidgets.QVBoxLayout(self.tracks_container)
        self.tracks_layout.setContentsMargins(0, 0, 0, 0)
        self.tracks_layout.setSpacing(2)
        self.Tracks_frame.setWidget(self.tracks_container)
        self.label_current_playlist = QtWidgets.QLabel(self)
        self.label_current_playlist.setGeometry(QtCore.QRect(230, 40, 571, 31))
        font = QtGui.QFont()
        font.setFamily("Arial")
        font.setPointSize(20)
        font.setBold(True)
        font.setWeight(75)
        self.label_current_playlist.setFont(font)
        self.label_current_playlist.setLayoutDirection(QtCore.Qt.LeftToRight)
        self.label_current_playlist.setStyleSheet("color: white;")
        self.label_current_playlist.setAlignment(QtCore.Qt.AlignCenter)
        self.label_current_playlist.setObjectName("label_current_playlist")

        shadow4 = QtWidgets.QGraphicsDropShadowEffect()
        shadow4.setBlurRadius(20)
        shadow4.setXOffset(0)
        shadow4.setYOffset(0)
        shadow4.setColor(QtGui.QColor(0, 0, 0, 180))

        shadow_t = QtWidgets.QGraphicsDropShadowEffect()
        shadow_t.setBlurRadius(30)
        shadow_t.setXOffset(5)
        shadow_t.setYOffset(5)
        shadow_t.setColor(QtGui.QColor(0, 0, 0, 90))

        self.toolbar = QtWidgets.QFrame(self)
        self.toolbar.setGeometry(QtCore.QRect(247, 375, 536, 31))
        self.toolbar.setStyleSheet("""
        QFrame{
        background-color: transparent;
        }
        """)

        self.add_mp3_btn = QtWidgets.QPushButton(self.toolbar)
        self.add_mp3_btn.setGeometry(QtCore.QRect(0, 0, 131, 31))
        self.add_mp3_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.add_mp3_btn.setObjectName("add_mp3_btn")
        self.add_mp3_btn.clicked.connect(lambda: self.add_local_file())
        self.add_mp3_btn.setFont(self.main_font)

        shadow6 = QtWidgets.QGraphicsDropShadowEffect()
        shadow6.setBlurRadius(20)
        shadow6.setXOffset(0)
        shadow6.setYOffset(0)
        shadow6.setColor(QtGui.QColor(0, 0, 0, 180))

        self.web_download_btn = QtWidgets.QPushButton(self.toolbar)
        self.web_download_btn.setGeometry(QtCore.QRect(135, 0, 131, 31))
        self.web_download_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.web_download_btn.clicked.connect(lambda: self.download_youtube())
        self.web_download_btn.setFont(self.main_font)

        self.shuffle_btn = QtWidgets.QPushButton(self.toolbar)
        self.shuffle_btn.setGeometry(QtCore.QRect(270, 0, 131, 31))
        self.shuffle_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.shuffle_btn.setToolTip(self.shuffle_tooltip)
        self.shuffle_btn.setObjectName("shuffle_btn")
        self.shuffle_btn.clicked.connect(self.shuffle_current_playlist)
        self.shuffle_btn.setFont(self.main_font)

        shadow7 = QtWidgets.QGraphicsDropShadowEffect()
        shadow7.setBlurRadius(20)
        shadow7.setXOffset(0)
        shadow7.setYOffset(0)
        shadow7.setColor(QtGui.QColor(0, 0, 0, 180))

        self.repeat_btn = QtWidgets.QPushButton(self.toolbar)
        self.repeat_btn.setGeometry(QtCore.QRect(405, 0, 131, 31))
        self.repeat_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.repeat_btn.setToolTip(self.repeat_tooltip)
        self.repeat_btn.setObjectName("repeat_btn")
        self.repeat_btn.clicked.connect(self.set_track_loop)
        self.repeat_btn.setFont(self.main_font)

        self.current_track_label = QtWidgets.QLabel(self)
        self.current_track_label.setGeometry(QtCore.QRect(230, 410, 571, 20))
        self.current_track_label.setAlignment(QtCore.Qt.AlignCenter)
        self.current_track_label.setObjectName("current_track_label")
        self.current_track_label.setFont(self.main_font)

        self.play_pause_btn = QtWidgets.QPushButton(self)
        self.play_pause_btn.setGeometry(QtCore.QRect(480, 435, 71, 71))
        self.play_pause_btn.setObjectName("play_pause_btn")
        self.play_pause_btn.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.play_pause_btn.clicked.connect(self.toggle_play_pause)
        self.prev_track_btn = QtWidgets.QPushButton(self)
        self.prev_track_btn.setGeometry(QtCore.QRect(420, 445, 51, 51))
        self.prev_track_btn.setObjectName("prev_track_btn")
        self.prev_track_btn.clicked.connect(self.set_previous)
        self.next_track_btn = QtWidgets.QPushButton(self)
        self.next_track_btn.setGeometry(QtCore.QRect(560, 445, 51, 51))
        self.next_track_btn.setObjectName("next_track_btn")
        self.next_track_btn.clicked.connect(self.set_next)

        self.volume_lab = QtWidgets.QLabel(self)
        self.volume_lab.setGeometry(620, 458, 25, 25)

        self.volume_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal, self)
        self.volume_slider.setGeometry(650, 450, 60, 40)
        self.volume_slider.valueChanged.connect(self.change_volume)
        self.volume_slider.setMinimum(0)
        self.volume_slider.setMaximum(1000)
        self.volume_slider.setValue(int(self.settings.get("volume", 0.7) * 1000))
        self.volume_slider.setCursor((QtGui.QCursor(QtCore.Qt.PointingHandCursor)))
        self.volume_slider.setStyleSheet("""
        QSlider::groove:horizontal {
            background: #444;

            height: 4px;

            border-radius: 2px;
        }

        QSlider::sub-page:horizontal {
            background: #aab0b4;

            border-radius: 2px;
        }

        QSlider::add-page:horizontal {
            background: #444;

            border-radius: 2px;
        }

        QSlider::handle:horizontal {
            background: white;

            width: 14px;

            margin: -5px 0;

            border-radius: 7px;
        }

        QSlider::handle:horizontal:hover {
            background: #bfbfbf;
        }
        """)
        self.seekbar = SeekSlider(QtCore.Qt.Horizontal, self)
        self.seekbar.setGeometry(250, 515, 535, 5)
        self.seekbar.setMinimum(0)
        self.seekbar.setMaximum(10000)
        self.seekbar.setValue(0)
        self.seekbar.setFixedHeight(20)
        self.seekbar.sliderMoved.connect(self.set_music_to_current_slide_pos)
        seek_color = bg_color
        if bg_color == "#1d1f28":
            seek_color = "#a1a1a1"
        self.seekbar.setStyleSheet(f"""
        QSlider::groove:horizontal {{
            background: {bg_color};

            height: 4px;

            border-radius: 2px;
        }}

        QSlider::sub-page:horizontal {{
            background: {seek_color};

            border-radius: 2px;
        }}

        QSlider::add-page:horizontal {{
            background: #444;

            border-radius: 2px;
        }}

        QSlider::handle:horizontal {{
            background: white;

            width: 14px;

            margin: -5px 0;

            border-radius: 7px;
        }}

        QSlider::handle:horizontal:hover {{
            background: #bfbfbf;
        }}
        """)

        self.seekbar.setCursor((QtGui.QCursor(QtCore.Qt.PointingHandCursor)))
        self.current_track_label_2 = QtWidgets.QLabel(self)
        self.current_track_label_2.setGeometry(QtCore.QRect(230, 535, 571, 20))
        self.current_track_label_2.setAlignment(QtCore.Qt.AlignCenter)
        self.current_track_label_2.setObjectName("current_track_label_2")
        self.current_track_label_2.setFont(self.main_font)

        QtCore.QMetaObject.connectSlotsByName(self)
        self.play_pause_btn.setCursor((QtGui.QCursor(QtCore.Qt.PointingHandCursor)))
        self.next_track_btn.setCursor((QtGui.QCursor(QtCore.Qt.PointingHandCursor)))
        self.prev_track_btn.setCursor((QtGui.QCursor(QtCore.Qt.PointingHandCursor)))

    def setupQSS(self):
        self.afory_label.setStyleSheet(f"color: {self.text_color};")
        self.version_label.setStyleSheet(f"color: {self.text_color};")
        self.add_playlist_btn.setStyleSheet("QPushButton{\n"
                                            "    border-radius: 15px;\n"
                                            "    background-color: #32323c;\n"
                                            f"    color: {self.text_color};\n"
                                            "    border-color: #7476a0;\n"
                                            "    border: 2px solid #7476a0;\n"
                                            "}\n"
                                            "QPushButton:hover {\n"
                                            "    background-color: #444452;\n"
                                            "}\n"
                                            "QToolTip {\n"
                                            "    background-color: #222;\n"
                                            f"    color: {self.text_color};\n"
                                            "    border: 1px solid #444;\n"
                                            "    padding: 4px;\n"
                                            "    border-radius: 6px;\n"
                                            "}"
                                            )
        self.delete_playlist_btn.setStyleSheet("QPushButton{\n"
                                               "    border-radius: 15px;\n"
                                               "    background-color: #32323c;\n"
                                               f"    color: {self.text_color};\n"
                                               "    border-color: #7476a0;\n"
                                               "    border: 2px solid #7476a0;\n"
                                               "}\n"
                                               "QPushButton:hover {\n"
                                               "    background-color: #444452;\n"
                                               "}\n"
                                               "QToolTip {\n"
                                               "    background-color: #222;\n"
                                               "    color: white;\n"
                                               "    border: 1px solid #444;\n"
                                               "    padding: 4px;\n"
                                               "    border-radius: 6px;\n"
                                               "}"
                                               )
        self.playlist_btns_frame.setStyleSheet("background-color: #323242;")
        self.playlist.setStyleSheet("QPushButton{\n"
                                    "    border-radius: 5px;\n"
                                    "    background-color: transparent;\n"
                                    "    color: white;\n"
                                    "}\n"
                                    "QPushButton:hover {\n"
                                    "    background-color: #444452;\n"
                                    "}\n")
        self.rename_p_btn.setStyleSheet("QPushButton{\n"
                                        "    border-radius: 5px;\n"
                                        "    background-color: transparent;\n"
                                        "    color: white;\n"
                                        "}\n"
                                        "QPushButton:hover {\n"
                                        "    background-color: #444452;\n"
                                        "}\n"
                                        "QToolTip {\n"
                                        "    background-color: #222;\n"
                                        f"    color: {self.text_color};\n"
                                        "    border: 1px solid #444;\n"
                                        "    padding: 4px;\n"
                                        "    border-radius: 6px;\n"
                                        "}"
                                        )
        self.settings_btn.setStyleSheet("QPushButton{\n"
                                        "    border-radius: 15px;\n"
                                        "    background-color: #32323c;\n"
                                        "    color: white;\n"
                                        "    border-color: #7476a0;\n"
                                        f"    color: {self.text_color};\n"
                                        "    border: 2px solid #7476a0;\n"
                                        "}\n"
                                        "QPushButton:hover {\n"
                                        "    background-color: #444452;\n"
                                        "}\n"
                                        "QToolTip {\n"
                                        "    background-color: #222;\n"
                                        f"    color: {self.text_color};\n"
                                        "    border: 1px solid #444;\n"
                                        "    padding: 4px;\n"
                                        "    border-radius: 6px;\n"
                                        "}"
                                        )
        self.add_mp3_btn.setStyleSheet("QPushButton{\n"
                                       "    border-radius: 15px;\n"
                                       "    background-color: #32323c;\n"
                                       "    border-color: #7476a0;\n"
                                       "    border: 2px solid #7476a0;\n"
                                       f"    color: {self.text_color};\n"
                                       "}\n"
                                       "QPushButton:hover {\n"
                                       "    background-color: #444452;\n"
                                       "}\n"
                                       "QToolTip {\n"
                                       "    background-color: #222;\n"
                                       f"    color: {self.text_color};\n"
                                       "    border: 1px solid #444;\n"
                                       "    padding: 4px;\n"
                                       "    border-radius: 6px;\n"
                                       "}"
                                       )
        self.web_download_btn.setStyleSheet("QPushButton{\n"
                                            "    border-radius: 15px;\n"
                                            "    background-color: #32323c;\n"
                                            "    border-color: #7476a0;\n"
                                            "    border: 2px solid #7476a0;\n"
                                            f"    color: {self.text_color};\n"
                                            "}\n"
                                            "QPushButton:hover {\n"
                                            "    background-color: #444452;\n"
                                            "}\n"
                                            "QToolTip {\n"
                                            "    background-color: #222;\n"
                                            f"    color: {self.text_color};\n"
                                            "    border: 1px solid #444;\n"
                                            "    padding: 4px;\n"
                                            "    border-radius: 6px;\n"
                                            "}"
                                            )
        self.shuffle_btn.setStyleSheet("QPushButton{\n"
                                       "    border-radius: 15px;\n"
                                       "    background-color: #32323c;\n"
                                       "    border-color: #7476a0;\n"
                                       "    border: 2px solid #7476a0;\n"
                                       f"    color: {self.text_color};\n"
                                       "}\n"
                                       "QPushButton:hover {\n"
                                       "    background-color: #444452;\n"
                                       "}\n"
                                       "QToolTip {\n"
                                       "    background-color: #222;\n"
                                       f"    color: {self.text_color};\n"
                                       "    border: 1px solid #444;\n"
                                       "    padding: 4px;\n"
                                       "    border-radius: 6px;\n"
                                       "}"
                                       )
        self.repeat_btn.setStyleSheet("QPushButton{\n"
                                      "    border-radius: 15px;\n"
                                      "    background-color: #32323c;\n"
                                      "    border-color: #7476a0;\n"
                                      "    border: 2px solid #7476a0;\n"
                                      f"    color: {self.text_color};\n"
                                      "}\n"
                                      "QPushButton:hover {\n"
                                      "    background-color: #444452;\n"
                                      "}\n"
                                      "QToolTip {\n"
                                      "    background-color: #222;\n"
                                      f"    color: {self.text_color};\n"
                                      "    border: 1px solid #444;\n"
                                      "    padding: 4px;\n"
                                      "    border-radius: 6px;\n"
                                      "}"
                                      )
        self.current_track_label.setStyleSheet(f"color: {self.text_color};")
        self.play_pause_btn.setStyleSheet("QPushButton{\n"
                                          "    border-radius: 35px;\n"
                                          "    background-color: #3c4259;\n"
                                          "    color: white;\n"
                                          "}\n"
                                          "QPushButton:hover {\n"
                                          "    background-color: #444452;\n"
                                          "}\n"
                                          "QToolTip {\n"
                                          "    background-color: #222;\n"
                                          f"    color: {self.text_color};\n"
                                          "    border: 1px solid #444;\n"
                                          "    padding: 4px;\n"
                                          "    border-radius: 6px;\n"
                                          "}"
                                          )
        self.prev_track_btn.setStyleSheet("QPushButton{\n"
                                          "    border-radius: 25px;\n"
                                          "    background-color: #3c4259;\n"
                                          "    color: white;\n"
                                          "}\n"
                                          "QPushButton:hover {\n"
                                          "    background-color: #444452;\n"
                                          "}\n"
                                          "QToolTip {\n"
                                          "    background-color: #222;\n"
                                          f"    color: {self.text_color};\n"
                                          "    border: 1px solid #444;\n"
                                          "    padding: 4px;\n"
                                          "    border-radius: 6px;\n"
                                          "}"
                                          )
        self.next_track_btn.setStyleSheet("QPushButton{\n"
                                          "    border-radius: 25px;\n"
                                          "    background-color: #3c4259;\n"
                                          "    color: white;\n"
                                          "}\n"
                                          "QPushButton:hover {\n"
                                          "    background-color: #444452;\n"
                                          "}\n"
                                          "QToolTip {\n"
                                          "    background-color: #222;\n"
                                          f"    color: {self.text_color};\n"
                                          "    border: 1px solid #444;\n"
                                          "    padding: 4px;\n"
                                          "    border-radius: 6px;\n"
                                          "}"
                                          )
        self.current_track_label_2.setStyleSheet(f"color: {self.text_color};")

    def setupText(self):
        self.setWindowTitle("Afory")
        self.add_playlist_btn.setText(f"{self.new_playlist}")
        self.afory_label.setText(self.playlists_t)
        self.delete_playlist_btn.setText(f" {self.delete_playlist_t}")
        self.settings_btn.setText(f" {self.settings_t}")
        self.label_current_playlist.setText("All")
        self.current_track_label.setText(self.track_not_selected)
        self.play_pause_btn.setToolTip(self.play_pause_tooltip)
        self.prev_track_btn.setToolTip(self.prev_track_tooltip)
        self.next_track_btn.setToolTip(self.next_track_tooltip)
        self.current_track_label_2.setText(self.select_playlist_and_track)
        self.add_mp3_btn.setText(self.add_mp3)
        self.web_download_btn.setText(self.web_download_t)
        self.shuffle_btn.setText(self.shuffle_text)
        self.repeat_btn.setText(f" {self.loop_text}")

    def setupTooltip(self):
        self.add_playlist_btn.setToolTip(self.add_playlist_tooltip)
        self.delete_playlist_btn.setToolTip(self.delete_playlist_tooltip)
        self.settings_btn.setToolTip(self.settings_tooltip)
        self.add_mp3_btn.setToolTip(self.add_mp3_tooltip)
        self.web_download_btn.setToolTip(self.download_from_YT)
        self.shuffle_btn.setToolTip(self.shuffle_tooltip)
        self.repeat_btn.setToolTip(self.repeat_tooltip)
        self.play_pause_btn.setToolTip(self.play_pause_tooltip)
        self.prev_track_btn.setToolTip(self.prev_track_tooltip)
        self.next_track_btn.setToolTip(self.next_track_tooltip)

    def setupIcons(self):
        self.add_playlist_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/plus-symbol.png")))
        self.add_playlist_btn.setIconSize(QtCore.QSize(23, 23))
        self.delete_playlist_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/bin-color.png")))
        self.add_mp3_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/plus-symbol.png")))
        self.add_mp3_btn.setIconSize(QtCore.QSize(23, 23))
        self.web_download_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/download.png")))
        self.web_download_btn.setIconSize(QtCore.QSize(23, 23))
        self.shuffle_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/shuffle.png")))
        self.shuffle_btn.setIconSize(QtCore.QSize(24, 24))
        self.repeat_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/repeat.png")))
        self.repeat_btn.setIconSize(QtCore.QSize(20, 20))
        self.prev_track_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/previous.png")))
        self.next_track_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/next.png")))
        self.prev_track_btn.setIconSize(QtCore.QSize(30, 30))
        self.next_track_btn.setIconSize(QtCore.QSize(30, 30))
        self.play_pause_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/play-button.png")))
        self.play_pause_btn.setIconSize(QtCore.QSize(30, 30))
        self.settings_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/settings.png")))
        pixmap = QtGui.QPixmap(resource_path("assets/icons/volume.png"))
        pixmap = pixmap.scaled(
            25,
            25,
            QtCore.Qt.KeepAspectRatio,
            QtCore.Qt.SmoothTransformation
        )
        self.volume_lab.setPixmap(pixmap)

    def change_volume(self, value):
        mixer.music.set_volume(value / 1000)
        self.settings["volume"] = value / 1000
        self.save_settings()

    def load_save_folder(self):
        if build_os == "Darwin":
            if os.path.exists(f"/Users/{username}/Afory/SAVEFOLDER.txt"):
                with open(f"/Users/{username}/Afory/SAVEFOLDER.txt", "r", encoding="utf-8") as f:
                    return f.read()
            return f"/Users/{username}/Afory/downloads"
        else:
            if os.path.exists(f"C:/Users/{username}/Afory/SAVEFOLDER.txt"):
                with open(f"C:/Users/{username}/Afory/SAVEFOLDER.txt", "r", encoding="utf-8") as f:
                    return f.read()
            return f"C:/Users/{username}/Afory/downloads"

    def save_save_folder(self):
        if build_os == "Darwin":
            with open(f"/Users/{username}/Afory/SAVEFOLDER.txt", "w", encoding="utf-8") as f:
                f.write(self.save_folder)
        else:
            with open(f"C:/Users/{username}/Afory/SAVEFOLDER.txt", "w", encoding="utf-8") as f:
                f.write(self.save_folder)

    def save_data(self):
        try:
            with open(self.save_file, "w", encoding="utf-8") as f:
                json.dump(self.playlists, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"Save error: {e}")

    def load_data(self):
        if os.path.exists(self.save_file):
            try:
                with open(self.save_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                return {"All": []}
        return {"All": []}

    def load_links(self):
        if os.path.exists(self.link_file):
            try:
                with open(self.link_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                return {}
        return {}

    def save_links(self):
        with open(self.link_file, "w", encoding="utf-8") as f:
            json.dump(self.links, f, ensure_ascii=False, indent=4)

    def save_settings(self):
        with open(self.settings_file, "w", encoding="utf-8") as f:
            json.dump(self.settings, f, ensure_ascii=False, indent=4)

    def load_settings(self):
        default_settings = {"volume": 0.7, "font": "Comic Sans MS", "font_size": 12, "language": "English",
                            "change_volume": True}
        if os.path.exists(self.settings_file):
            try:
                with open(self.settings_file, "r", encoding="utf-8") as f:
                    settings = json.load(f)
                    return settings
            except:
                return default_settings
        return default_settings

    def save_icons(self):
        with open(self.icons_file, "w", encoding="utf-8") as f:
            json.dump(self.icons, f, ensure_ascii=False, indent=4)

    def load_icons(self):
        default = {}
        if os.path.exists(self.icons_file):
            try:
                with open(self.icons_file, "r", encoding="utf-8") as f:
                    settings = json.load(f)
                    return settings
            except Exception:
                return default
        return default

    def save_colors(self):
        try:
            with open(self.colors_file, "w", encoding="utf-8") as f:
                json.dump(self.colors, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"Save error: {e}")

    def load_colors(self):
        default_colors = {"bg_color": "#1d1f28", "islands_color": "#292934", "text_color": "#ffffff"}
        if os.path.exists(self.colors_file):
            try:
                with open(self.colors_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                return default_colors
        return default_colors

    def load_language(self, lang_code):
        file_path = resource_path(f"assets/localization/{lang_code}.json")

        if os.path.exists(file_path):
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                for key, value in data.items():
                    setattr(self, key, value)

    def apply_lang(self):
        self.current_lang = self.settings.get("language")
        print(self.current_lang)
        if self.current_lang == "Русский":
            self.load_language("ru")
        elif self.current_lang == "English":
            self.load_language("en")
        elif self.current_lang == "Deutsch":
            self.load_language("de")
        elif self.current_lang == "ქართული":
            self.load_language("ka")
        elif self.current_lang == "español":
            self.load_language("es")
        elif self.current_lang == "Українська":
            self.load_language("uk")
        elif self.current_lang == "Қазақ":
            self.load_language("kk")
        elif self.current_lang == "Polski":
            self.load_language("pl")
        elif self.current_lang == "Français":
            self.load_language("fr")
        elif self.current_lang == "日本語":  # japan
            self.load_language("ja")
        elif self.current_lang == "中國人":  # chinese
            self.load_language("zh")
        elif self.current_lang == "Italiano":
            self.load_language("it")
        elif self.current_lang == "Azərbaycan dili":  # azerba
            self.load_language("az")
        elif self.current_lang == "беларуская":
            self.load_language("by")
        elif self.current_lang == "Türkçe":
            self.load_language("tr")
        elif self.current_lang == "عربي":  # arabic
            self.load_language("sa")
        elif self.current_lang == "հայ":  # Armenian
            self.load_language("am")
        elif self.current_lang == "Română":
            self.load_language("ro")
        elif self.current_lang == "Português":
            self.load_language("pt")
        elif self.current_lang == "বাংলা":
            self.load_language("bn")
        self.setupText()
        self.setupTooltip()
        self.update_playlist_menu()
        self.refresh_tracks_display()

    def append_console(self, text):
        self.console_buffer.append(text)
        if self.console:
            self.console.moveCursor(self.console.textCursor().End)
            self.console.insertPlainText(text)
            self.console.ensureCursorVisible()

    def append_console_error(self, text):
        self.console_buffer.append(text)
        if self.console:
            self.console.moveCursor(self.console.textCursor().End)
            self.console.insertPlainText(text)
            self.console.ensureCursorVisible()

    def append_console_in(self, text):
        self.console_buffer.append(text)
        if self.console:
            self.console.moveCursor(self.console.textCursor().End)
            self.console.insertPlainText(text)
            self.console.ensureCursorVisible()

    def update_playlist_menu(self):
        color = self.colors.get("islands_color")
        self.Tracks_frame.setUpdatesEnabled(False)

        while self.playlist_layout.count():
            item = self.playlist_layout.takeAt(0)

            widget = item.widget()

            if widget is not None:
                widget.deleteLater()

        for name in self.playlists.keys():
            is_active = (name == self.current_playlist_name)
            pl_frame = QtWidgets.QFrame()
            pl_frame.setAcceptDrops(True)
            pl_frame.setStyleSheet(f"""
                QFrame {{
                    background-color: {"#3c4259" if is_active else color};
                    border-radius: 5px;
                }}
            """)
            pl_frame.setFixedHeight(30)
            pl_frame.setFixedWidth(179)

            def dragEnterEvent(event):
                if event.mimeData().hasText():
                    QtWidgets.QToolTip.showText(
                        QtGui.QCursor.pos(),
                        self.copy_t
                    )

                    event.acceptProposedAction()

            def dropEvent(event, playlist_name=name):
                QtWidgets.QToolTip.hideText()
                source_path = event.mimeData().text()

                if not os.path.exists(source_path):
                    return

                if source_path in self.playlists[playlist_name]:
                    return
                self.playlists[playlist_name].append(source_path)

                self.save_data()
                if self.current_playlist_name == playlist_name:
                    self.refresh_tracks_display()

                event.acceptProposedAction()

            def dragLeaveEvent(event):
                QtWidgets.QToolTip.hideText()
                event.accept()

            pl_frame.dragEnterEvent = dragEnterEvent
            pl_frame.dropEvent = dropEvent
            pl_frame.dragLeaveEvent = dragLeaveEvent

            frame_layout = QtWidgets.QHBoxLayout(pl_frame)
            frame_layout.setContentsMargins(0, 0, 10, 0)
            frame_layout.setSpacing(2)

            btn = QtWidgets.QPushButton(name)
            btn.setStyleSheet("QPushButton{\n"
                              "    border-radius: 5px;\n"
                              "    background-color: transparent;\n"
                              f"   color: {self.text_color};\n"
                              "    text-align: left;\n"
                              "    padding: 10px;"
                              "}\n"
                              "QPushButton:hover {\n"
                              "    background-color: transparent;\n"
                              "}\n"
                              "QToolTip {\n"
                              "    background-color: #222;\n"
                              "    color: white;\n"
                              "    border: 1px solid #444;\n"
                              "    padding: 4px;\n"
                              "    border-radius: 6px;\n"
                              "}"
                              )
            btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
            btn.setToolTip(self.playlist_select_tooltip)
            btn.setFixedHeight(30)
            btn.setFont(self.main_font)
            btn.clicked.connect(
                lambda checked, n=name: self.select_playlist(n)
            )

            frame_layout.addWidget(btn)
            rename_btn = QtWidgets.QPushButton()
            rename_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/dots-menu.png")))
            rename_btn.setFixedWidth(30)
            rename_btn.setIconSize(QtCore.QSize(16, 16))
            rename_btn.setStyleSheet("QPushButton{\n"
                                     "    border-radius: 5px;\n"
                                     "    background-color: transparent;\n"
                                     "    color: white;\n"
                                     "}\n"
                                     "QPushButton:hover {\n"
                                     "    background-color: transparent;\n"
                                     "}\n"
                                     "QToolTip {\n"
                                     "    background-color: #222;\n"
                                     "    color: white;\n"
                                     "    border: 1px solid #444;\n"
                                     "    padding: 4px;\n"
                                     "    border-radius: 6px;\n"
                                     "}")
            rename_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
            rename_btn.setFixedHeight(30)
            rename_btn.clicked.connect(lambda checked, n=name: show_popup(n))

            def show_popup(n):
                self.pl_popup = PlPopup(font=self.main_font, repeat_pl_t=self.repeat_pl_t,
                                        dont_repeat_pl_t=self.dont_repeat_pl_t, rename_t=self.rename_text, pl_name=n)

                pos = rename_btn.mapToGlobal(
                    QtCore.QPoint(
                        rename_btn.width(),
                        -self.pl_popup.sizeHint().height()
                    )
                )

                self.pl_popup.move(pos)
                self.pl_popup.show()

            frame_layout.addWidget(rename_btn)
            self.playlist_layout.addWidget(pl_frame)
        self.playlist_layout.addStretch()

    def refresh_tracks_display(self, animate=False):
        color = self.colors.get("islands_color")
        lost_tracks = []

        self.Tracks_frame.setUpdatesEnabled(False)
        self.tracks_layout.setEnabled(False)
        old_positions = {}
        if animate:
            for i in range(self.tracks_layout.count()):
                item = self.tracks_layout.itemAt(i)
                w = item.widget() if item else None
                track_path = getattr(w, "track_path", None) if w else None
                if track_path:
                    old_positions[track_path] = w.pos()

        while self.tracks_layout.count():
            item = self.tracks_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        playlist = self.playlists.get(self.current_playlist_name, [])
        self.tracks_layout.setEnabled(True)

        if not playlist:
            track_row = TrackFr()
            track_row.setStyleSheet(f"""
                QFrame {{
                    background-color: transparent;
                    border-radius: 5px;
                }}
            """)
            track_row.setFixedHeight(30)

            row_layout = QtWidgets.QHBoxLayout(track_row)
            row_layout.setContentsMargins(10, 0, 10, 0)

            label = QtWidgets.QLabel(self.nothing_to_display)
            label.setFont(QtGui.QFont("Arial", 16))
            label.setStyleSheet("color: white;")
            label.setAlignment(QtCore.Qt.AlignCenter)
            label.setFont(self.main_font)
            row_layout.addWidget(label)
            self.tracks_layout.addWidget(track_row)
            self.Tracks_frame.setUpdatesEnabled(True)
            self.Tracks_frame.viewport().update()
            return

        for pl in self.playlists.keys():
            for t in self.playlists[pl]:
                if t not in self.playlists["All"]:
                    self.playlists["All"].append(t)

        for index, path in enumerate(playlist):
            print("for")
            is_active = (path == self.current_track_path and 1)

            track_row = TrackFr()
            track_row.setAcceptDrops(True)
            track_row.setObjectName("track_row")
            track_row.setMouseTracking(True)

            if not os.path.exists(path):
                lost_tracks.append(path)

            track_row.track_path = path

            base_style = f"""QFrame {{background-color:{"#3c4259" if is_active else color};
                           border-radius: 5px;
                           border-top: 2px solid transparent;
                           }}"""
            hover_style = f"""QFrame {{background-color:{"#3c4259" if is_active else color};
                           border-radius: 5px;
                           border-top: 2px solid #7f8cff;
                           }}"""
            track_row._base_style = base_style

            def dragEnterEvent(event, row=track_row, hover_style=hover_style):
                if event.mimeData().hasText() and event.mimeData().text() != row.track_path:
                    row.setStyleSheet(hover_style)
                    event.acceptProposedAction()

            def dragLeaveEvent(event, row=track_row):
                row.setStyleSheet(row._base_style)

            def dropEvent(event, target_path=path, row=track_row):
                source_path = event.mimeData().text()

                row.setStyleSheet(row._base_style)

                if source_path == target_path:
                    return

                playlist = self.playlists[self.current_playlist_name]

                old_index = playlist.index(source_path)
                new_index = playlist.index(target_path)

                track = playlist.pop(old_index)
                playlist.insert(new_index, track)

                self.save_data()
                self.rtd_signal.emit()

                event.acceptProposedAction()

            track_row.dragEnterEvent = dragEnterEvent
            track_row.dragLeaveEvent = dragLeaveEvent
            track_row.dropEvent = dropEvent

            track_row.setFixedHeight(30)
            track_row.setStyleSheet(base_style)

            row_layout = QtWidgets.QHBoxLayout(track_row)
            row_layout.setContentsMargins(10, 0, 10, 0)

            if os.path.exists(path):

                def show_popup(path):
                    self.del_popup = DeletePopup(font=self.main_font,
                                                 delete_from_playlist_t=self.delete_from_playlist_t,
                                                 delete_from_drive_t=self.delete_from_drive_t, del_path=path)

                    pos = del_btn.mapToGlobal(
                        QtCore.QPoint(
                            del_btn.width(),
                            -self.del_popup.sizeHint().height()
                        )
                    )

                    self.del_popup.move(pos)
                    self.del_popup.show()

                move_btn = DragButton(path, self, row=track_row)
                move_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/move.png")))
                move_btn.setIconSize(QtCore.QSize(15, 15))
                move_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
                move_btn.setFixedWidth(15)
                move_btn.setFixedHeight(15)
                move_btn.setObjectName("move_btn")
                move_btn.setToolTip(self.move_tooltip)
                move_btn.pressed.connect(self.check_for_shuffle)

                row_layout.addWidget(move_btn)

                icon_btn = QtWidgets.QPushButton()
                icon_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/plus-in-box.png")))

                is_icon = False

                if self.icons.get(path):
                    icon_btn.setIcon(QtGui.QIcon(self.icons.get(path)))
                    is_icon = True
                icon_btn.setIconSize(QtCore.QSize(15, 15))
                icon_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
                icon_btn.setFixedWidth(15)
                icon_btn.setFixedHeight(15)
                icon_btn.setObjectName("move_btn")
                icon_btn.setToolTip(self.icon_pick_tooltip)
                icon_btn.clicked.connect(lambda checked, p=path, isi=is_icon: self.change_track_icon(p, isi))

                track_name = os.path.basename(path)
                track_name = os.path.splitext(track_name)
                track_name = track_name[0]

                row_layout.addWidget(icon_btn)

                btn = QtWidgets.QPushButton(f"{track_name}")
                btn.setObjectName("btn")
                btn.setToolTip(self.select_track_tooltip)
                btn.setFixedHeight(30)
                btn.setFixedWidth(388)
                btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
                btn.setFont(self.main_font)
                btn.clicked.connect(
                    lambda checked, p=path: self.set_active_track(p)
                )

                row_layout.addWidget(btn)

                url = self.links.get(path)
                if url:
                    link_btn = QtWidgets.QPushButton()
                    link_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/link.png")))
                    link_btn.setFixedWidth(30)
                    link_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
                    link_btn.setObjectName("link_btn")
                    link_btn.setToolTip(self.link_tooltip)
                    link_btn.setFixedHeight(30)
                    link_btn.clicked.connect(
                        lambda checked, u=url: self.open_info_window(u)
                    )

                del_btn = QtWidgets.QPushButton()
                del_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/bin.png")))
                del_btn.setIconSize(QtCore.QSize(20, 20))
                del_btn.setFixedWidth(30)
                del_btn.setFixedHeight(30)
                del_btn.setObjectName("del_btn")
                del_btn.setToolTip(self.delete_track_tooltip)
                del_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
                del_btn.clicked.connect(
                    lambda checked, p=path: show_popup(p)
                )

                ren_btn = QtWidgets.QPushButton()
                ren_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/pen.png")))
                ren_btn.setIconSize(QtCore.QSize(20, 20))
                ren_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
                ren_btn.setFixedWidth(30)
                ren_btn.setFixedHeight(30)
                ren_btn.setObjectName("ren_btn")
                ren_btn.setToolTip(self.rename_tooltip)
                ren_btn.clicked.connect(
                    lambda checked, p=path: self.rename_track(p)
                )
                buttons_widget = QtWidgets.QWidget()
                buttons_layout = QtWidgets.QHBoxLayout(buttons_widget)

                buttons_layout.setContentsMargins(0, 0, 0, 0)
                buttons_layout.setSpacing(0)
                if url:
                    buttons_layout.addWidget(link_btn)
                buttons_layout.addWidget(del_btn)
                buttons_layout.addWidget(ren_btn)

                opacity = QtWidgets.QGraphicsOpacityEffect(buttons_widget)
                buttons_widget.setGraphicsEffect(opacity)

                opacity.setOpacity(0)
                row_layout.addWidget(buttons_widget)

                fade_in = QtCore.QPropertyAnimation(opacity, b"opacity")
                fade_in.setDuration(100)
                fade_in.setStartValue(0)
                fade_in.setEndValue(1)

                fade_out = QtCore.QPropertyAnimation(opacity, b"opacity")
                fade_out.setDuration(100)
                fade_out.setStartValue(1)
                fade_out.setEndValue(0)

                track_row.fade_in = fade_in
                track_row.fade_out = fade_out

                self.tracks_layout.addWidget(track_row)

                def enterEvent(event,
                               widget=buttons_widget,
                               fade_in=fade_in,
                               fade_out=fade_out):

                    fade_out.stop()

                    widget.show()

                    fade_in.stop()
                    fade_in.setStartValue(widget.graphicsEffect().opacity())
                    fade_in.setEndValue(1)
                    fade_in.start()

                def leaveEvent(event,
                               widget=buttons_widget,
                               fade_in=fade_in,
                               fade_out=fade_out):

                    fade_in.stop()

                    fade_out.stop()
                    fade_out.setStartValue(widget.graphicsEffect().opacity())
                    fade_out.setEndValue(0)
                    fade_out.start()

                track_row.enterEvent = enterEvent
                track_row.leaveEvent = leaveEvent

        self.tracks_layout.addStretch()
        self.Tracks_frame.setUpdatesEnabled(True)
        self.Tracks_frame.viewport().update()

        if animate and old_positions:
            self.tracks_layout.activate()

            self._row_animations = []

            for i in range(self.tracks_layout.count()):
                item = self.tracks_layout.itemAt(i)
                w = item.widget() if item else None
                track_path = getattr(w, "track_path", None) if w else None
                if not track_path or track_path not in old_positions:
                    continue

                start_pos = old_positions[track_path]
                end_pos = w.pos()

                if start_pos == end_pos:
                    continue

                w.move(start_pos)

                anim = QtCore.QPropertyAnimation(w, b"pos", self)
                anim.setDuration(220)
                anim.setStartValue(start_pos)
                anim.setEndValue(end_pos)
                anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)
                anim.start(QtCore.QAbstractAnimation.DeleteWhenStopped)

                self._row_animations.append(anim)

        if lost_tracks:
            print(lost_tracks)
            dialog = QtWidgets.QMessageBox(self)
            dialog.setWindowTitle("Warning")
            dialog.setText(f"{self.warning_lost_tracks}\n"
                           f"{self.lost_tracks_t}  {lost_tracks}\n"
                           f"{self.lost_tracks_exp}\n"
                           f"{self.manually_adding}")
            del_track_btn = dialog.addButton(self.dont_show_again_t, QtWidgets.QMessageBox.ActionRole)
            dialog.setMinimumSize(500, 300)
            dialog.exec_()

            if dialog.clickedButton() == del_track_btn:
                print(lost_tracks)
                dialog.destroy()
                self.playlists[self.current_playlist_name] = [track for track in
                                                              self.playlists[self.current_playlist_name]
                                                              if track not in lost_tracks]
                self.save_data()

    def change_track_icon(self, p, is_icon):
        if is_icon:
            d = QtWidgets.QMessageBox()
            d.setWindowTitle("")
            d.setText(f"{self.current_icon_path_t} {os.path.basename(self.icons[p])}\n")

            change_btn = d.addButton(self.change_icon_t, QtWidgets.QMessageBox.ActionRole)
            del_btn = d.addButton(self.delete_icon_t, QtWidgets.QMessageBox.ActionRole)
            d.addButton(self.cancel_t, QtWidgets.QMessageBox.ActionRole)

            d.exec_()

            if d.clickedButton() == del_btn:
                self.icons.pop(p)
                self.save_icons()
                self.refresh_tracks_display()
                d.destroy()
            elif d.clickedButton() == change_btn:
                self.change_icon_final(p)
                d.destroy()
            else:
                d.destroy()
        else:
            self.change_icon_final(p)

    def change_icon_final(self, p):
        QtWidgets.QMessageBox.information(self, self.change_icon_t, f"{self.recommended_size_t} 128x128.", )
        icon_path = QtWidgets.QFileDialog.getOpenFileName(self, self.open_image_t, "",
                                                          "PNG Files (*.png);;All Files (*)")
        if not icon_path: return
        for truePath in icon_path:
            if os.path.isfile(truePath):
                bn = os.path.basename(truePath)
                if build_os == "Darwin":
                    if os.path.exists(os.path.join(f"/Users/{username}/Afory/icons/", bn)): bn += "1"
                    shutil.copy2(truePath, os.path.join(f"/Users/{username}/Afory/icons/", bn))
                    self.icons[p] = os.path.join(f"/Users/{username}/Afory/icons/", bn)
                else:
                    if os.path.exists(os.path.join(f"C:/Users/{username}/Afory/icons/", bn)): bn += "1"
                    shutil.copy2(truePath, os.path.join(f"C:/Users/{username}/Afory/icons/", bn))
                    self.icons[p] = os.path.join(f"C:/Users/{username}/Afory/icons/", bn)
                self.save_icons()
                self.refresh_tracks_display()

    def check_for_shuffle(self):
        if self.is_shuffle:
            d = QtWidgets.QMessageBox(self)
            d.setWindowTitle(self.warning)
            d.setText(f"{self.shuffle_warn}\n{self.shuffle_warn2}\n{self.shuffle_warn3}")
            btn1 = d.addButton(self.btn_make_pl_normal_t, QtWidgets.QMessageBox.ActionRole)
            btn2 = d.addButton(self.make_change_anyway_t, QtWidgets.QMessageBox.ActionRole)
            d.addButton(self.cancel_t, QtWidgets.QMessageBox.ActionRole)
            d.exec_()

            if d.clickedButton() == btn1:
                d.destroy()
                self.make_pl_first_form()
            elif d.clickedButton() == btn2:
                d.destroy()
                self.is_shuffle = False

    def make_pl_first_form(self):
        self.current_playlist = self.playlists[self.current_playlist_name]
        self.playlists = self.load_data()
        self.is_shuffle = False
        self.refresh_tracks_display()

    def select_playlist(self, name):
        self.current_playlist_name = name
        self.label_current_playlist.setText(name)
        self.update_playlist_menu()
        self.refresh_tracks_display()

    def shuffle_current_playlist(self):
        self.current_playlist = self.playlists[self.current_playlist_name]
        random.shuffle(self.current_playlist)
        self.is_shuffle = True
        self.refresh_tracks_display()

    def rename_playlist_dialog(self, old_name):
        if old_name == "All":
            return
        dialog = QtWidgets.QInputDialog(self)
        dialog.setWindowTitle(self.renaming_text)
        dialog.setLabelText(self.new_name)
        dialog.setFixedSize(287, 100)

        bg = self.colors.get("bg_color")

        dialog.setStyleSheet(f"""
        QInputDialog {{
            background-color: {bg};
            color: #ffffff;
            font-size: 13px;
        }}

        QLabel {{
            color: #f0f0f0;
            font-size: 13px;
            background: transparent;
        }}

        QLineEdit {{
            background-color: #2b2b2b;
            color: white;
            border: 1px solid #444444;
            border-radius: 8px;
            padding: 6px 10px;
            selection-background-color: #3d7eff;
            selection-color: white;
        }}

        QLineEdit:focus {{
            border: 1px solid #4d8dff;
        }}

        QSpinBox,
        QDoubleSpinBox {{
            background-color: #2b2b2b;
            color: white;
            border: 1px solid #444444;
            border-radius: 8px;
            padding: 5px;
        }}

        QComboBox {{
            background-color: #2b2b2b;
            color: white;
            border: 1px solid #444444;
            border-radius: 8px;
            padding: 5px 10px;
        }}

        QComboBox::drop-down {{
            border: none;
            width: 24px;
        }}

        QComboBox QAbstractItemView {{
            background-color: #252525;
            color: white;
            border: 1px solid #444;
            selection-background-color: #3d7eff;
        }}

        QPushButton {{
            background-color: #3d7eff;
            color: white;
            border: none;
            border-radius: 8px;
            padding: 6px 18px;
            min-width: 80px;
        }}

        QPushButton:hover {{
            background-color: #5a93ff;
        }}

        QPushButton:pressed {{
            background-color: #2f66d8;
        }}

        QPushButton:disabled {{
            background-color: #444444;
            color: #888888;
        }}
        """)

        dialog.setTextValue(old_name)

        true = dialog.exec_()
        if true:
            new_name = dialog.textValue()
        else:
            return

        if new_name and new_name != old_name:
            if new_name in self.playlists:
                QtWidgets.QMessageBox.information(self, f"{self.warning}", f"{self.playlist_already_exists}")
                return
            self.playlists[new_name] = self.playlists.pop(old_name)
            if self.current_playlist_name == old_name:
                self.current_playlist_name = new_name
            self.save_data()
            self.update_playlist_menu()
            self.refresh_tracks_display()

    def add_playlist(self):
        dialog = QtWidgets.QInputDialog(self)
        dialog.setWindowTitle(self.new_playlist_nop)
        dialog.setLabelText(self.enter_playlist_name)
        dialog.setFixedSize(287, 100)

        bg = self.colors.get("bg_color")

        dialog.setStyleSheet(f"""
        QInputDialog {{
            background-color: {bg};
            color: #ffffff;
            font-size: 13px;
        }}

        QLabel {{
            color: #f0f0f0;
            font-size: 13px;
            background: transparent;
        }}

        QLineEdit {{
            background-color: #2b2b2b;
            color: white;
            border: 1px solid #444444;
            border-radius: 8px;
            padding: 6px 10px;
            selection-background-color: #3d7eff;
            selection-color: white;
        }}

        QLineEdit:focus {{
            border: 1px solid #4d8dff;
        }}

        QSpinBox,
        QDoubleSpinBox {{
            background-color: #2b2b2b;
            color: white;
            border: 1px solid #444444;
            border-radius: 8px;
            padding: 5px;
        }}

        QComboBox {{
            background-color: #2b2b2b;
            color: white;
            border: 1px solid #444444;
            border-radius: 8px;
            padding: 5px 10px;
        }}

        QComboBox::drop-down {{
            border: none;
            width: 24px;
        }}

        QComboBox QAbstractItemView {{
            background-color: #252525;
            color: white;
            border: 1px solid #444;
            selection-background-color: #3d7eff;
        }}

        QPushButton {{
            background-color: #3d7eff;
            color: white;
            border: none;
            border-radius: 8px;
            padding: 6px 18px;
            min-width: 80px;
        }}

        QPushButton:hover {{
            background-color: #5a93ff;
        }}

        QPushButton:pressed {{
            background-color: #2f66d8;
        }}

        QPushButton:disabled {{
            background-color: #444444;
            color: #888888;
        }}
        """)

        true = dialog.exec_()
        if true:
            name = dialog.textValue()
        else:
            return

        if name:
            if name in self.playlists:
                QtWidgets.QMessageBox.information(self, f"{self.warning}", f"{self.playlist_already_exists}")
            else:
                self.playlists[name] = []
                self.save_data()
                self.update_playlist_menu()

    def delete_playlist(self):
        if self.current_playlist_name == "All":
            QtWidgets.QMessageBox.information(self, self.error, self.cant_delete_main)
            return

        reply = QtWidgets.QMessageBox.question(
            self,
            self.deleting,
            f"{self.delete_playlist_t} '{self.current_playlist_name}'?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No
        )

        if reply == QtWidgets.QMessageBox.Yes:
            del self.playlists[self.current_playlist_name]
            self.current_playlist_name = "All"
            self.save_data()
            self.update_playlist_menu()
            self.select_playlist("All")

    def start_repeat_playlist(self):
        self.pl_repeat = True

    def stop_repeat_playlist(self):
        self.pl_repeat = False

    def open_info_window(self, url):
        self.info_window = InfoWindow(
            url=url,
            track_url_t=self.track_url_t,
            source_url_t=self.source_url_t,
            open_in_browser_t=self.open_in_browser_t,
            copy_t=self.copy_t,
            copy_callback=self.copy_to_clipboard,
            font=self.main_font,
            parent=self
        )
        self.info_window.show()

    def copy_to_clipboard(self, text):
        clipboard = QtWidgets.QApplication.clipboard()
        clipboard.setText(text)

    def rename_track(self, old_path):
        if self.is_shuffle:
            self.check_for_shuffle()
            return
        if old_path == self.current_track_path:
            QtWidgets.QMessageBox.information(self, self.error, self.cant_rename_when_use)
            return

        old_name = os.path.basename(old_path)

        bg = self.colors.get("bg_color")

        dialog = QtWidgets.QInputDialog(self)
        dialog.setFixedSize(287, 100)
        dialog.setStyleSheet(f"""
        QInputDialog {{
            background-color: {bg};
            color: #ffffff;
            font-size: 13px;
        }}

        QLabel {{
            color: #f0f0f0;
            font-size: 13px;
            background: transparent;
        }}

        QLineEdit {{
            background-color: #2b2b2b;
            color: white;
            border: 1px solid #444444;
            border-radius: 8px;
            padding: 6px 10px;
            selection-background-color: #3d7eff;
            selection-color: white;
        }}

        QLineEdit:focus {{
            border: 1px solid #4d8dff;
        }}

        QSpinBox,
        QDoubleSpinBox {{
            background-color: #2b2b2b;
            color: white;
            border: 1px solid #444444;
            border-radius: 8px;
            padding: 5px;
        }}

        QComboBox {{
            background-color: #2b2b2b;
            color: white;
            border: 1px solid #444444;
            border-radius: 8px;
            padding: 5px 10px;
        }}

        QComboBox::drop-down {{
            border: none;
            width: 24px;
        }}

        QComboBox QAbstractItemView {{
            background-color: #252525;
            color: white;
            border: 1px solid #444;
            selection-background-color: #3d7eff;
        }}

        QPushButton {{
            background-color: #3d7eff;
            color: white;
            border: none;
            border-radius: 8px;
            padding: 6px 18px;
            min-width: 80px;
        }}

        QPushButton:hover {{
            background-color: #5a93ff;
        }}

        QPushButton:pressed {{
            background-color: #2f66d8;
        }}

        QPushButton:disabled {{
            background-color: #444444;
            color: #888888;
        }}
        """)
        dialog.setWindowTitle(self.renaming_text)
        dialog.setLabelText(self.new_name)

        dialog.setTextValue(old_name)

        true = dialog.exec_()
        if true:
            new_name = dialog.textValue()
        else:
            return

        if new_name and new_name != old_name:
            if not new_name.lower().endswith(".mp3"):
                new_name += ".mp3"
            if "/" in new_name or "*" in new_name or ":" in new_name or ";" in new_name or "," in new_name or "'" in new_name or '"' in new_name or "\\" in new_name or "|" in new_name or "?" in new_name:
                QtWidgets.QMessageBox.information(self, "Error", f'{self.cant_rename_with_these_sym}\n* ? \\ | < > " : ,')
                return

            new_path = os.path.join(os.path.dirname(old_path), new_name)
            try:
                if mixer.music.get_busy():
                    mixer.music.stop()
                os.rename(old_path, new_path)
                if old_path in self.links:
                    self.links[new_path] = self.links.pop(old_path)
                    self.save_links()
                if old_path in self.icons:
                    self.icons[new_path] = self.icons.pop(old_path)
                    self.save_icons()
                for pl_name in self.playlists:
                    self.playlists[pl_name] = [
                        new_path if track == old_path else track
                        for track in self.playlists[pl_name]
                    ]

                self.save_data()
                self.refresh_tracks_display()

            except OSError as e:
                QtWidgets.QMessageBox.information(self, f"{self.error}", f"Error while renaming: {e}")

    def set_active_track(self, path):
        if self.is_played or self.is_paused:
            self.is_paused = False
            self.stop_music()

            QtCore.QTimer.singleShot(
                100,
                lambda: self._continue_set_active_track(path)
            )

            return

        self._continue_set_active_track(path)

    def _continue_set_active_track(self, path):
        self.play_pause_btn.setIcon(
            QtGui.QIcon(
                resource_path("assets/icons/pause-button.png")
            )
        )
        self.current_track_path = path
        if not os.path.exists(path):
            self.current_track_path = None
            return
        try:
            audio = MP3(path)
            self.length = int(audio.info.length) * 1000
            self.seekbar.track_length_ms = self.length
            self.view_length = self.length // 1000
            self.current_track_name = os.path.basename(path)
            self.current_playlist = self.playlists.get(
                self.current_playlist_name,
                []
            )
            self.current_index = self.current_playlist.index(
                self.current_track_path
            )
            track_name = os.path.basename(path)
            track_name = os.path.splitext(track_name)
            track_name = track_name[0]
            self.current_track_label.setText(
                track_name
            )
        except Exception as e:
            print(e)
            return
        self.play_music()
        self.refresh_tracks_display()

    def toggle_play_pause(self):
        if self.current_track_path:
            if mixer.music.get_busy() and not self.is_paused:
                self.play_pause_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/play-button.png")))
                self.play_pause_btn.setIconSize(QtCore.QSize(30, 30))
                self.pause_music()
            else:
                self.play_pause_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/pause-button.png")))
                self.play_pause_btn.setIconSize(QtCore.QSize(30, 30))
                self.play_music()

    def add_local_file(self):
        if self.is_shuffle:
            self.check_for_shuffle()
            return
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self,
            "Select mp3",
            "",
            "MP3 Files (*.mp3);;All Files (*)"
        )
        if paths:
            for p in paths:
                if p.lower().endswith(".mp3"):
                    self.playlists[self.current_playlist_name].append(p)
            self.save_data()
            self.refresh_tracks_display()

    def delete_from_playlist(self, path):
        if self.is_shuffle:
            self.check_for_shuffle()
            return
        if path == self.current_track_path:
            QtWidgets.QMessageBox.information(self, self.error, self.cant_delete_when_use)
            return

        if not path in self.playlists[self.current_playlist_name]:
            return

        reply = QtWidgets.QMessageBox.question(
            self,
            self.deleting,
            f"{self.are_you_sure_delete_track} '{os.path.basename(path)}'?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No
        )

        if reply == QtWidgets.QMessageBox.Yes:
            self.playlists[self.current_playlist_name].remove(path)
            self.save_data()
            self.refresh_tracks_display()
            self.current_track_label.setText(self.track_deleted)
            QtCore.QTimer.singleShot(1500, self.update_current_track_label)

    def delete_current_track(self, path):
        if self.is_shuffle:
            self.check_for_shuffle()
            return
        if path == self.current_track_path:
            QtWidgets.QMessageBox.information(self, self.error, self.cant_delete_when_use)
            return
        current_track = os.path.basename(path)
        if not path in self.playlists[self.current_playlist_name]:
            return

        reply = QtWidgets.QMessageBox.question(
            self,
            self.deleting,
            f"{self.are_you_sure_delete_track} '{current_track}'?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No
        )

        if reply == QtWidgets.QMessageBox.Yes:
            try:
                self.playlists[self.current_playlist_name].remove(path)
                os.remove(path)
                self.save_data()
                self.refresh_tracks_display()
                self.current_track_label.setText(self.track_deleted)
                QtCore.QTimer.singleShot(1500, self.update_current_track_label)

            except Exception as e:
                QtWidgets.QMessageBox.information(self, "Error", f"ERROR: {e}")

    def set_previous(self):
        if not self.current_playlist: return
        try:
            self.next_track = self.current_playlist[self.current_index - 1]
            self.set_active_track(self.next_track)
        except:
            return

    def set_next(self):
        if not self.current_playlist: return
        try:
            self.next_track = self.current_playlist[self.current_index + 1]
            self.set_active_track(self.next_track)
        except:
            return

    def set_track_loop(self):
        self.loop = True
        self.repeat_btn.clicked.connect(self.del_track_loop)
        self.repeat_btn.setText(f" {self.dont_repeat}")

    def del_track_loop(self):
        self.loop = False
        self.repeat_btn.clicked.connect(self.set_track_loop)
        self.repeat_btn.setText(f" {self.loop_text}")

    def play_music(self):
        if not self.is_paused:
            if self.current_track_path:
                mixer.music.load(self.current_track_path)
                mixer.music.play()
                self.is_played = True
                self.is_stopped = False
                self.is_paused = False
        elif self.is_paused:
            self.is_played = True
            self.is_stopped = False
            mixer.music.unpause()
            self.is_paused = False

    def start_loop(self):
        self.current_length = mixer.music.get_pos() + self.current_music_num
        self.current_view_length = self.current_length // 1000
        self.seekbar.setValue(
            int(self.current_length / self.length * 10000)
        )

        if self.is_stopped:
            self.is_played = False
        elif self.is_paused:
            self.current_track_label_2.setText(
                f"{int(self.current_view_length) // 60:02d}:{int(self.current_view_length) % 60:02d} / {self.view_length // 60:02d}:{self.view_length % 60:02d}")
        elif not mixer.music.get_busy():
            self.current_track_label_2.setText(
                f"{int(self.current_view_length) // 60:02d}:{int(self.current_view_length) % 60:02d} / {self.view_length // 60:02d}:{self.view_length % 60:02d}")
            print("next play")
            self.play_next_track()
        elif not self.current_length == self.length:
            self.current_track_label_2.setText(
                f"{int(self.current_view_length) // 60:02d}:{int(self.current_view_length) % 60:02d} / {self.view_length // 60:02d}:{self.view_length % 60:02d}")

    def set_music_to_current_slide_pos(self, value):
        if self.is_stopped:
            return
        elif self.is_paused:
            return
        else:
            self.current_music_num = value / 10000 * self.length
            mixer.music.play(start=self.current_music_num // 1000)

    def update_current_track_label(self):
        if self.current_track_path:
            name = os.path.basename(self.current_track_path)
            name = os.path.splitext(name)[0]
        else:
            name = self.track_not_selected
        self.current_track_label.setText(str(name))

    def play_next_track(self):
        next_track = self.current_playlist[self.current_index]
        if not self.current_playlist:
            return
        if self.loop:
            if next_track not in self.current_playlist:
                return
            self.current_music_num = 0
            self.current_length = 0
            self.set_active_track(next_track)
            return

        max_index = len(self.current_playlist)

        if self.current_index + 1 >= max_index:
            self.end_playlist_ui()
        else:
            next_track = self.current_playlist[self.current_index + 1]
            if next_track not in self.current_playlist:
                return
            self.current_music_num = 0
            self.current_length = 0
            self.set_active_track(next_track)

    def end_playlist_ui(self):
        self.current_track_label_2.setText(self.playlist_ended)
        self.current_track_label.setText(self.track_not_selected)
        self.play_pause_btn.setIcon(QtGui.QIcon(resource_path("assets/icons/play-button.png")))
        self.is_stopped = True
        self.current_music_num = 0
        self.current_length = 0
        self.current_track_path = None
        if self.pl_repeat:
            nt = self.current_playlist[0]
            self.set_active_track(nt)
        self.refresh_tracks_display()

    def stop_music(self):
        self.is_stopped = True
        mixer.music.stop()
        self.current_track_label_2.setText(self.playback_stopped)
        self.current_length = 0
        self.current_music_num = 0
        print("stop")

    def pause_music(self):
        mixer.music.pause()
        self.is_paused = True
        print("pause")

    def download_youtube(self):
        if self.is_shuffle:
            self.check_for_shuffle()
            return

        bg = self.colors.get("bg_color")
        dialog = QtWidgets.QInputDialog(self)
        dialog.setStyleSheet(f"""
QInputDialog {{
    background-color: {bg};
    color: #ffffff;
    font-size: 13px;
}}

QLabel {{
    color: #f0f0f0;
    font-size: 13px;
    background: transparent;
}}

QLineEdit {{
    background-color: #2b2b2b;
    color: white;
    border: 1px solid #444444;
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: #3d7eff;
    selection-color: white;
}}

QLineEdit:focus {{
    border: 1px solid #4d8dff;
}}

QSpinBox,
QDoubleSpinBox {{
    background-color: #2b2b2b;
    color: white;
    border: 1px solid #444444;
    border-radius: 8px;
    padding: 5px;
}}

QComboBox {{
    background-color: #2b2b2b;
    color: white;
    border: 1px solid #444444;
    border-radius: 8px;
    padding: 5px 10px;
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: #252525;
    color: white;
    border: 1px solid #444;
    selection-background-color: #3d7eff;
}}

QPushButton {{
    background-color: #3d7eff;
    color: white;
    border: none;
    border-radius: 8px;
    padding: 6px 18px;
    min-width: 80px;
}}

QPushButton:hover {{
    background-color: #5a93ff;
}}

QPushButton:pressed {{
    background-color: #2f66d8;
}}

QPushButton:disabled {{
    background-color: #444444;
    color: #888888;
}}
""")
        dialog.setWindowTitle(self.web_download_tooltip)
        dialog.setLabelText(self.supported_links)

        if not dialog.exec_():
            return

        url = dialog.textValue()
        self.current_track_label.setText(self.finding_browsers_t)
        self.download_youtube_main(url)

    def get_cookiefile_output_path(self):
        return resource_path("assets/cookies_generated.txt")

    def start_cookiefile_generation(self):
        # Не запускаем повторно, если генерация уже идёт (например, стартовый
        # вызов ещё не завершился, а пользователь уже нажал "скачать").
        if self.cookiefile_worker and self.cookiefile_worker.process and self.cookiefile_worker.process.is_alive():
            return

        print("[cookies] Generating cookiefile in background...")
        self.cookiefile_worker = CookieFileWorker(self.get_cookiefile_output_path())
        self.cookiefile_worker.finished.connect(self.on_cookiefile_generated)
        self.cookiefile_worker.error.connect(self.on_cookiefile_error)
        self.cookiefile_worker.run()

    def on_cookiefile_generated(self, path):
        if path:
            self.cookiefile_path = path
            self.cookiefile_ready = True
            print(f"[cookies] cookiefile ready: {path}")
        else:
            self.cookiefile_ready = False
            print("[cookies] cookiefile generation failed: no youtube login found in any browser")

        self._resume_pending_download(success=self.cookiefile_ready)

    def on_cookiefile_error(self, err):
        self.cookiefile_ready = False
        print(f"[cookies] cookiefile generation error: {err}")
        self._resume_pending_download(success=False, error=err)

    def _resume_pending_download(self, success, error=None):
        if not self.pending_download_url:
            return

        url, self.pending_download_url = self.pending_download_url, None

        if success:
            self.start_download_with_cookiefile(url)
        elif error:
            QtWidgets.QMessageBox.critical(self, "Cookie check error", error)
            self.web_download_btn.setEnabled(True)
            self.update_current_track_label()
        else:
            QtWidgets.QMessageBox.information(self, "", f"{self.no_login_error1}\n{self.browsers_t}\n{self.no_login_error2}")
            self.web_download_btn.setEnabled(True)
            self.update_current_track_label()

    def download_youtube_main(self, url):
        print("download_main")

        if not self.get_ytdlp_opts():
            QtWidgets.QMessageBox.information(self, "Warning", "WARNING: ydlopts.txt file not found.\n"
                                                               "If you deleted this file by accident, please download it here:\n"
                                                               "MacOS: https://github.com/ThirdTusa/Afory/blob/main/ydlopts.txt\n"
                                                               "Windows: https://github.com/ThirdTusa/Afory/blob/main/ydlopts_win.txt\n"
                                                               "And store it exactly here: \n"
                                                               f"MacOS: /Applications/Afory.app/Contents/MacOS/assets/ydlopts.txt\n"
                                                               f"Windows: C:/Users/{username}/Appdata/local/AforyApp/assets/ydlopts_win.txt\n")
            return
        if self.cookiefile_ready and self.cookiefile_path and os.path.exists(self.cookiefile_path):
            self.start_download_with_cookiefile(url)
            return
        self.pending_download_url = url
        self.web_download_btn.setEnabled(False)
        self.current_track_label.setText(self.finding_browsers_t)

        self.start_cookiefile_generation()

    def start_download_with_cookiefile(self, url):
        ydl_opts = self.get_ytdlp_opts()
        ydl_opts['cookiefile'] = self.cookiefile_path
        print(ydl_opts)

        self.web_download_btn.setEnabled(False)

        self.download_manager.add(
            url,
            ydl_opts,
            self.track_loading,
            callbacks={
                "finished": self.on_download_finished,
                "error": self.on_download_error,
                "log": self.on_progress
            }
        )

    def on_download_error(self, err):
        QtWidgets.QMessageBox.critical(self, "Download error", err)
        QtCore.QTimer.singleShot(1500, self.update_current_track_label)
        self.web_download_btn.setEnabled(True)

    def get_ytdlp_opts(self):
        if not os.path.exists(resource_path("assets/ydlopts.txt")) and build_os == "Darwin":
            return None
        if not os.path.exists(resource_path("assets/ydlopts_win.txt")) and build_os != "Darwin":
            return None
        if build_os == "Darwin":
            file = resource_path("assets/ydlopts.txt")
        else:
            file = resource_path("assets/ydlopts_win.txt")

        with open(file, "r", encoding="utf-8") as f:
            content = f.read()
        config = eval(content)
        return config

    def get_browser(self):
        if os.path.exists(resource_path("assets/browser.txt")):
            try:
                with open(resource_path("assets/browser.txt"), "r", encoding="utf-8") as f:
                    return str(f.read().strip())
            except:
                return None
        return None

    def on_download_finished(self, final_mp3, url):
        self.playlists[self.current_playlist_name].append(final_mp3)
        self.links[final_mp3] = url

        self.save_data()
        self.save_links()
        self.refresh_tracks_display()

        self.current_track_label.setText(self.done)
        QtCore.QTimer.singleShot(1500, self.update_current_track_label)
        self.web_download_btn.setEnabled(True)

    def on_progress(self, percent):
        self.current_track_label.setText(f"{self.track_loading} {percent}")

    def settings_open(self):
        self.settings_win = QtWidgets.QDialog(self)
        self.settings_win.setWindowTitle(self.settings_op)
        self.settings_win.setObjectName("Settings")
        self.settings_win.resize(450, 660)
        self.settings_win.setLayoutDirection(QtCore.Qt.LeftToRight)
        self.settings_win.setModal(True)
        self.settings_win.setWindowFlags(
            QtCore.Qt.Window |
            QtCore.Qt.CustomizeWindowHint |
            QtCore.Qt.WindowCloseButtonHint |
            QtCore.Qt.WindowMinimizeButtonHint
        )
        bg = self.colors.get("bg_color")
        self.settings_win.setStyleSheet("QPushButton{\n"
                                        "    border-radius: 15px;\n"
                                        "    background-color: #32323c;\n"
                                        "    color: white;\n"
                                        "}\n"
                                        "QPushButton:hover {\n"
                                        "    background-color: #444452;\n"
                                        "}\n"
                                        "QToolTip {\n"
                                        "    background-color: #222;\n"
                                        "    color: white;\n"
                                        "    border: 1px solid #444;\n"
                                        "    padding: 4px;\n"
                                        "    border-radius: 6px;\n"
                                        "}"
                                        "QDialog {"
                                        f"    background-color: {bg}"
                                        "}"
                                        )
        self.setup_settings_ui()
        self.settings_win.show()

    def setup_settings_ui(self):
        self.text_color = self.colors.get("text_color")

        self.theme_menu = QtWidgets.QComboBox(self.settings_win)
        self.theme_menu.setGeometry(QtCore.QRect(120, 40, 201, 31))
        self.theme_menu.setStyleSheet("")
        self.theme_menu.setCurrentText("")
        self.theme_menu.setObjectName("theme_menu")
        self.theme_menu.addItems(QtGui.QFontDatabase().families())
        self.theme_menu.setCurrentText(self.settings.get("font"))
        self.theme_menu.currentTextChanged.connect(self.change_font)
        self.theme_menu.setView(QtWidgets.QListView())
        self.theme_menu.view().setSpacing(6)
        self.theme_menu.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.theme_menu.setStyleSheet("""
    QComboBox {
        background-color: #2b2b2b;
        color: #F2F5FA;
        border: 2px solid #3d3d3d;
        border-radius: 15px;
        padding: 7px 12px;
        padding-right: 32px;
        font-size: 14px;
    }

    QComboBox:hover {
        background-color: #32323c;
        border-color: #7476a0;
    }

    QComboBox:focus {
        border: 2px solid #7476a0;
    }

    QComboBox::drop-down {
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 30px;
        border: none;
        background: transparent;
    }

    QComboBox QAbstractItemView {
        background-color: #161B25;
        color: #F2F5FA;
        border: 1px solid #303846;
        border-radius: 10px;
        padding: 5px;
        outline: none;
        selection-background-color: #2563EB;
        selection-color: white;
    }

    QComboBox QAbstractItemView::item {
        padding: 8px 10px;
        border-radius: 6px;
        background-color: transparent;
    }

    QComboBox QAbstractItemView::item:hover {
        background-color: #7476a0;
        color: white;
    }

    QComboBox QAbstractItemView::item:selected {
        background-color: #7476a0;
        color: white;
    }
""")

        self.theme_label = QtWidgets.QLabel(self.settings_win)
        self.theme_label.setGeometry(QtCore.QRect(10, 10, 421, 20))
        self.theme_label.setStyleSheet(f"color: {self.text_color}")
        self.theme_label.setAlignment(QtCore.Qt.AlignCenter)
        self.theme_label.setObjectName("theme_label")
        self.theme_label.setFont(self.main_font)

        self.font_size_menu = QtWidgets.QComboBox(self.settings_win)
        self.font_size_menu.setGeometry(QtCore.QRect(120, 100, 201, 31))
        self.font_size_menu.setStyleSheet("")
        self.font_size_menu.setCurrentText("")
        self.font_size_menu.setObjectName("font_size_select")
        self.font_size_menu.addItems(
            ["2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16", "18", "20", "22", "24",
             "26", "28", "30"])
        self.font_size_menu.setCurrentText(str(self.settings.get("font_size", "10")))
        self.font_size_menu.setView(QtWidgets.QListView())
        self.font_size_menu.view().setSpacing(6)
        self.font_size_menu.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.font_size_menu.setStyleSheet("""
    QComboBox {
        background-color: #2b2b2b;
        color: #F2F5FA;
        border: 2px solid #3d3d3d;
        border-radius: 15px;
        padding: 7px 12px;
        padding-right: 32px;
        font-size: 14px;
    }

    QComboBox:hover {
        background-color: #32323c;
        border-color: #7476a0;
    }

    QComboBox:focus {
        border: 2px solid #7476a0;
    }

    QComboBox::drop-down {
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 30px;
        border: none;
        background: transparent;
    }

    QComboBox QAbstractItemView {
        background-color: #161B25;
        color: #F2F5FA;
        border: 1px solid #303846;
        border-radius: 10px;
        padding: 5px;
        outline: none;
        selection-background-color: #2563EB;
        selection-color: white;
    }

    QComboBox QAbstractItemView::item {
        padding: 8px 10px;
        border-radius: 6px;
        background-color: transparent;
    }

    QComboBox QAbstractItemView::item:hover {
        background-color: #7476a0;
        color: white;
    }

    QComboBox QAbstractItemView::item:selected {
        background-color: #7476a0;
        color: white;
    }
""")
        self.font_size_menu.currentTextChanged.connect(self.change_font_size)

        self.font_size_label = QtWidgets.QLabel(self.settings_win)
        self.font_size_label.setGeometry(QtCore.QRect(130, 80, 181, 15))
        self.font_size_label.setObjectName("font_size_label")
        self.font_size_label.setFont(self.main_font)
        self.font_size_label.setText("Font size: ")
        self.font_size_label.setAlignment(QtCore.Qt.AlignCenter)
        self.font_size_label.setStyleSheet(f"color: {self.text_color}")

        self.open_downloads_btn = QtWidgets.QPushButton(self.settings_win)
        self.open_downloads_btn.setGeometry(QtCore.QRect(120, 140, 201, 32))
        self.open_downloads_btn.setObjectName("open_downloads_btn")
        self.open_downloads_btn.setFont(self.main_font)
        self.open_downloads_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0;""")

        self.change_save_folder_btn = QtWidgets.QPushButton(self.settings_win)
        self.change_save_folder_btn.setGeometry(QtCore.QRect(120, 180, 201, 32))
        self.change_save_folder_btn.setObjectName("change_save_folder_btn")
        self.change_save_folder_btn.setFont(self.main_font)
        self.change_save_folder_btn.setText("Change save folder")
        self.change_save_folder_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0;""")

        self.open_stdout_btn = QtWidgets.QPushButton(self.settings_win)
        self.open_stdout_btn.setGeometry(QtCore.QRect(120, 220, 201, 32))
        self.open_stdout_btn.setObjectName("open_stdout_btn")
        self.open_stdout_btn.setFont(self.main_font)
        self.open_stdout_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0;""")
        self.open_keybinds_btn = QtWidgets.QPushButton(self.settings_win)
        self.open_keybinds_btn.setGeometry(QtCore.QRect(120, 260, 201, 32))
        self.open_keybinds_btn.setObjectName("open_keybinds_btn")
        self.open_keybinds_btn.setFont(self.main_font)
        self.open_keybinds_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0;""")
        self.tutorial_btn = QtWidgets.QPushButton(self.settings_win)
        self.tutorial_btn.setGeometry(QtCore.QRect(120, 300, 201, 32))
        self.tutorial_btn.setObjectName("tutorial_btn")
        self.tutorial_btn.setFont(self.main_font)
        self.tutorial_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0;""")

        devices = sd.query_devices()
        names = []

        for i, device in enumerate(devices):
            if device["max_output_channels"] > 0:
                names.append(device["name"])

        if sd.query_devices(sd.default.device[1])["max_output_channels"] > 0:
            default = sd.query_devices(sd.default.device[1])
        else:
            default = None

        self.output_device_label = QtWidgets.QLabel(self.settings_win)
        self.output_device_label.setGeometry(QtCore.QRect(10, 342, 421, 20))
        self.output_device_label.setStyleSheet(f"color: {self.text_color};")
        self.output_device_label.setAlignment(QtCore.Qt.AlignCenter)
        self.output_device_label.setFont(self.main_font)
        self.output_device_label.setText(self.output_device_t)

        self.output_device_menu = QtWidgets.QComboBox(self.settings_win)
        self.output_device_menu.setGeometry(QtCore.QRect(120, 370, 201, 31))
        self.output_device_menu.setStyleSheet("""
            QComboBox {
                background-color: #2b2b2b;
                color: #F2F5FA;
                border: 2px solid #3d3d3d;
                border-radius: 15px;
                padding: 7px 12px;
                padding-right: 32px;
                font-size: 14px;
            }

            QComboBox:hover {
                background-color: #32323c;
                border-color: #7476a0;
            }

            QComboBox:focus {
                border: 2px solid #7476a0;
            }

            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 30px;
                border: none;
                background: transparent;
            }

            QComboBox QAbstractItemView {
                background-color: #161B25;
                color: #F2F5FA;
                border: 1px solid #303846;
                border-radius: 10px;
                padding: 5px;
                outline: none;
                selection-background-color: #2563EB;
                selection-color: white;
            }

            QComboBox QAbstractItemView::item {
                padding: 8px 10px;
                border-radius: 6px;
                background-color: transparent;
            }

            QComboBox QAbstractItemView::item:hover {
                background-color: #7476a0;
                color: white;
            }

            QComboBox QAbstractItemView::item:selected {
                background-color: #7476a0;
                color: white;
            }
        """)
        self.output_device_menu.setView(QtWidgets.QListView())
        self.output_device_menu.view().setSpacing(6)
        self.output_device_menu.addItems(names)
        self.output_device_menu.setCurrentText(self.settings.get("output_device", default))
        if not names:
            self.output_device_menu.setCurrentText("<No output devices>")
        self.output_device_menu.currentTextChanged.connect(self.change_output_device)

        self.language_label = QtWidgets.QLabel(self.settings_win)
        self.language_label.setGeometry(QtCore.QRect(10, 410, 421, 20))
        self.language_label.setStyleSheet(f"color: {self.text_color};")
        self.language_label.setAlignment(QtCore.Qt.AlignCenter)
        self.language_label.setObjectName("language_label")
        self.language_label.setFont(self.main_font)

        self.language_label_icon = QtWidgets.QLabel(self.settings_win)
        self.language_label_icon.setGeometry(QtCore.QRect(90, 442, 51, 31))
        self.language_label_icon.setStyleSheet(f"color: {self.text_color};")
        pixmap = QtGui.QPixmap(resource_path("assets/icons/language.png"))
        pixmap = pixmap.scaled(
            25,
            25,
            QtCore.Qt.KeepAspectRatio,
            QtCore.Qt.SmoothTransformation
        )

        self.language_label_icon.setPixmap(pixmap)
        self.lang_menu = QtWidgets.QComboBox(self.settings_win)
        self.lang_menu.setGeometry(QtCore.QRect(120, 440, 201, 31))
        self.lang_menu.setObjectName("lang_menu")
        self.lang_menu.setView(QtWidgets.QListView())
        self.lang_menu.view().setSpacing(6)
        self.lang_menu.setStyleSheet("""
    QComboBox {
        background-color: #2b2b2b;
        color: #F2F5FA;
        border: 2px solid #3d3d3d;
        border-radius: 15px;
        padding: 7px 12px;
        padding-right: 32px;
        font-size: 14px;
    }

    QComboBox:hover {
        background-color: #32323c;
        border-color: #7476a0;
    }

    QComboBox:focus {
        border: 2px solid #7476a0;
    }

    QComboBox::drop-down {
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 30px;
        border: none;
        background: transparent;
    }

    QComboBox QAbstractItemView {
        background-color: #161B25;
        color: #F2F5FA;
        border: 1px solid #303846;
        border-radius: 10px;
        padding: 5px;
        outline: none;
        selection-background-color: #2563EB;
        selection-color: white;
    }

    QComboBox QAbstractItemView::item {
        padding: 8px 10px;
        border-radius: 6px;
        background-color: transparent;
    }

    QComboBox QAbstractItemView::item:hover {
        background-color: #7476a0;
        color: white;
    }

    QComboBox QAbstractItemView::item:selected {
        background-color: #7476a0;
        color: white;
    }
""")
        self.lang_menu.addItems(
            ["English", "Русский", "Deutsch", "ქართული", "español", "Українська", "Қазақ", "Polski", "Français",
             "日本語", "中國人", "Italiano", "Azərbaycan dili", "беларуская", "Türkçe", "عربي", "Română", "հայ",
             "Português", "বাংলা"])
        self.lang_menu.setCurrentText(self.settings.get("language", "English"))
        self.lang_menu.currentTextChanged.connect(self.change_lang)

        self.dev_label = QtWidgets.QLabel(self.settings_win)
        self.dev_label.setGeometry(QtCore.QRect(10, 480, 421, 20))
        self.dev_label.setStyleSheet(f"color: {self.text_color}")
        self.dev_label.setAlignment(QtCore.Qt.AlignCenter)
        self.dev_label.setObjectName("dev_label")
        self.dev_label.setFont(self.main_font)

        self.mady_by_label = QtWidgets.QLabel(self.settings_win)
        self.mady_by_label.setGeometry(QtCore.QRect(10, 510, 421, 20))
        self.mady_by_label.setStyleSheet(f"color: {self.text_color}")
        self.mady_by_label.setAlignment(QtCore.Qt.AlignCenter)
        self.mady_by_label.setObjectName("mady_by_label")
        self.mady_by_label.setFont(self.main_font)

        self.github_btn = QtWidgets.QPushButton(self.settings_win)
        self.github_btn.setGeometry(QtCore.QRect(120, 540, 201, 32))
        self.github_btn.setObjectName("github_btn")
        self.github_btn.setFont(self.main_font)
        self.github_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0;""")
        self.tiktok_btn = QtWidgets.QPushButton(self.settings_win)
        self.tiktok_btn.setGeometry(QtCore.QRect(120, 580, 201, 32))
        self.tiktok_btn.setObjectName("tiktok_btn")
        self.tiktok_btn.setFont(self.main_font)
        self.tiktok_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0;""")
        QtCore.QMetaObject.connectSlotsByName(self.settings_win)
        self.open_downloads_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.open_keybinds_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.open_stdout_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.tutorial_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.github_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.tiktok_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.change_save_folder_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.open_stdout_btn.clicked.connect(self.open_stdout_window)
        self.open_downloads_btn.clicked.connect(self.open_downloads_folder)
        self.open_keybinds_btn.clicked.connect(self.show_keybinds)
        self.tutorial_btn.clicked.connect(self.open_color_config)
        self.github_btn.clicked.connect(self.open_github_dev1)
        self.tiktok_btn.clicked.connect(self.open_tt_dev1)
        self.change_save_folder_btn.clicked.connect(self.change_save_folder)
        self.setup_settings_text()

    def setup_settings_text(self):
        self.theme_label.setText(self.application_font)
        self.open_downloads_btn.setText(self.open_download_folder)
        self.open_stdout_btn.setText(self.open_console_t)
        self.open_keybinds_btn.setText(self.see_keybinds_t)
        self.tutorial_btn.setText(self.colors_config_t)
        self.language_label.setText(self.lang)
        self.dev_label.setText(self.developerss)
        self.mady_by_label.setText("Made by Tuseloryy")
        self.github_btn.setText("Github")
        self.tiktok_btn.setText("Tiktok")
        self.version_label.setText(f"Version: {script_version}")

    def change_output_device(self, name):
        print(name)
        mixer.quit()
        self.settings["output_device"] = name
        os.environ["SDL_AUDIO_DEVICE_NAME"] = name
        self.save_settings()
        mixer.init()
        mixer.music.set_volume(self.settings.get("volume", 0.7))

    def open_stdout_window(self):
        if self.console:
            QtWidgets.QMessageBox.information(None, self.error, self.console_already_opened)
            return
        self.console_win = QtWidgets.QDialog(self.settings_win)
        self.console_win.setWindowTitle(self.console_t)
        self.console_win.resize(500, 500)

        layout = QtWidgets.QVBoxLayout(self.console_win)

        self.console = QtWidgets.QTextEdit()
        self.console.setReadOnly(True)
        self.console.setGeometry(QtCore.QRect(0, 0, 500, 500))
        self.console.setStyleSheet("""
        color: white;
        background-color: black;
        """)

        layout.addWidget(self.console)

        self.console.setPlainText("".join(self.console_buffer))
        self.console.moveCursor(QtGui.QTextCursor.End)
        self.console_win.closeEvent = self.console_closed

        self.console_win.show()

    def console_closed(self, event):
        self.console = None
        event.accept()

    def change_save_folder(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, f"{self.select_save_folder_t}")
        if path:
            try:
                self.save_folder = path
                self.save_save_folder()
            except Exception as e:
                QtWidgets.QMessageBox.warning(self, "Error", str(e))
                return
            QtWidgets.QMessageBox.information(self, f"{self.save_folder_changed_t}",
                                              f"{self.save_folder_changed_t}\n{path}")

    def open_downloads_folder(self):
        if build_os == "Darwin":
            subprocess.run(["open", self.save_folder])
        else:
            os.startfile(self.save_folder)

    def change_font(self, new_font):
        self.settings_win.destroy()
        self.settings["font"] = new_font
        self.save_settings()
        self.main_font.setFamily(new_font)
        self.apply_font()
        self.settings_open()

    def change_font_size(self, size):
        size = int(size)
        self.settings_win.destroy()
        self.settings["font_size"] = size
        self.save_settings()
        self.main_font.setPointSize(size)
        self.apply_font()
        self.settings_open()

    def change_lang(self, new_lang):
        self.settings_win.destroy()
        self.settings["language"] = new_lang
        self.save_settings()
        self.apply_lang()
        self.settings_open()

    def apply_font(self):
        self.update_playlist_menu()
        self.add_playlist_btn.setFont(self.main_font)
        self.delete_playlist_btn.setFont(self.main_font)
        self.settings_btn.setFont(self.main_font)
        self.shuffle_btn.setFont(self.main_font)
        self.repeat_btn.setFont(self.main_font)
        self.add_mp3_btn.setFont(self.main_font)
        self.web_download_btn.setFont(self.main_font)
        self.version_label.setFont(self.main_font)
        self.current_track_label.setFont(self.main_font)
        self.current_track_label_2.setFont(self.main_font)
        self.refresh_tracks_display()

    def show_keybinds(self):
        QtWidgets.QMessageBox.information(self, f"{self.keybinds_t}", f"{self.first_keybind_t}\n"
                                                                      f"{self.second_keybind_t}\n"
                                                                      f"{self.third_keybind_t}\n"
                                                                      f"{self.works_even_not_in_app_t}\n"
                                                                      f"{self.keybinds_note}")

    def open_color_config(self):
        """COLOR CONFIG"""
        bg = self.colors.get("bg_color")
        self.cc_win = QtWidgets.QDialog(self.settings_win)
        self.cc_win.setWindowTitle(self.colors_config_t)
        self.cc_win.setObjectName("CCWIN")
        self.cc_win.resize(320, 220)
        self.cc_win.setLayoutDirection(QtCore.Qt.LeftToRight)
        self.cc_win.setModal(True)
        self.cc_win.setWindowFlags(
            QtCore.Qt.Window |
            QtCore.Qt.CustomizeWindowHint |
            QtCore.Qt.WindowCloseButtonHint |
            QtCore.Qt.WindowMinimizeButtonHint
        )
        self.cc_win.setStyleSheet("QPushButton{\n"
                                  "    border-radius: 15px;\n"
                                  "    background-color: #32323c;\n"
                                  "    color: white;\n"
                                  "    border-color: "
                                  "}\n"
                                  "QPushButton:hover {\n"
                                  "    background-color: #444452;\n"
                                  "}\n"
                                  "QToolTip {\n"
                                  "    background-color: #222;\n"
                                  "    color: white;\n"
                                  "    border: 1px solid #444;\n"
                                  "    padding: 4px;\n"
                                  "    border-radius: 6px;\n"
                                  "}"
                                  "QDialog {"
                                  f"    background-color: {bg}"
                                  "}"
                                  )
        self.cc_win_ui()
        self.cc_win.show()

    def cc_win_ui(self):
        """.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))"""

        self.islands_color_change_btn = QtWidgets.QPushButton(self.cc_win)
        self.islands_color_change_btn.setText(self.islands_color_t)
        self.islands_color_change_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0""")
        self.islands_color_change_btn.setGeometry(QtCore.QRect(60, 45, 200, 30))
        self.islands_color_change_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.islands_color_change_btn.setFont(self.main_font)
        self.islands_color_change_btn.clicked.connect(self.change_islands_color)

        self.bg_color_change_btn = QtWidgets.QPushButton(self.cc_win)
        self.bg_color_change_btn.setText(self.bg_color_t)
        self.bg_color_change_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0""")
        self.bg_color_change_btn.setGeometry(QtCore.QRect(60, 80, 200, 30))
        self.bg_color_change_btn.setFont(self.main_font)
        self.bg_color_change_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.bg_color_change_btn.clicked.connect(self.change_bg_color)

        self.text_color_change_btn = QtWidgets.QPushButton(self.cc_win)
        self.text_color_change_btn.setText(self.text_color_t)
        self.text_color_change_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0""")
        self.text_color_change_btn.setGeometry(QtCore.QRect(60, 115, 200, 30))
        self.text_color_change_btn.setFont(self.main_font)
        self.text_color_change_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.text_color_change_btn.clicked.connect(self.change_text_color)

        self.reset_to_defalut_btn = QtWidgets.QPushButton(self.cc_win)
        self.reset_to_defalut_btn.setText(self.reset_to_default_t)
        self.reset_to_defalut_btn.setGeometry(QtCore.QRect(60, 150, 200, 30))
        self.reset_to_defalut_btn.setFont(self.main_font)
        self.reset_to_defalut_btn.setStyleSheet(f"""
                                border-color: #7476a0;
                                color: {self.text_color};
                                border: 2px solid #7476a0""")
        self.reset_to_defalut_btn.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        self.reset_to_defalut_btn.clicked.connect(self.reset_to_default)

    def change_text_color(self):
        dialog = QtWidgets.QColorDialog(self.cc_win)
        dialog.setCurrentColor(QtGui.QColor(self.colors.get("text_color")))
        dialog.move(self.text_color_change_btn.mapToGlobal(QtCore.QPoint(0, self.text_color_change_btn.height())))

        if dialog.exec_():
            dialog.destroy()
            text_color = dialog.selectedColor().name()
            self.colors["text_color"] = text_color
            self.save_colors()
            self.apply_text_color()

    def apply_text_color(self):
        self.text_color = self.colors.get("text_color")
        bg = self.colors.get("bg_color")
        self.setStyleSheet("QMainWindow {"
                           f"background-color: {bg};"
                           "}"
                           "#btn{\n"
                           "    border-radius: 5px;\n"
                           "    background-color: transparent;\n"
                           f"    color: {self.text_color};\n"
                           "    text-align: left\n"
                           "}\n"
                           "#btn:hover{\n"
                           "    background-color: transparent;\n"
                           "}\n"
                           "#move_btn{\n"
                           "    border-radius: 5px;\n"
                           "    background-color: transparent;\n"
                           "    color: white;\n"
                           "}\n"
                           "#move_btn:hover {\n"
                           "    background-color: transparent;\n"
                           "}\n"
                           "#ren_btn{\n"
                           "    border-radius: 5px;\n"
                           "    background-color: transparent;\n"
                           "    color: white;\n"
                           "}\n"
                           "#ren_btn:hover {\n"
                           "    background-color: transparent;\n"
                           "}\n"
                           "#del_btn{\n"
                           "    border-radius: 5px;\n"
                           "    background-color: transparent;\n"
                           "    color: white;\n"
                           "}\n"
                           "#del_btn:hover {\n"
                           "    background-color: transparent;\n"
                           "}\n"
                           "#link_btn{\n"
                           "    border-radius: 5px;\n"
                           "    background-color: transparent;\n"
                           "    color: white;\n"
                           "}\n"
                           "#link_btn:hover {\n"
                           "    background-color: transparent;\n"
                           "}\n"
                           """
                           #track_row{
                                       background-color: "#2b2f45";
                                       border-radius: 5px;
                                   }
                           """)
        self.version_label.setStyleSheet(f"color: {self.text_color}")
        self.setupQSS()
        self.update_playlist_menu()
        self.cc_win.destroy()
        self.settings_win.destroy()
        self.settings_open()
        self.open_color_config()
        self.refresh_tracks_display()
        self.refresh_tracks_display()
        self.refresh_tracks_display()

    def change_islands_color(self):
        dialog = QtWidgets.QColorDialog(self.cc_win)
        dialog.setCurrentColor(QtGui.QColor(self.colors.get("islands_color")))
        pos = self.islands_color_change_btn.mapToGlobal(QtCore.QPoint(0, self.islands_color_change_btn.height()))
        dialog.move(pos)

        if dialog.exec_():
            dialog.destroy()
            islands_color = dialog.selectedColor().name()
            self.colors["islands_color"] = islands_color
            self.sidebar.setStyleSheet(f"""background-color: {islands_color};
                                            border-radius: 10px;
                                            """)
            self.leftbar.setStyleSheet(f"""background-color: {islands_color};
                                            border-radius: 10px;""")
            self.save_colors()

    def change_bg_color(self):
        dialog = QtWidgets.QColorDialog(self.cc_win)
        dialog.setCurrentColor(QtGui.QColor(self.colors.get("bg_color")))
        pos = self.bg_color_change_btn.mapToGlobal(QtCore.QPoint(0, self.bg_color_change_btn.height()))
        dialog.move(pos)

        if dialog.exec_():
            bg_color = dialog.selectedColor().name()
            dialog.destroy()
            self.colors["bg_color"] = bg_color
            self.setStyleSheet("QMainWindow {\n"
                               f"background-color: {bg_color};\n"
                               "}\n"
                               "#btn{\n"
                               "    border-radius: 5px;\n"
                               "    background-color: transparent;\n"
                               f"    color: {self.text_color};\n"
                               "    text-align: left\n"
                               "}\n"
                               "#btn:hover{\n"
                               "    background-color: transparent;\n"
                               "}\n"
                               "#move_btn{\n"
                               "    border-radius: 5px;\n"
                               "    background-color: transparent;\n"
                               "    color: white;\n"
                               "}\n"
                               "#move_btn:hover {\n"
                               "    background-color: transparent;\n"
                               "}\n"
                               "#ren_btn{\n"
                               "    border-radius: 5px;\n"
                               "    background-color: transparent;\n"
                               "    color: white;\n"
                               "}\n"
                               "#ren_btn:hover {\n"
                               "    background-color: transparent;\n"
                               "}\n"
                               "#del_btn{\n"
                               "    border-radius: 5px;\n"
                               "    background-color: transparent;\n"
                               "    color: white;\n"
                               "}\n"
                               "#del_btn:hover {\n"
                               "    background-color: transparent;\n"
                               "}\n"
                               "#link_btn{\n"
                               "    border-radius: 5px;\n"
                               "    background-color: transparent;\n"
                               "    color: white;\n"
                               "}\n"
                               "#link_btn:hover {\n"
                               "    background-color: transparent;\n"
                               "}\n"
                               """
                               #track_row{
                                           background-color: "#2b2f45";
                                           border-radius: 5px;
                                       }
                               """)
            self.Tracks_frame.setStyleSheet("""
                QScrollArea {
                    background: transparent;
                    border: none;
                }

                QScrollArea > QWidget > QWidget {
                    background: transparent;
                }

                QScrollBar:vertical {
                    background: transparent;
                    width: 8px;
                }

                QScrollBar::handle:vertical {
                    background: white;
                    border-radius: 4px;
                    min-height: 30px;
                }

                QScrollBar::handle:vertical:hover {
                    background: #dddddd;
                }

                QScrollBar::add-line:vertical,
                QScrollBar::sub-line:vertical {
                    height: 0px;
                    background: transparent;
                    border: none;
                }

                QScrollBar::add-page:vertical,
                QScrollBar::sub-page:vertical {
                    background: transparent;
                }
            """)
            self.settings_win.setStyleSheet("QPushButton{\n"
                                            "    border-radius: 15px;\n"
                                            "    background-color: #32323c;\n"
                                            "    color: white;\n"
                                            "}\n"
                                            "QPushButton:hover {\n"
                                            "    background-color: #444452;\n"
                                            "}\n"
                                            "QToolTip {\n"
                                            "    background-color: #222;\n"
                                            "    color: white;\n"
                                            "    border: 1px solid #444;\n"
                                            "    padding: 4px;\n"
                                            "    border-radius: 6px;\n"
                                            "}"
                                            "QDialog {"
                                            f"    background-color: {bg_color}"
                                            "}")
            self.cc_win.setStyleSheet("QPushButton{\n"
                                      "    border-radius: 15px;\n"
                                      "    background-color: #32323c;\n"
                                      "    color: white;\n"
                                      "    border-color: "
                                      "}\n"
                                      "QPushButton:hover {\n"
                                      "    background-color: #444452;\n"
                                      "}\n"
                                      "QToolTip {\n"
                                      "    background-color: #222;\n"
                                      "    color: white;\n"
                                      "    border: 1px solid #444;\n"
                                      "    padding: 4px;\n"
                                      "    border-radius: 6px;\n"
                                      "}"
                                      "QDialog {"
                                      f"    background-color: {bg_color}"
                                      "}"
                                      )
            self.save_colors()

    def reset_to_default(self):
        bg_color = "#1d1f28"
        islands_color = "#292934"
        self.colors["bg_color"] = "#1d1f28"
        self.colors["islands_color"] = "#292934"
        self.colors["text_color"] = "#ffffff"
        self.save_colors()

        self.setStyleSheet(
            "QMainWindow {\n"
            f"background-color: {bg_color};\n"
            "}\n"
            "#btn{\n"
            "    border-radius: 5px;\n"
            "    background-color: transparent;\n"
            "    color: white;\n"
            "    text-align: left\n"
            "}\n"
            "#btn:hover{\n"
            "    background-color: transparent;\n"
            "}\n"
            "#move_btn{\n"
            "    border-radius: 5px;\n"
            "    background-color: transparent;\n"
            "    color: white;\n"
            "}\n"
            "#move_btn:hover {\n"
            "    background-color: transparent;\n"
            "}\n"
            "#ren_btn{\n"
            "    border-radius: 5px;\n"
            "    background-color: transparent;\n"
            "    color: white;\n"
            "}\n"
            "#ren_btn:hover {\n"
            "    background-color: transparent;\n"
            "}\n"
            "#del_btn{\n"
            "    border-radius: 5px;\n"
            "    background-color: transparent;\n"
            "    color: white;\n"
            "}\n"
            "#del_btn:hover {\n"
            "    background-color: transparent;\n"
            "}\n"
            "#link_btn{\n"
            "    border-radius: 5px;\n"
            "    background-color: transparent;\n"
            "    color: white;\n"
            "}\n"
            "#link_btn:hover {\n"
            "    background-color: transparent;\n"
            "}\n"
            """
            #track_row{
                        background-color: "#2b2f45";
                        border-radius: 5px;
                    }
            """
        )
        self.Tracks_frame.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }

            QScrollArea > QWidget > QWidget {
                background: transparent;
            }

            QScrollBar:vertical {
                background: transparent;
                width: 8px;
            }

            QScrollBar::handle:vertical {
                background: white;
                border-radius: 4px;
                min-height: 30px;
            }

            QScrollBar::handle:vertical:hover {
                background: #dddddd;
            }

            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0px;
                background: transparent;
                border: none;
            }

            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {
                background: transparent;
            }
        """)
        self.settings_win.setStyleSheet("QPushButton{\n"
                                        "    border-radius: 15px;\n"
                                        "    background-color: #32323c;\n"
                                        "    color: white;\n"
                                        "}\n"
                                        "QPushButton:hover {\n"
                                        "    background-color: #444452;\n"
                                        "}\n"
                                        "QToolTip {\n"
                                        "    background-color: #222;\n"
                                        "    color: white;\n"
                                        "    border: 1px solid #444;\n"
                                        "    padding: 4px;\n"
                                        "    border-radius: 6px;\n"
                                        "}"
                                        "QDialog {"
                                        f"    background-color: {bg_color}"
                                        "}")
        self.cc_win.setStyleSheet("QPushButton{\n"
                                  "    border-radius: 15px;\n"
                                  "    background-color: #32323c;\n"
                                  "    color: white;\n"
                                  "    border-color: "
                                  "}\n"
                                  "QPushButton:hover {\n"
                                  "    background-color: #444452;\n"
                                  "}\n"
                                  "QToolTip {\n"
                                  "    background-color: #222;\n"
                                  "    color: white;\n"
                                  "    border: 1px solid #444;\n"
                                  "    padding: 4px;\n"
                                  "    border-radius: 6px;\n"
                                  "}"
                                  "QDialog {"
                                  f"    background-color: {bg_color}"
                                  "}"
                                  )
        self.sidebar.setStyleSheet(f"""background-color: {islands_color};
                                        border-radius: 10px;
                                        """)
        self.leftbar.setStyleSheet(f"""background-color: {islands_color};
                                        border-radius: 10px;""")
        self.apply_text_color()
        self.cc_win.destroy()
        self.settings_win.destroy()
        self.settings_open()
        self.open_color_config()
        self.update_playlist_menu()
        self.refresh_tracks_display()
        self.version_label.setStyleSheet(f"""color: {self.text_color}""")

    def open_github_dev1(self):
        webbrowser.open("https://github.com/Tuselory")

    def open_tt_dev1(self):
        webbrowser.open("https://www.tiktok.com/@tuselmark")

    def on_close(self):
        self.close()

if __name__ == "__main__":
    freeze_support()

    app = QtWidgets.QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    build_os = platform.system().strip()

    try:
        username = getpass.getuser()
    except Exception as e:
        dialog = QtWidgets.QInputDialog(None)
        dialog.setWindowTitle("Warning")
        dialog.setLabelText(f"Program tried to get your username, but failed with error:\n'{e}'\n"
                            f"We need your username to create folders and store your playlists and tracks.\n"
                            f"Please, provide username below\n"
                            f"(you can see your username by typing whoami in terminal)")
        if dialog.exec_():
            username = dialog.textValue()
        else:
            sys.exit(0)

    try:
        if build_os == "Darwin":
            if not os.path.exists(f"/Users/{username}/Afory"):
                os.mkdir(f"/Users/{username}/Afory")
                print("Folders created")

            if not os.path.exists(f"/Users/{username}/Afory/downloads"):
                os.mkdir(f"/Users/{username}/Afory/downloads")

            if not os.path.exists(f"/Users/{username}/Afory/icons"):
                os.mkdir(f"/Users/{username}/Afory/icons")

            if not os.path.exists(f"/Users/{username}/Afory/crashlogs"):
                os.mkdir(f"/Users/{username}/Afory/crashlogs")

            if not os.path.exists(f"/Users/{username}/Afory/warning.txt"):
                warning_txt = os.path.join(f"/Users/{username}/Afory", "warning.txt")
                with open(warning_txt, "w", encoding="utf-8") as f:
                    f.write(
                        "WARNING:\n This folder is used by Afory.\n If you try to delete or add files in this folder, you can lose your created playlists and tracks.\n Please, use this folder correctly.")
                print("warning.txt created")

        else:
            if not os.path.exists(f"C:/Users/{username}/Afory"):
                os.mkdir(f"C:/Users/{username}/Afory")
                print("Folders created")

            if not os.path.exists(f"C:/Users/{username}/Afory/downloads"):
                os.mkdir(f"C:/Users/{username}/Afory/downloads")

            if not os.path.exists(f"C:/Users/{username}/Afory/icons"):
                os.mkdir(f"C:/Users/{username}/Afory/icons")

            if not os.path.exists(f"C:/Users/{username}/Afory/crashlogs"):
                os.mkdir(f"C:/Users/{username}/Afory/crashlogs")

            if not os.path.exists(f"C:/Users/{username}/Afory/warning.txt"):
                warning_txt = os.path.join(f"C:/Users/{username}/Afory", "warning.txt")
                with open(warning_txt, "w", encoding="utf-8") as f:
                    f.write(
                        "WARNING:\n This folder is used by Afory.\n If you try to delete or add files in this folder, you can lose your created playlists and tracks.\n Please, use this folder correctly.")
                print("warning.txt created")

    except Exception as e:
        QtWidgets.QMessageBox.information(None, "Error", f"Program got error while creating folders: {e} \n"
                                                         f"Please, fix this error or create folders by yourself.")
        sys.exit(0)

    window = MainWindow()

    def on_application_state_changed(state):
        if build_os == "Darwin":
            if state == QtCore.Qt.ApplicationActive:
                if window.isHidden():
                    QtCore.QTimer.singleShot(0, window.show_window)

    app.applicationStateChanged.connect(on_application_state_changed)
    window.show()
    sys.exit(app.exec_())
