import os
import uuid
from typing import Callable, Iterable, Iterator, List, Optional, Tuple


ProgressCallback = Callable[[int], None]
CancelCallback = Callable[[], bool]

# A queued Qt signal for every source line becomes expensive on large files.
# Batch progress notifications while still checking cancellation per line.
PROGRESS_BATCH_SIZE = 1000

# Upper bound on physical lines in one quoted CSV record. A real multiline
# field rarely needs more than a few lines. A larger count almost always means
# a stray or unclosed quote, which would otherwise make the splitter hold the
# rest of the file in memory as a single record.
MAX_RECORD_LINES = 10000

# Characters that can separate CSV fields. Comma is standard; semicolon is what
# Excel writes in many European locales; tab and pipe are common exports.
FIELD_DELIMITERS = frozenset(",;\t|")
UTF8_BOM = b"\xef\xbb\xbf"


def _scan_quotes(line: str, in_quotes: bool) -> bool:
    """Track RFC 4180 quote state through one physical line.

    Returns whether a quoted field is still open at the end of the line.

    A quote may open a field only at the start of the field: at the start of
    a line, or after a delimiter, optionally after spaces. Inside a quoted
    field, ``""`` is an escaped quote and a single ``"`` closes the field.
    A quote anywhere else, such as ``1,12" ruler``, is a stray quote. It is
    not valid CSV, but Excel and Python's csv module read it as literal
    text, so it is kept as text and does not change the quote state.
    Counting it would join rows silently, and stopping would reject files
    that other tools open fine.

    Unlike Python csv's default, a quote after leading spaces still opens a
    quoted field, and any of , ; tab | counts as a delimiter.
    """
    # Jump between quotes with str.find (C speed) instead of a Python loop
    # over every character: quoted exports have quotes on almost every line.
    length = len(line)
    pos = 0
    while True:
        j = line.find('"', pos)
        if j < 0:
            return in_quotes
        if in_quotes:
            if j + 1 < length and line[j + 1] == '"':
                pos = j + 2  # Escaped quote inside a quoted field.
                continue
            in_quotes = False
        else:
            # A quote opens a field only at the start of a field: skip
            # spaces back to a delimiter or the start of the line.
            k = j - 1
            while k >= 0 and line[k] == " ":
                k -= 1
            if k < 0 or line[k] in FIELD_DELIMITERS:
                in_quotes = True
            # Otherwise it is a stray quote: literal text, state unchanged.
        pos = j + 1


class SplitCancelled(RuntimeError):
    """Raised when a split operation is cancelled before completion."""


def _is_csv_path(file_path: str) -> bool:
    """Return True when the file should be split by CSV records, not lines."""
    return os.path.splitext(file_path)[1].lower() == ".csv"


def _iter_records(
    lines: Iterable[str],
    quote_aware: bool,
    check_cancelled: Optional[Callable[[], None]] = None,
    max_record_lines: Optional[int] = None,
) -> Iterator[Tuple[str, int]]:
    """Group physical lines into logical records.

    Yields ``(record_text, physical_line_count)``.

    When ``quote_aware`` is True, ``_scan_quotes`` tracks RFC 4180 quote state
    character by character. A record ends only when no quoted field is open,
    so a line break inside a quoted field belongs to that field. A quote inside
    a field that is not quoted is literal text and does not join rows. The original text is yielded
    unchanged, so delimiters, quoting, and line endings are preserved when
    the file is opened with ``newline=""``.

    ``check_cancelled`` runs for every physical line, so Cancel still works
    while a long quoted record is being collected.

    Risk: a stray or unclosed quote would join every following line into one
    record. When a record grows past ``max_record_lines`` lines, ValueError is
    raised with the line where the record started, so the user can fix the
    file instead of getting one huge part. A quote that is still open at end
    of file also raises ValueError with that line, because the file is not
    valid CSV and splitting it would hide the problem. split_csv_file then
    removes its temporary parts, so no partial output is left.
    """
    if not quote_aware:
        for line in lines:
            yield line, 1
        return

    # Read the module constant at call time so it can be tuned in one place.
    if max_record_lines is None:
        max_record_lines = MAX_RECORD_LINES

    buffer: List[str] = []
    open_quote = False
    record_start_line = 1
    line_number = 0
    for line in lines:
        if check_cancelled:
            check_cancelled()
        line_number += 1
        if not buffer:
            record_start_line = line_number
        buffer.append(line)
        if len(buffer) > max_record_lines:
            raise ValueError(
                f"A quoted field that starts on line {record_start_line} is "
                f"not closed after {max_record_lines:,} lines. Check the file "
                "for a stray or unclosed double quote."
            )
        # Fast path: most lines have no quotes and do not change the state.
        if open_quote or '"' in line:
            open_quote = _scan_quotes(line, open_quote)
        if not open_quote:
            yield "".join(buffer), len(buffer)
            buffer = []

    if buffer:
        # Lines are left only when a quote is still open at end of file.
        raise ValueError(
            f"A quoted field that starts on line {record_start_line} is not "
            "closed before the end of the file. Check the file for a stray "
            "or unclosed double quote."
        )


def count_lines(
    file_path: str,
    encoding: str = "utf-8-sig",
    should_cancel: Optional[CancelCallback] = None,
) -> int:
    """Count lines in a text file using strict decoding.

    Parameters
    ----------
    file_path: str
        Path to the input file.
    encoding: str, default "utf-8-sig"
        Text encoding used to read the file. Decode errors are raised instead
        of silently dropping bytes.
    should_cancel: callable, optional
        Called before and during counting. When it returns True,
        SplitCancelled is raised.
    """

    def check_cancelled() -> None:
        if should_cancel and should_cancel():
            raise SplitCancelled("Line count cancelled")

    total_lines = 0
    check_cancelled()
    # newline="" matches split_csv_file, so both count the same lines.
    with open(file_path, "r", encoding=encoding, newline="") as f:
        for _line in f:
            check_cancelled()
            total_lines += 1
    check_cancelled()
    return total_lines


