import datetime
import json
import logging
from pathlib import Path
from typing import Any, TextIO


class Storage:
    """Persists scraped data as a JSON file."""

    def __init__(self, output_path: str):
        self.path = Path(output_path)
        self.logger = logging.getLogger("myip_ms_scraper")

    def save(self, data: Any) -> None:
        if self.path.parent and str(self.path.parent) != ".":
            self.path.parent.mkdir(parents=True, exist_ok=True)

        with self.path.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)

        self.logger.info("Saved to %s", self.path)


class ImmediateFileWriter:
    """Writes scraped items to a JSON Lines file immediately after each page.

    Deduplication: on open, the existing file is scanned for ``_page`` values
    already present. Any records whose ``_page`` matches a previously written
    page are silently skipped on subsequent writes. This prevents duplicate rows
    when a run is resumed from a checkpoint.

    Usage::

        with ImmediateFileWriter("output.jl") as writer:
            writer.write(page_rows)  # list[dict] or a single dict
    """

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.logger = logging.getLogger("myip_ms_scraper")
        self._file: TextIO | None = None
        self._seen_pages: set[int] = set()

    def __enter__(self) -> "ImmediateFileWriter":
        if self.path.parent and str(self.path.parent) != ".":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._seen_pages = self._load_existing_pages()
        if self._seen_pages:
            self.logger.info(
                "ImmediateFileWriter: %d page(s) already in %s — duplicates will be skipped.",
                len(self._seen_pages),
                self.path,
            )
        self._file = self.path.open("a", encoding="utf-8")
        self.logger.info("ImmediateFileWriter opened %s", self.path)
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self._file is not None:
            try:
                self._file.close()
            except OSError as error:
                self.logger.error("Failed to close JL file: %s", error)

    def _load_existing_pages(self) -> set[int]:
        """Return the set of ``_page`` values already present in the output file."""
        if not self.path.exists():
            return set()
        pages: set[int] = set()
        try:
            with self.path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                        if "_page" in record:
                            pages.add(int(record["_page"]))
                    except (json.JSONDecodeError, ValueError, KeyError):
                        continue
        except OSError as error:
            self.logger.warning(
                "Could not read existing JL file for deduplication: %s", error
            )
        return pages

    def write(self, item: dict[str, Any] | list[dict[str, Any]]) -> None:
        """Serialize *item* (single dict or list of dicts) as JSON Lines.

        Each record is flushed to disk immediately after being written.
        Records whose ``_page`` was already present in the file on open are
        skipped. Deduplication is evaluated per-page at the start of each
        call so that all rows belonging to a new page are always written
        together — only previously-seen pages are dropped.
        A UTC timestamp (``_scraped_at``) is added to every record.
        """
        if self._file is None:
            raise RuntimeError("ImmediateFileWriter must be used as a context manager.")

        records: list[dict[str, Any]] = item if isinstance(item, list) else [item]
        timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()

        # Determine which pages in this batch are genuinely new before writing
        # any records. This ensures all rows for a new page are written even
        # when multiple rows share the same _page value.
        pages_in_batch = {
            int(r["_page"]) for r in records if "_page" in r
        }
        new_pages = pages_in_batch - self._seen_pages
        skipped = pages_in_batch - new_pages
        if skipped:
            self.logger.debug("Skipping %d already-seen page(s): %s.", len(skipped), sorted(skipped))

        for record in records:
            page = record.get("_page")
            if page is not None and int(page) not in new_pages:
                continue
            try:
                enriched = {**record, "_scraped_at": timestamp}
                self._file.write(json.dumps(enriched, ensure_ascii=False) + "\n")
                self._file.flush()
            except OSError as error:
                self.logger.error("Failed to write record to JL file: %s", error)

        self._seen_pages.update(new_pages)
