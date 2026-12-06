import sys
import os
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QPushButton,
    QFileDialog,
    QLabel,
    QGroupBox,
    QCheckBox,
    QMessageBox,
    QProgressBar,
    QHBoxLayout,
    QComboBox,
)
from PySide6.QtGui import QIcon
from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from number_input import NumberLineEdit
from split_logic import SplitCancelled, count_lines, split_csv_file


# Encodings offered in the GUI: (label, Python codec name).
# "utf-8-sig" reads UTF-8 with or without a byte order mark. GB18030 is a
# superset of GBK and GB2312. Latin-1 never fails to decode, so it is a last
# resort for unknown single-byte files, but non-Latin text will look wrong.
# Big5 and Shift_JIS use the Windows code pages (cp950, cp932), which Excel
# and Windows write. They are supersets of strict big5 and shift_jis, so
# characters such as ① and ～ also decode.
ENCODINGS = [
    ("UTF-8", "utf-8-sig"),
    ("Windows-1252 (Western European)", "cp1252"),
    ("GB18030 / GBK (Simplified Chinese)", "gb18030"),
    ("Big5 (Traditional Chinese)", "cp950"),
    ("Shift_JIS (Japanese)", "cp932"),
    ("ISO-8859-1 (Latin-1)", "latin-1"),
]
DEFAULT_ENCODING = ENCODINGS[0][1]


def describe_read_error(file_name, exc):
    """Return a user message; decode errors suggest picking another encoding."""
    if isinstance(exc, UnicodeDecodeError):
        return (
            f"Could not read {file_name} as {exc.encoding}.\n"
            "The file may use another encoding. Choose it under Encoding "
            "and the file is read again."
        )
    return f"Could not read {file_name}:\n{exc}"


class CountLinesWorker(QObject):
    finished = Signal(str, int)
    cancelled = Signal(str)
    error = Signal(str, str)

    def __init__(self, file_path, encoding=DEFAULT_ENCODING):
        super().__init__()
        self.file_path = file_path
        self.encoding = encoding
        self.cancel_requested = False

    def request_cancel(self):
        self.cancel_requested = True

    @Slot()
    def run(self):
        try:
            self.finished.emit(
                self.file_path,
                count_lines(
                    self.file_path,
                    encoding=self.encoding,
                    should_cancel=lambda: self.cancel_requested,
                ),
            )
        except SplitCancelled:
            self.cancelled.emit(self.file_path)
        except Exception as exc:
            self.error.emit(
                self.file_path,
                describe_read_error(os.path.basename(self.file_path), exc),
            )


class SplitFileWorker(QObject):
    progress = Signal(int)
    finished = Signal(list)
    cancelled = Signal()
    error = Signal(str)

    def __init__(
        self,
        file_path,
        lines_per_file,
        include_header,
        encoding=DEFAULT_ENCODING,
    ):
        super().__init__()
        self.file_path = file_path
        self.lines_per_file = lines_per_file
        self.include_header = include_header
        self.encoding = encoding
        self.cancel_requested = False

    def request_cancel(self):
        self.cancel_requested = True

    @Slot()
    def run(self):
        try:
            output_files = split_csv_file(
                self.file_path,
                self.lines_per_file,
                self.include_header,
                encoding=self.encoding,
                progress_callback=self.progress.emit,
                should_cancel=lambda: self.cancel_requested,
            )
            self.finished.emit(output_files)
        except SplitCancelled:
            self.cancelled.emit()
        except Exception as exc:
            if isinstance(exc, UnicodeDecodeError):
                self.error.emit(
                    describe_read_error(os.path.basename(self.file_path), exc)
                )
            else:
                self.error.emit(str(exc))


