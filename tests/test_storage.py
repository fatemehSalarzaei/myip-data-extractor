"""Tests for storage.py — Storage (JSON) and ImmediateFileWriter (JSONL deduplication)."""
import json
from pathlib import Path

import pytest

from storage import ImmediateFileWriter, Storage


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_row(page: int, site: str = "example.com") -> dict:
    return {"_page": page, "web_site": site, "no": "1"}


def _read_jl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


# ---------------------------------------------------------------------------
# Storage (JSON)
# ---------------------------------------------------------------------------

class TestStorage:
    def test_saves_json_file(self, tmp_path):
        output = tmp_path / "out.json"
        storage = Storage(str(output))
        storage.save({"rows": [1, 2, 3]})
        assert output.exists()
        data = json.loads(output.read_text())
        assert data["rows"] == [1, 2, 3]

    def test_overwrites_on_second_save(self, tmp_path):
        output = tmp_path / "out.json"
        storage = Storage(str(output))
        storage.save({"v": 1})
        storage.save({"v": 2})
        assert json.loads(output.read_text())["v"] == 2

    def test_creates_parent_directories(self, tmp_path):
        output = tmp_path / "subdir" / "nested" / "out.json"
        Storage(str(output)).save({})
        assert output.exists()


# ---------------------------------------------------------------------------
# ImmediateFileWriter — basic write
# ---------------------------------------------------------------------------

class TestImmediateFileWriterWrite:
    def test_writes_single_dict(self, tmp_path):
        path = tmp_path / "out.jl"
        with ImmediateFileWriter(str(path)) as writer:
            writer.write(_make_row(1))
        records = _read_jl(path)
        assert len(records) == 1
        assert records[0]["web_site"] == "example.com"

    def test_writes_list_of_dicts(self, tmp_path):
        path = tmp_path / "out.jl"
        rows = [_make_row(1, "a.com"), _make_row(1, "b.com")]
        with ImmediateFileWriter(str(path)) as writer:
            writer.write(rows)
        records = _read_jl(path)
        assert len(records) == 2

    def test_adds_scraped_at_timestamp(self, tmp_path):
        path = tmp_path / "out.jl"
        with ImmediateFileWriter(str(path)) as writer:
            writer.write(_make_row(1))
        record = _read_jl(path)[0]
        assert "_scraped_at" in record

    def test_raises_outside_context_manager(self, tmp_path):
        writer = ImmediateFileWriter(str(tmp_path / "out.jl"))
        with pytest.raises(RuntimeError, match="context manager"):
            writer.write(_make_row(1))

    def test_creates_parent_directories(self, tmp_path):
        path = tmp_path / "deep" / "dir" / "out.jl"
        with ImmediateFileWriter(str(path)) as writer:
            writer.write(_make_row(1))
        assert path.exists()


# ---------------------------------------------------------------------------
# ImmediateFileWriter — deduplication
# ---------------------------------------------------------------------------

class TestImmediateFileWriterDeduplication:
    def test_skips_page_already_in_file(self, tmp_path):
        path = tmp_path / "out.jl"

        # First run — write page 1.
        with ImmediateFileWriter(str(path)) as writer:
            writer.write(_make_row(1, "first.com"))

        # Second run — same page 1 must be skipped.
        with ImmediateFileWriter(str(path)) as writer:
            writer.write(_make_row(1, "duplicate.com"))

        records = _read_jl(path)
        assert len(records) == 1
        assert records[0]["web_site"] == "first.com"

    def test_writes_new_page_after_resume(self, tmp_path):
        path = tmp_path / "out.jl"

        with ImmediateFileWriter(str(path)) as writer:
            writer.write(_make_row(1, "first.com"))

        with ImmediateFileWriter(str(path)) as writer:
            writer.write(_make_row(2, "second.com"))

        records = _read_jl(path)
        assert len(records) == 2
        sites = {r["web_site"] for r in records}
        assert sites == {"first.com", "second.com"}

    def test_seen_pages_updated_within_same_run(self, tmp_path):
        path = tmp_path / "out.jl"

        with ImmediateFileWriter(str(path)) as writer:
            writer.write(_make_row(1, "a.com"))
            # Writing page 1 again in the same run must also be deduplicated.
            writer.write(_make_row(1, "b.com"))

        records = _read_jl(path)
        assert len(records) == 1
        assert records[0]["web_site"] == "a.com"

    def test_multiple_rows_per_page_all_skipped(self, tmp_path):
        path = tmp_path / "out.jl"
        page_rows = [_make_row(3, f"site{i}.com") for i in range(5)]

        with ImmediateFileWriter(str(path)) as writer:
            writer.write(page_rows)

        # All 5 rows share _page=3; second run must skip all of them.
        with ImmediateFileWriter(str(path)) as writer:
            writer.write([_make_row(3, f"dup{i}.com") for i in range(5)])

        records = _read_jl(path)
        assert len(records) == 5
        assert all(r["web_site"].startswith("site") for r in records)

    def test_handles_missing_page_key(self, tmp_path):
        path = tmp_path / "out.jl"
        row_without_page = {"web_site": "noop.com"}

        with ImmediateFileWriter(str(path)) as writer:
            writer.write(row_without_page)

        # Records without _page are always written (no dedup key available).
        with ImmediateFileWriter(str(path)) as writer:
            writer.write(row_without_page)

        records = _read_jl(path)
        assert len(records) == 2

    def test_empty_file_on_first_run(self, tmp_path):
        path = tmp_path / "out.jl"
        assert not path.exists()

        with ImmediateFileWriter(str(path)) as writer:
            writer.write(_make_row(1))

        assert path.exists()
        assert len(_read_jl(path)) == 1
