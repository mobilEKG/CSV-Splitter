import importlib.util
import sys
import types
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class FakeSignal:
    def __init__(self, *args, **kwargs):
        self._slots = []

    def connect(self, slot):
        self._slots.append(slot)

    def emit(self, *args, **kwargs):
        for slot in self._slots:
            slot(*args, **kwargs)


class FakeWidget:
    def closeEvent(self, event):
        event.accept()


class FakeMessageBox:
    @staticmethod
    def information(*args, **kwargs):
        raise AssertionError("close shutdown must not show message boxes")

    critical = information
    warning = information


def fake_slot(*args, **kwargs):
    def decorate(func):
        return func

    return decorate


def install_fake_pyside(monkeypatch):
    qtcore = types.ModuleType("PySide6.QtCore")
    qtcore.QObject = object
    qtcore.Qt = types.SimpleNamespace(AlignTop=0)
    qtcore.QThread = object
    qtcore.Signal = FakeSignal
    qtcore.Slot = fake_slot

    qtgui = types.ModuleType("PySide6.QtGui")
    qtgui.QIcon = object

    qtwidgets = types.ModuleType("PySide6.QtWidgets")
    for name in (
        "QApplication",
        "QVBoxLayout",
        "QPushButton",
        "QFileDialog",
        "QLabel",
        "QGroupBox",
        "QCheckBox",
        "QProgressBar",
        "QHBoxLayout",
        "QComboBox",
    ):
        setattr(qtwidgets, name, object)
    qtwidgets.QWidget = FakeWidget
    qtwidgets.QMessageBox = FakeMessageBox

    number_input = types.ModuleType("number_input")
    number_input.NumberLineEdit = object

    pyside = types.ModuleType("PySide6")
    monkeypatch.setitem(sys.modules, "number_input", number_input)
    monkeypatch.setitem(sys.modules, "PySide6", pyside)
    monkeypatch.setitem(sys.modules, "PySide6.QtCore", qtcore)
    monkeypatch.setitem(sys.modules, "PySide6.QtGui", qtgui)
    monkeypatch.setitem(sys.modules, "PySide6.QtWidgets", qtwidgets)