class CSVSplitter(QWidget):
    DEFAULT_WINDOW_WIDTH = 500
    DEFAULT_WINDOW_HEIGHT = 360
    DEFAULT_SPACE = 20
    DEFAULT_LINES_PER_FILE = 200000

    def __init__(self):
        super().__init__()

        self.setWindowTitle("CSV Splitter")
        self.setFixedSize(
            self.DEFAULT_WINDOW_WIDTH,
            self.DEFAULT_WINDOW_HEIGHT,
        )

        self.layout = QVBoxLayout()

        # Section 1
        section1 = QGroupBox("Select CSV File")
        section1_layout = QVBoxLayout()
        section1_layout.setAlignment(Qt.AlignTop)
        section1_layout.setSpacing(self.DEFAULT_SPACE)
        section1_layout.setContentsMargins(
            self.DEFAULT_SPACE,
            self.DEFAULT_SPACE,
            self.DEFAULT_SPACE,
            self.DEFAULT_SPACE,
        )
        section1.setLayout(section1_layout)
        self.layout.addWidget(section1)

        self.file_label = QLabel("No file selected")
        self.file_label.setWordWrap(True)
        section1_layout.addWidget(self.file_label)

        self.select_button = QPushButton("Select CSV File")
        self.select_button.clicked.connect(self.select_file)
        section1_layout.addWidget(self.select_button)

        # Section 2
        section2 = QGroupBox("Options")
        section2_layout = QVBoxLayout()
        section2_layout.setAlignment(Qt.AlignTop)
        section2_layout.setSpacing(self.DEFAULT_SPACE)
        section2_layout.setContentsMargins(
            self.DEFAULT_SPACE,
            self.DEFAULT_SPACE,
            self.DEFAULT_SPACE,
            self.DEFAULT_SPACE,
        )
        section2.setLayout(section2_layout)
        self.layout.addWidget(section2)

        line_input_layout = QHBoxLayout()
        section2_layout.addLayout(line_input_layout)
        self.line_input = NumberLineEdit(self)
        self.line_input.setValue(self.DEFAULT_LINES_PER_FILE)
        # For .csv files the splitter counts records: a quoted field with a
        # line break makes one record that spans several physical lines.
        self.line_input.setToolTip(
            "Data rows per output file. For .csv files, a row with a quoted "
            "line break counts as one row."
        )
        line_input_layout.addWidget(QLabel("Lines per file:"))
        line_input_layout.addWidget(self.line_input)

        encoding_layout = QHBoxLayout()
        section2_layout.addLayout(encoding_layout)
        self.encoding_combo = QComboBox(self)
        for label, codec in ENCODINGS:
            self.encoding_combo.addItem(label, codec)
        self.encoding_combo.setToolTip(
            "Text encoding of the source file. Output parts use the same "
            "encoding. UTF-8 parts keep a byte order mark only when the "
            "source file has one."
        )
        # Reading the file again with the new encoding updates the line count
        # and clears any earlier decode error.
        self.encoding_combo.currentIndexChanged.connect(self.handle_encoding_changed)
        encoding_layout.addWidget(QLabel("Encoding:"))
        encoding_layout.addWidget(self.encoding_combo)

        self.include_header_checkbox = QCheckBox("Include header in each part")
        self.include_header_checkbox.setChecked(True)
        section2_layout.addWidget(self.include_header_checkbox)

        # QProgressBar
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        # self.progress_bar.setVisible(False)
        self.layout.addWidget(self.progress_bar)

        # QHBoxLayout
        self.button_layout = QHBoxLayout()
        self.split_button = QPushButton("Split File")
        self.split_button.clicked.connect(self.split_file)
        self.button_layout.addWidget(self.split_button)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancel_current_operation)
        self.cancel_button.setEnabled(False)
        self.button_layout.addWidget(self.cancel_button)

        self.layout.addLayout(self.button_layout)

        self.setLayout(self.layout)

        self.file_path = ""
        self.total_lines = 0
        # True only after the current file was counted with the current
        # encoding, so Split never runs on a file that failed to decode.
        self.file_ready = False
        self.count_thread = None
        self.count_worker = None
        self.split_thread = None
        self.split_worker = None
        self.is_closing = False

    def select_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select File",
            "",
            "CSV Files (*.csv);;Text Files (*.txt);;XML Files (*.xml);;"
            "All Files (*)",
        )
        if file_path:
            self.file_path = file_path
            self.begin_count(file_path)

    def selected_encoding(self):
        return self.encoding_combo.currentData() or DEFAULT_ENCODING

    def handle_encoding_changed(self, _index):
        # Only re-read when a file is selected and no worker is running. The
        # combo is disabled while a worker runs, so this is a safety check.
        if self.file_path and not self.count_worker and not self.split_worker:
            self.begin_count(self.file_path)

    def set_inputs_enabled(self, enabled):
        self.select_button.setEnabled(enabled)
        self.encoding_combo.setEnabled(enabled)

    def begin_count(self, file_path):
        self.total_lines = 0
        self.file_ready = False
        self.progress_bar.setValue(0)
        self.file_label.setText(
            f"Counting lines in {os.path.basename(file_path)}..."
        )
        self.set_inputs_enabled(False)
        self.split_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.start_count_lines(file_path)

    def start_count_lines(self, file_path):
        self.count_thread = QThread(self)
        self.count_worker = CountLinesWorker(file_path, self.selected_encoding())
        self.count_worker.moveToThread(self.count_thread)
        self.count_thread.started.connect(self.count_worker.run)
        self.count_worker.finished.connect(self.handle_count_finished)
        self.count_worker.cancelled.connect(self.handle_count_cancelled)
        self.count_worker.error.connect(self.handle_count_error)
        self.count_worker.finished.connect(self.count_thread.quit)
        self.count_worker.cancelled.connect(self.count_thread.quit)
        self.count_worker.error.connect(self.count_thread.quit)
        self.count_worker.finished.connect(self.count_worker.deleteLater)
        self.count_worker.cancelled.connect(self.count_worker.deleteLater)
        self.count_worker.error.connect(self.count_worker.deleteLater)
        self.count_thread.finished.connect(self.count_thread.deleteLater)
        self.count_thread.finished.connect(self.clear_count_worker)
        self.count_thread.start()

    def clear_count_worker(self):
        self.count_thread = None
        self.count_worker = None
        self.cancel_button.setEnabled(False)
        if not self.is_closing:
            self.set_inputs_enabled(True)

    def handle_count_finished(self, file_path, total_lines):
        if self.is_closing or file_path != self.file_path:
            return

        self.total_lines = total_lines
        self.file_ready = True
        self.file_label.setText(
            f"Selected File: {os.path.basename(file_path)} "
            f"({self.total_lines:,} lines)"
        )
        self.split_button.setEnabled(True)

    def handle_count_cancelled(self, file_path):
        if self.is_closing or file_path != self.file_path:
            return

        self.file_path = ""
        self.total_lines = 0
        self.file_label.setText("No file selected")
        self.split_button.setEnabled(False)

    def handle_count_error(self, file_path, message):
        if self.is_closing or file_path != self.file_path:
            return

        # Keep the file selected so a new encoding choice can re-read it.
        self.total_lines = 0
        self.file_ready = False
        self.file_label.setText(
            f"Could not read {os.path.basename(file_path)}. "
            "Choose another encoding or file."
        )
        self.split_button.setEnabled(False)
        QMessageBox.critical(self, "Error", message)

    def cancel_split(self):
        if self.split_worker:
            self.split_worker.request_cancel()

    def cancel_count(self):
        if self.count_worker:
            self.count_worker.request_cancel()

    def cancel_current_operation(self):
        # The same button is used for line counting and splitting, but only one
        # worker can run at a time. Route the request to the active worker.
        if self.count_worker:
            self.cancel_count()
        elif self.split_worker:
            self.cancel_split()

    def closeEvent(self, event):
        self.is_closing = True
        self.cancel_count()
        self.cancel_split()
        self.wait_for_worker_threads()
        super().closeEvent(event)

    def wait_for_worker_threads(self):
        for thread in (self.split_thread, self.count_thread):
            if thread and thread.isRunning():
                thread.quit()
                thread.wait()

    def split_file(self):
        if not self.file_path or not self.file_ready:
            QMessageBox.warning(self, "Warning", "Please select a file first.")
            return

        lines_per_file = self.line_input.value()
        if lines_per_file <= 0:
            QMessageBox.warning(
                self,
                "Warning",
                "Lines per file must be a positive number.",
            )
            return

        include_header = self.include_header_checkbox.isChecked()

        self.progress_bar.setMaximum(self.total_lines)
        self.progress_bar.setValue(0)
        self.set_inputs_enabled(False)
        self.split_button.setEnabled(False)
        self.cancel_button.setEnabled(True)

        self.split_thread = QThread(self)
        self.split_worker = SplitFileWorker(
            self.file_path,
            lines_per_file,
            include_header,
            self.selected_encoding(),
        )
        self.split_worker.moveToThread(self.split_thread)
        self.split_thread.started.connect(self.split_worker.run)
        self.split_worker.progress.connect(self.handle_split_progress)
        self.split_worker.finished.connect(self.handle_split_finished)
        self.split_worker.cancelled.connect(self.handle_split_cancelled)
        self.split_worker.error.connect(self.handle_split_error)
        self.split_worker.finished.connect(self.split_thread.quit)
        self.split_worker.cancelled.connect(self.split_thread.quit)
        self.split_worker.error.connect(self.split_thread.quit)
        self.split_worker.finished.connect(self.split_worker.deleteLater)
        self.split_worker.cancelled.connect(self.split_worker.deleteLater)
        self.split_worker.error.connect(self.split_worker.deleteLater)
        self.split_thread.finished.connect(self.split_thread.deleteLater)
        self.split_thread.finished.connect(self.clear_split_worker)
        self.split_thread.start()

    def handle_split_progress(self, lines_processed):
        next_value = self.progress_bar.value() + lines_processed
        self.progress_bar.setValue(min(next_value, self.progress_bar.maximum()))

    def handle_split_finished(self, output_files):
        if self.progress_bar.value() < self.progress_bar.maximum():
            self.progress_bar.setValue(self.progress_bar.maximum())

        if self.is_closing:
            return

        QMessageBox.information(
            self,
            "Success",
            f"File successfully split into {len(output_files)} parts.",
        )

    def handle_split_cancelled(self):
        if self.is_closing:
            return

        QMessageBox.information(
            self,
            "Cancelled",
            "File splitting has been cancelled.",
        )

    def handle_split_error(self, message):
        if self.is_closing:
            return

        QMessageBox.critical(self, "Error", f"Could not split file:\n{message}")

    def clear_split_worker(self):
        self.split_thread = None
        self.split_worker = None
        if self.is_closing:
            return
        self.cancel_button.setEnabled(False)
        self.set_inputs_enabled(True)
        self.split_button.setEnabled(bool(self.file_path) and self.file_ready)


def get_platform_icon():
    if getattr(sys, 'frozen', False):  # we are running in a bundle
        basedir = sys._MEIPASS
    else:
        basedir = os.path.dirname(__file__)

    # Qt on Linux usually has no .icns image plugin, so Linux uses the PNG.
    if sys.platform.startswith("win"):
        icon_path = os.path.join(basedir, 'app_icon.ico')
    elif sys.platform == "darwin":
        icon_path = os.path.join(basedir, 'app_icon.icns')
    else:
        icon_path = os.path.join(basedir, 'app_icon.png')

    return QIcon(icon_path)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    icon = get_platform_icon()
    app.setWindowIcon(icon)

    splitter = CSVSplitter()
    splitter.show()

    sys.exit(app.exec())
