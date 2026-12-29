import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import split_logic
from split_logic import SplitCancelled, count_lines, split_csv_file


def test_split_csv_file(tmp_path):
    # Create a temporary CSV file with a header and five lines
    input_file = tmp_path / "sample.csv"
    content = "header1,header2\n" + "\n".join(f"val{i},val{i}" for i in range(5)) + "\n"
    input_file.write_text(content)

    # Split into files with at most 2 lines per part (excluding header)
    output_files = split_csv_file(str(input_file), lines_per_file=2, include_header=True)

    assert len(output_files) == 3

    expected_names = [
        tmp_path / "sample_1_of_3.csv",
        tmp_path / "sample_2_of_3.csv",
        tmp_path / "sample_3_of_3.csv",
    ]
    assert [os.path.abspath(p) for p in output_files] == [str(p) for p in expected_names]

    # Verify contents of each part
    parts = [p.read_text().splitlines() for p in expected_names]

    assert parts[0] == ["header1,header2", "val0,val0", "val1,val1"]
    assert parts[1] == ["header1,header2", "val2,val2", "val3,val3"]
    assert parts[2] == ["header1,header2", "val4,val4"]


def test_split_csv_file_without_header(tmp_path):
    input_file = tmp_path / "sample.txt"
    input_file.write_text("line0\nline1\nline2\n")

    output_files = split_csv_file(str(input_file), lines_per_file=2, include_header=False)

    assert [os.path.basename(p) for p in output_files] == [
        "sample_1_of_2.txt",
        "sample_2_of_2.txt",
    ]
    assert (tmp_path / "sample_1_of_2.txt").read_text().splitlines() == ["line0", "line1"]
    assert (tmp_path / "sample_2_of_2.txt").read_text().splitlines() == ["line2"]


def test_split_csv_file_rejects_non_positive_line_count(tmp_path):
    input_file = tmp_path / "sample.csv"
    input_file.write_text("header\nrow\n")

    with pytest.raises(ValueError, match="positive"):
        split_csv_file(str(input_file), lines_per_file=0)

    assert sorted(p.name for p in tmp_path.iterdir()) == ["sample.csv"]


def test_split_csv_file_does_not_overwrite_existing_output(tmp_path):
    input_file = tmp_path / "sample.csv"
    input_file.write_text("header\nrow1\nrow2\n")
    existing_output = tmp_path / "sample_1_of_2.csv"
    existing_output.write_text("keep me\n")

    with pytest.raises(FileExistsError, match="sample_1_of_2.csv"):
        split_csv_file(str(input_file), lines_per_file=1)

    assert existing_output.read_text() == "keep me\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "sample.csv",
        "sample_1_of_2.csv",
    ]


def test_split_csv_file_raises_on_invalid_utf8(tmp_path):
    input_file = tmp_path / "bad.csv"
    input_file.write_bytes(b"header\nvalid\n\xff\n")

    with pytest.raises(UnicodeDecodeError):
        split_csv_file(str(input_file), lines_per_file=1)

    assert sorted(p.name for p in tmp_path.iterdir()) == ["bad.csv"]


def test_split_csv_file_cleans_up_temporary_files_when_cancelled(tmp_path):
    input_file = tmp_path / "sample.csv"
    input_file.write_text("header\nrow1\nrow2\nrow3\n")
    cancellation_checks = 0

    def cancel_after_two_parts():
        nonlocal cancellation_checks
        cancellation_checks += 1
        return cancellation_checks > 3

    with pytest.raises(SplitCancelled, match="cancel"):
        split_csv_file(
            str(input_file),
            lines_per_file=1,
            should_cancel=cancel_after_two_parts,
        )

    assert sorted(p.name for p in tmp_path.iterdir()) == ["sample.csv"]


def test_split_csv_file_honors_cancel_on_final_progress(tmp_path):
    input_file = tmp_path / "sample.csv"
    input_file.write_text("header\nrow1\nrow2\n")
    progress = []

    with pytest.raises(SplitCancelled):
        split_csv_file(
            str(input_file),
            lines_per_file=1,
            progress_callback=progress.append,
            should_cancel=lambda: bool(progress),
        )

    assert progress == [3]
    assert list(tmp_path.iterdir()) == [input_file]


