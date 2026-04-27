import datetime
import json
import logging
from pathlib import Path
from typing import Any, Union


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

    Usage::

        with ImmediateFileWriter("output.jl") as writer:
            writer.write(page_rows)  # list[dict] or a single dict
    """

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.logger = logging.getLogger("myip_ms_scraper")
        self._file = None

    def __enter__(self) -> "ImmediateFileWriter":
        if self.path.parent and str(self.path.parent) != ".":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self.path.open("a", encoding="utf-8")
        self.logger.info("ImmediateFileWriter opened %s", self.path)
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self._file is not None:
            try:
                self._file.close()
            except OSError as error:
                self.logger.error("Failed to close JL file: %s", error)
        return False

    def write(self, item: Union[dict[str, Any], list[dict[str, Any]]]) -> None:
        """Serialize *item* (single dict or list of dicts) as JSON Lines.

        Each record is flushed to disk immediately after being written.
        A UTC timestamp (_scraped_at) is added to every record.
        """
        if self._file is None:
            raise RuntimeError("ImmediateFileWriter must be used as a context manager.")

        records: list[dict[str, Any]] = item if isinstance(item, list) else [item]
        timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()

        for record in records:
            try:
                enriched = {**record, "_scraped_at": timestamp}
                self._file.write(json.dumps(enriched, ensure_ascii=False) + "\n")
                self._file.flush()
            except OSError as error:
                self.logger.error("Failed to write record to JL file: %s", error)
