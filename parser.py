from dataclasses import dataclass
from typing import Any

from bs4 import BeautifulSoup, Tag

from utils import normalize_text


class TableParseError(Exception):
    pass


# Maps output key -> substrings that may appear in the matching header (case-insensitive).
_COLUMN_MATCHERS: list[tuple[str, list[str]]] = [
    ("no", ["no"]),
    ("web_site", ["web site"]),
    ("website_ip_address", ["ip address"]),
    ("web_hosting_company", ["hosting company", "ip owner"]),
    ("web_hosting_location", ["ip location", "location"]),
    ("web_hosting_city", ["city"]),
    ("world_site_popular_rating", ["popular rating"]),
]

# Positional fallback: column index -> output key (matches observed page layout).
_COLUMN_POSITIONS: dict[int, str] = {
    0: "no",
    1: "web_site",
    2: "website_ip_address",
    3: "web_hosting_company",
    4: "web_hosting_location",
    5: "web_hosting_city",
    6: "world_site_popular_rating",
}


@dataclass
class ParserConfig:
    # Leave empty for auto-detection; set a CSS selector to force a specific table.
    table_selector: str = ""


class MyIPParser:
    """Extracts the 7 required columns from a myip.ms browse page."""

    def __init__(self, config: ParserConfig | None = None):
        self.config = config or ParserConfig()

    def parse(self, html: str, page: int) -> list[dict[str, Any]]:
        soup = BeautifulSoup(html, "lxml")
        table = self._find_data_table(soup)

        if table is None:
            raise TableParseError(f"No data table found on page {page}")

        col_index_map = self._detect_column_indices(table)
        rows = self._extract_rows(table, col_index_map, page)

        if not rows:
            raise TableParseError(f"No data rows found on page {page}")

        return rows

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _find_data_table(self, soup: BeautifulSoup) -> Tag | None:
        """Return the main data table using header detection, then fallback."""
        if self.config.table_selector:
            return soup.select_one(self.config.table_selector)

        # Prefer a table whose headers mention "web site" or "ip address".
        for table in soup.find_all("table"):
            header_blob = " ".join(self._get_header_texts(table)).lower()
            if "web site" in header_blob or "ip address" in header_blob:
                return table

        # Fallback: table with the most <tr> rows.
        all_tables: list[Tag] = soup.find_all("table")
        if not all_tables:
            return None
        return max(all_tables, key=lambda t: len(t.find_all("tr")))

    def _get_header_texts(self, table: Tag) -> list[str]:
        header_row = table.select_one("thead tr") or table.select_one("tr")
        if not header_row:
            return []
        return [
            normalize_text(th.get_text(" ", strip=True))
            for th in header_row.find_all("th")
        ]

    def _detect_column_indices(self, table: Tag) -> dict[str, int]:
        """Return {output_key: column_index} from header text, falling back to position map."""
        headers = self._get_header_texts(table)
        result: dict[str, int] = {}

        if headers:
            for col_key, matchers in _COLUMN_MATCHERS:
                for idx, header in enumerate(headers):
                    if any(m in header.lower() for m in matchers):
                        result[col_key] = idx
                        break

        # Fill any still-missing columns from the positional fallback.
        for pos_idx, col_key in _COLUMN_POSITIONS.items():
            if col_key not in result:
                result[col_key] = pos_idx

        return result

    def _extract_rows(
        self,
        table: Tag,
        col_index_map: dict[str, int],
        page: int,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []

        for tr in table.select("tr"):
            # Skip pure header rows.
            if tr.find_all("th", recursive=False) and not tr.find_all("td", recursive=False):
                continue

            cells = tr.find_all(["td", "th"], recursive=False)
            if not cells:
                continue

            cell_texts = [normalize_text(cell.get_text(" ", strip=True)) for cell in cells]

            # Only keep rows whose first cell is a plain number (= a data row).
            if not cell_texts or not cell_texts[0].isdigit():
                continue

            row: dict[str, Any] = {"_page": page}
            for col_key, col_idx in col_index_map.items():
                row[col_key] = cell_texts[col_idx] if col_idx < len(cell_texts) else ""

            rows.append(row)

        return rows