@pytest.mark.parametrize("cancel_after", [1, 2])
def test_split_csv_file_rolls_back_parts_when_cancelled_during_rename(
    tmp_path, monkeypatch, cancel_after
):
    input_file = tmp_path / "sample.csv"
    input_file.write_text("header\nrow1\nrow2\n")
    renamed = []
    replace = os.replace

    def record_rename(source, destination):
        replace(source, destination)
        renamed.append(os.path.basename(destination))

    monkeypatch.setattr(split_logic.os, "replace", record_rename)

    with pytest.raises(SplitCancelled):
        split_csv_file(
            str(input_file),
            lines_per_file=1,
            should_cancel=lambda: len(renamed) >= cancel_after,
        )

    assert len(renamed) == cancel_after
    assert list(tmp_path.iterdir()) == [input_file]


def test_split_csv_file_batches_progress_updates(tmp_path):
    input_file = tmp_path / "sample.csv"
    input_file.write_text(
        "header\n" + "\n".join(f"row{i}" for i in range(2500)) + "\n"
    )
    progress_calls = []

    split_csv_file(
        str(input_file),
        lines_per_file=5000,
        progress_callback=progress_calls.append,
    )

    assert sum(progress_calls) == 2501
    assert len(progress_calls) < 2501


def test_split_csv_file_cleans_up_temporary_file_when_write_fails(tmp_path, monkeypatch):
    input_file = tmp_path / "sample.csv"
    input_file.write_text("header\nrow1\n")
    real_open = open

    class FailingWriter:
        def __init__(self, wrapped):
            self.wrapped = wrapped

        def __enter__(self):
            self.wrapped.__enter__()
            return self

        def __exit__(self, exc_type, exc, traceback):
            return self.wrapped.__exit__(exc_type, exc, traceback)

        def write(self, _text):
            raise OSError("disk full")

        def writelines(self, _lines):
            raise OSError("disk full")

        def close(self):
            self.wrapped.close()

    def fail_temp_writes(path, mode="r", *args, **kwargs):
        opened_file = real_open(path, mode, *args, **kwargs)
        if mode == "x" and os.path.basename(path).startswith(".sample_"):
            return FailingWriter(opened_file)
        return opened_file

    monkeypatch.setattr(split_logic, "open", fail_temp_writes, raising=False)

    with pytest.raises(OSError, match="disk full"):
        split_csv_file(str(input_file), lines_per_file=1)

    assert sorted(p.name for p in tmp_path.iterdir()) == ["sample.csv"]


def test_split_csv_file_finalizes_without_hard_links(tmp_path, monkeypatch):
    input_file = tmp_path / "sample.csv"
    input_file.write_text("header\nrow1\nrow2\n")

    def fail_if_hard_linked(_source, _destination):
        raise OSError("hard links are not supported")

    monkeypatch.setattr(split_logic.os, "link", fail_if_hard_linked)

    output_files = split_csv_file(str(input_file), lines_per_file=1)

    assert [os.path.basename(p) for p in output_files] == [
        "sample_1_of_2.csv",
        "sample_2_of_2.csv",
    ]
    assert (tmp_path / "sample_1_of_2.csv").read_text().splitlines() == [
        "header",
        "row1",
    ]
    assert (tmp_path / "sample_2_of_2.csv").read_text().splitlines() == [
        "header",
        "row2",
    ]
    assert not any(p.name.startswith(".sample_") for p in tmp_path.iterdir())


def test_count_lines_can_be_cancelled(tmp_path):
    input_file = tmp_path / "sample.csv"
    input_file.write_text("header\nrow1\nrow2\n")
    cancel_checks = 0

    def cancel_after_first_iteration():
        nonlocal cancel_checks
        cancel_checks += 1
        return cancel_checks > 1

    with pytest.raises(SplitCancelled, match="cancelled"):
        count_lines(str(input_file), should_cancel=cancel_after_first_iteration)


def test_split_csv_file_keeps_quoted_multiline_record_together(tmp_path):
    # Row 1 has a quoted field with an embedded line break. It must stay in
    # one part and count as one record, not two lines.
    input_file = tmp_path / "multi.csv"
    input_file.write_text('id,note\n1,"line a\nline b"\n2,ok\n3,"say ""hi""\nthere"\n')

    output_files = split_csv_file(str(input_file), lines_per_file=1)

    assert [os.path.basename(p) for p in output_files] == [
        "multi_1_of_3.csv",
        "multi_2_of_3.csv",
        "multi_3_of_3.csv",
    ]
    assert (tmp_path / "multi_1_of_3.csv").read_text() == 'id,note\n1,"line a\nline b"\n'
    assert (tmp_path / "multi_2_of_3.csv").read_text() == "id,note\n2,ok\n"
    # Escaped quotes ("") must not end the quoted field early.
    assert (tmp_path / "multi_3_of_3.csv").read_text() == 'id,note\n3,"say ""hi""\nthere"\n'