def load_gui_module(monkeypatch):
    install_fake_pyside(monkeypatch)
    spec = importlib.util.spec_from_file_location(
        "csv_splitter_gui_for_shutdown_test",
        ROOT / "csv-splitter.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeEvent:
    def __init__(self):
        self.accepted = False

    def accept(self):
        self.accepted = True


class FakeSplitWorker:
    def __init__(self):
        self.cancel_requested = False

    def request_cancel(self):
        self.cancel_requested = True


class FakeCountWorker(FakeSplitWorker):
    pass


class FakeThread:
    def __init__(self, running=True):
        self.running = running
        self.quit_called = False
        self.wait_called = False

    def isRunning(self):
        return self.running

    def quit(self):
        self.quit_called = True

    def wait(self):
        self.wait_called = True
        self.running = False


class FakeControl:
    def __init__(self, enabled=True):
        self.enabled = enabled

    def setEnabled(self, enabled):
        self.enabled = enabled


def test_close_event_cancels_and_waits_for_running_split(monkeypatch):
    gui = load_gui_module(monkeypatch)
    splitter = gui.CSVSplitter.__new__(gui.CSVSplitter)
    splitter.is_closing = False
    splitter.split_worker = FakeSplitWorker()
    splitter.split_thread = FakeThread()
    splitter.count_worker = None
    splitter.count_thread = FakeThread(running=False)
    event = FakeEvent()

    splitter.closeEvent(event)

    assert splitter.is_closing
    assert splitter.split_worker.cancel_requested
    assert splitter.split_thread.quit_called
    assert splitter.split_thread.wait_called
    assert not splitter.split_thread.isRunning()
    assert event.accepted


def test_close_event_cancels_and_waits_for_running_count(monkeypatch):
    gui = load_gui_module(monkeypatch)
    splitter = gui.CSVSplitter.__new__(gui.CSVSplitter)
    splitter.is_closing = False
    splitter.count_worker = FakeCountWorker()
    splitter.count_thread = FakeThread()
    splitter.split_worker = None
    splitter.split_thread = None
    event = FakeEvent()

    splitter.closeEvent(event)

    assert splitter.is_closing
    assert splitter.count_worker.cancel_requested
    assert splitter.count_thread.quit_called
    assert splitter.count_thread.wait_called
    assert not splitter.count_thread.isRunning()
    assert event.accepted


def test_count_worker_emits_cancelled_when_count_lines_is_cancelled(monkeypatch):
    gui = load_gui_module(monkeypatch)

    def fake_count_lines(file_path, encoding=None, should_cancel=None):
        assert file_path == "sample.csv"
        assert should_cancel()
        raise gui.SplitCancelled("cancelled")

    monkeypatch.setattr(gui, "count_lines", fake_count_lines)
    worker = gui.CountLinesWorker("sample.csv")
    cancelled_files = []
    errors = []
    worker.cancelled.connect(cancelled_files.append)
    worker.error.connect(lambda *args: errors.append(args))

    worker.request_cancel()
    worker.run()

    assert cancelled_files == ["sample.csv"]
    assert errors == []


def test_cancel_current_operation_routes_to_count_worker(monkeypatch):
    gui = load_gui_module(monkeypatch)
    splitter = gui.CSVSplitter.__new__(gui.CSVSplitter)
    splitter.count_worker = FakeCountWorker()
    splitter.split_worker = None

    splitter.cancel_current_operation()

    assert splitter.count_worker.cancel_requested


def test_clear_count_worker_disables_cancel_and_reenables_selection(monkeypatch):
    gui = load_gui_module(monkeypatch)
    splitter = gui.CSVSplitter.__new__(gui.CSVSplitter)
    splitter.count_thread = FakeThread()
    splitter.count_worker = FakeCountWorker()
    splitter.cancel_button = FakeControl(enabled=True)
    splitter.select_button = FakeControl(enabled=False)
    splitter.encoding_combo = FakeControl(enabled=False)
    splitter.is_closing = False

    splitter.clear_count_worker()

    # The encoding choice is locked while counting and unlocked after.
    assert splitter.encoding_combo.enabled

    assert splitter.count_thread is None
    assert splitter.count_worker is None
    assert not splitter.cancel_button.enabled
    assert splitter.select_button.enabled


def test_split_terminal_handlers_suppress_messages_during_close(monkeypatch):
    gui = load_gui_module(monkeypatch)
    splitter = gui.CSVSplitter.__new__(gui.CSVSplitter)
    splitter.is_closing = True

    splitter.handle_split_cancelled()
    splitter.handle_split_error("boom")


def test_count_worker_passes_selected_encoding(monkeypatch):
    gui = load_gui_module(monkeypatch)
    seen = {}

    def fake_count_lines(file_path, encoding=None, should_cancel=None):
        seen["encoding"] = encoding
        return 3

    monkeypatch.setattr(gui, "count_lines", fake_count_lines)
    worker = gui.CountLinesWorker("sample.csv", "gb18030")
    results = []
    worker.finished.connect(lambda *args: results.append(args))

    worker.run()

    assert seen["encoding"] == "gb18030"
    assert results == [("sample.csv", 3)]


def test_count_worker_decode_error_suggests_another_encoding(monkeypatch):
    gui = load_gui_module(monkeypatch)

    def fake_count_lines(file_path, encoding=None, should_cancel=None):
        raise UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "invalid continuation byte")

    monkeypatch.setattr(gui, "count_lines", fake_count_lines)
    worker = gui.CountLinesWorker("data/sample.csv")
    errors = []
    worker.error.connect(lambda *args: errors.append(args))

    worker.run()

    assert errors[0][0] == "data/sample.csv"
    assert "Could not read sample.csv as utf-8" in errors[0][1]
    assert "Encoding" in errors[0][1]


def test_platform_icon_uses_png_on_linux(monkeypatch):
    gui = load_gui_module(monkeypatch)
    paths = []
    monkeypatch.setattr(gui, "QIcon", lambda path: paths.append(path) or path)
    monkeypatch.setattr(gui.sys, "platform", "linux")

    gui.get_platform_icon()

    assert paths[-1].endswith("app_icon.png")


def test_gui_offers_windows_code_pages(monkeypatch):
    gui = load_gui_module(monkeypatch)
    codecs = [codec for _label, codec in gui.ENCODINGS]

    assert "cp932" in codecs
    assert "cp950" in codecs