def split_csv_file(
    file_path: str,
    lines_per_file: int,
    include_header: bool = True,
    encoding: str = "utf-8-sig",
    progress_callback: Optional[ProgressCallback] = None,
    should_cancel: Optional[CancelCallback] = None,
) -> List[str]:
    """Split a text-based file into multiple smaller files.

    Parameters
    ----------
    file_path: str
        Path to the input CSV (or text) file.
    lines_per_file: int
        Maximum number of records (excluding header) in each split file. For
        ``.csv`` files a record can span several physical lines when a quoted
        field contains line breaks. For other files a record is one line.
    include_header: bool, default True
        Whether to include the first line of the source file at the top of each
        split file.
    encoding: str, default "utf-8-sig"
        Text encoding used to read and write files. Decode errors are raised
        instead of silently dropping bytes.
    progress_callback: callable, optional
        Called with the number of newly processed source lines.
    should_cancel: callable, optional
        Called during processing. When it returns True, temporary output files
        are removed and SplitCancelled is raised.

    Returns
    -------
    List[str]
        Paths to the generated files.
    """
    if lines_per_file <= 0:
        raise ValueError("lines_per_file must be a positive integer")

    base_name = os.path.basename(file_path)
    name, ext = os.path.splitext(base_name)
    output_dir = os.path.dirname(file_path)
    run_id = uuid.uuid4().hex
    temporary_paths: List[str] = []
    # "utf-8-sig" reads files with or without a byte order mark. Write the
    # parts with a BOM only when the source has one: Excel on Windows needs
    # it to read UTF-8, and a source without one should stay without one.
    output_encoding = encoding
    if encoding.lower().replace("_", "-") == "utf-8-sig":
        with open(file_path, "rb") as probe:
            has_bom = probe.read(len(UTF8_BOM)) == UTF8_BOM
        output_encoding = "utf-8-sig" if has_bom else "utf-8"
    finalized_paths: List[str] = []
    pending_progress = 0
    active_output_file = None

    def check_cancelled() -> None:
        if should_cancel and should_cancel():
            raise SplitCancelled("Split cancelled")

    def flush_progress() -> None:
        nonlocal pending_progress
        if progress_callback and pending_progress:
            progress_callback(pending_progress)
            pending_progress = 0

    def report_progress(lines_processed: int) -> None:
        nonlocal pending_progress
        if not progress_callback:
            return

        pending_progress += lines_processed
        if pending_progress >= PROGRESS_BATCH_SIZE:
            flush_progress()

    def open_part(file_index: int, header: str):
        temporary_path = os.path.join(
            output_dir,
            f".{name}_{file_index}_of_{run_id}.tmp{ext}",
        )
        # newline="" writes "\r\n" and "\n" exactly as read, so the parts keep
        # the source line endings on every platform.
        out_file = open(temporary_path, "x", encoding=output_encoding, newline="")
        temporary_paths.append(temporary_path)
        try:
            if include_header:
                out_file.write(header)
        except Exception:
            out_file.close()
            raise
        return out_file

    try:
        # newline="" keeps "\r\n" in each line instead of translating it to
        # "\n", and is also what the csv module recommends for CSV input.
        with open(file_path, "r", encoding=encoding, newline="") as f:
            # CSV files are grouped into whole records so a quoted field with
            # an embedded line break is never cut across two output files.
            records = _iter_records(
                f,
                quote_aware=_is_csv_path(file_path),
                check_cancelled=check_cancelled,
            )

            header = ""
            if include_header:
                header, header_line_count = next(records, ("", 0))
                if header:
                    report_progress(header_line_count)

            file_index = 1
            lines_in_part = 0

            for record, physical_lines in records:
                check_cancelled()
                if active_output_file is None:
                    active_output_file = open_part(file_index, header)
                    lines_in_part = 0

                active_output_file.write(record)
                lines_in_part += 1
                # Progress stays in physical lines to match count_lines().
                report_progress(physical_lines)

                if lines_in_part >= lines_per_file:
                    active_output_file.close()
                    active_output_file = None
                    lines_in_part = 0
                    file_index += 1
                    check_cancelled()

            if active_output_file is not None:
                active_output_file.close()
                active_output_file = None

            # Flush a final partial batch so the GUI reaches the exact total.
            flush_progress()

        written_files = len(temporary_paths)
        output_paths = [
            os.path.join(output_dir, f"{name}_{i}_of_{written_files}{ext}")
            for i in range(1, written_files + 1)
        ]
        # Checking and renaming many parts can take time even after all
        # source lines have been read and the last progress update was sent.
        existing_paths = []
        for path in output_paths:
            check_cancelled()
            if os.path.exists(path):
                existing_paths.append(path)
        if existing_paths:
            raise FileExistsError(
                "Output file already exists: " + ", ".join(existing_paths)
            )

        for temporary_path, output_path in zip(temporary_paths, output_paths):
            check_cancelled()
            if os.path.exists(output_path):
                raise FileExistsError(f"Output file already exists: {output_path}")
            os.replace(temporary_path, output_path)
            finalized_paths.append(output_path)

        check_cancelled()
        return output_paths
    except Exception:
        if active_output_file is not None:
            active_output_file.close()
        for temporary_path in temporary_paths:
            if os.path.exists(temporary_path):
                os.remove(temporary_path)
        for finalized_path in finalized_paths:
            if os.path.exists(finalized_path):
                os.remove(finalized_path)
        raise