def test_split_csv_file_keeps_multiline_header_together(tmp_path):
    input_file = tmp_path / "head.csv"
    input_file.write_text('id,"long\nname"\n1,a\n2,b\n')

    split_csv_file(str(input_file), lines_per_file=1)

    assert (tmp_path / "head_1_of_2.csv").read_text() == 'id,"long\nname"\n1,a\n'
    assert (tmp_path / "head_2_of_2.csv").read_text() == 'id,"long\nname"\n2,b\n'


def test_split_csv_file_progress_counts_physical_lines_for_multiline_records(tmp_path):
    # The GUI sets the progress maximum from count_lines(), so the total
    # progress must still equal the physical line count.
    input_file = tmp_path / "progress.csv"
    input_file.write_text('id,note\n1,"a\nb\nc"\n2,ok\n')
    updates = []

    split_csv_file(str(input_file), lines_per_file=1, progress_callback=updates.append)

    assert sum(updates) == count_lines(str(input_file)) == 5


def test_split_csv_file_rejects_quote_open_at_end_of_file(tmp_path):
    # Malformed input: the quote on line 3 never closes. The split stops,
    # names that line, and leaves no output or temporary files.
    input_file = tmp_path / "broken.csv"
    input_file.write_text('id,note\n1,ok\n2,"open\n3,x\n')

    with pytest.raises(ValueError, match="starts on line 3 is not closed before the end"):
        split_csv_file(str(input_file), lines_per_file=1)

    assert sorted(p.name for p in tmp_path.iterdir()) == ["broken.csv"]


def test_split_csv_file_rejects_open_quote_in_header(tmp_path):
    input_file = tmp_path / "header.csv"
    input_file.write_text('id,"note\n1,ok\n')

    with pytest.raises(ValueError, match="starts on line 1"):
        split_csv_file(str(input_file), lines_per_file=1)

    assert sorted(p.name for p in tmp_path.iterdir()) == ["header.csv"]


def test_split_csv_file_accepts_quote_closed_on_last_line_without_newline(tmp_path):
    # A file can end without a final newline. A quote that closes on that
    # last line is valid and must not raise.
    input_file = tmp_path / "end.csv"
    input_file.write_text('id,note\n1,"a\nb"')

    split_csv_file(str(input_file), lines_per_file=1)

    assert (tmp_path / "end_1_of_1.csv").read_text() == 'id,note\n1,"a\nb"'


def test_split_text_file_ignores_quotes(tmp_path):
    # Non-CSV files keep plain line splitting, even with unbalanced quotes.
    input_file = tmp_path / "log.txt"
    input_file.write_text('a "quote\nb\nc\n')

    output_files = split_csv_file(str(input_file), lines_per_file=1, include_header=False)

    assert len(output_files) == 3
    assert (tmp_path / "log_1_of_3.txt").read_text() == 'a "quote\n'


def test_split_csv_file_cancel_works_inside_unclosed_quote(tmp_path):
    # A stray quote on line 2 opens a record that never closes. Cancel must
    # still fire while that record is being collected, not after EOF.
    input_file = tmp_path / "stray.csv"
    input_file.write_text('id,note\n1,"open\n' + "".join(f"{i},x\n" for i in range(5000)))
    calls = 0

    def should_cancel():
        nonlocal calls
        calls += 1
        return calls > 100

    with pytest.raises(SplitCancelled):
        split_csv_file(str(input_file), lines_per_file=10, should_cancel=should_cancel)

    # Cancelled long before the 5,002 lines were read, and nothing is left.
    assert calls == 101
    assert sorted(p.name for p in tmp_path.iterdir()) == ["stray.csv"]


def test_split_csv_file_rejects_record_over_line_limit(tmp_path, monkeypatch):
    # An unclosed quote that runs past the limit fails with a clear error
    # instead of producing one huge part.
    monkeypatch.setattr(split_logic, "MAX_RECORD_LINES", 3)
    input_file = tmp_path / "stray.csv"
    input_file.write_text('id,note\n1,ok\n2,"open\n3,x\n4,x\n5,x\n')

    with pytest.raises(ValueError, match="starts on line 3"):
        split_csv_file(str(input_file), lines_per_file=1)

    assert sorted(p.name for p in tmp_path.iterdir()) == ["stray.csv"]


def test_split_csv_file_keeps_crlf_line_endings(tmp_path):
    input_file = tmp_path / "crlf.csv"
    input_file.write_bytes(b'id,note\r\n1,"a\r\nb"\r\n2,c\r\n')

    split_csv_file(str(input_file), lines_per_file=1)

    assert (tmp_path / "crlf_1_of_2.csv").read_bytes() == b'id,note\r\n1,"a\r\nb"\r\n'
    assert (tmp_path / "crlf_2_of_2.csv").read_bytes() == b"id,note\r\n2,c\r\n"


def test_count_lines_matches_split_progress_for_crlf(tmp_path):
    input_file = tmp_path / "crlf.csv"
    input_file.write_bytes(b"id\r\n1\r\n2\r\n")
    updates = []

    split_csv_file(str(input_file), lines_per_file=1, progress_callback=updates.append)

    assert sum(updates) == count_lines(str(input_file)) == 3


@pytest.mark.parametrize(
    "encoding, text",
    [
        ("cp1252", "name\ncaf\u00e9\n"),
        ("gb18030", "\u540d\u79f0\n\u4e2d\u6587\n"),
    ],
)
def test_split_csv_file_reads_and_writes_selected_encoding(tmp_path, encoding, text):
    input_file = tmp_path / "enc.csv"
    input_file.write_bytes(text.encode(encoding))

    split_csv_file(str(input_file), lines_per_file=1, encoding=encoding)

    header, row = text.splitlines()
    # Parts keep the source encoding, so Excel opens them the same way.
    assert (tmp_path / "enc_1_of_1.csv").read_bytes() == f"{header}\n{row}\n".encode(encoding)


@pytest.mark.parametrize(
    "encoding, text",
    [
        # Windows code pages: ① and ～ exist in cp932 but not strict shift_jis.
        ("cp932", "名前\n①～\n"),
        ("cp950", "名稱\n中文\n"),
    ],
)
def test_split_csv_file_supports_windows_code_pages(tmp_path, encoding, text):
    input_file = tmp_path / "win.csv"
    input_file.write_bytes(text.encode(encoding))

    split_csv_file(str(input_file), lines_per_file=1, encoding=encoding)

    assert (tmp_path / "win_1_of_1.csv").read_bytes() == text.encode(encoding)


# Stray quotes: a quote inside a field that is not quoted is literal text
# (as in Excel and Python csv), so it must not join rows.
@pytest.mark.parametrize("delimiter", [",", ";", "\t", "|"])
def test_split_csv_file_stray_quotes_do_not_join_rows(tmp_path, delimiter):
    d = delimiter
    rows = [f"id{d}item", f'1{d}12" ruler', f"2{d}pen", f'3{d}5" nail', f"4{d}cup"]
    input_file = tmp_path / "stray.csv"
    input_file.write_text("\n".join(rows) + "\n", encoding="utf-8")

    output_files = split_csv_file(str(input_file), lines_per_file=1, include_header=True)

    # Four data rows -> four parts; each part holds the header and one row.
    assert len(output_files) == 4
    for path, row in zip(output_files, rows[1:]):
        assert open(path, encoding="utf-8").read().splitlines() == [rows[0], row]


def test_split_csv_file_quoted_field_after_spaces_and_escaped_quotes(tmp_path):
    # A quote after leading spaces still opens a field; "" is an escaped quote.
    content = 'a,b\n1, "x, ""y""\nz"\n2,"12"" ruler"\n'
    input_file = tmp_path / "quoted.csv"
    input_file.write_text(content, encoding="utf-8")

    output_files = split_csv_file(str(input_file), lines_per_file=1, include_header=True)

    assert len(output_files) == 2
    assert open(output_files[0], encoding="utf-8", newline="").read() == 'a,b\n1, "x, ""y""\nz"\n'
    assert open(output_files[1], encoding="utf-8", newline="").read() == 'a,b\n2,"12"" ruler"\n'


@pytest.mark.parametrize("with_bom", [True, False])
def test_split_csv_file_keeps_utf8_bom_only_when_source_has_one(tmp_path, with_bom):
    # Excel needs the BOM to read UTF-8; parts match the source.
    data = "名字,值\n甲,1\n乙,2\n".encode("utf-8")
    bom = b"\xef\xbb\xbf"
    input_file = tmp_path / "bom.csv"
    input_file.write_bytes((bom if with_bom else b"") + data)

    output_files = split_csv_file(
        str(input_file), lines_per_file=1, include_header=True, encoding="utf-8-sig"
    )

    assert len(output_files) == 2
    for path in output_files:
        raw = open(path, "rb").read()
        assert raw.startswith(bom) == with_bom
        # Exactly one BOM, never doubled.
        assert raw.count(bom) == (1 if with_bom else 0)
