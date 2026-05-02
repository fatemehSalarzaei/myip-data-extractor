"""Tests for parser.py — stateless HTML extraction, no browser required."""
import pytest

from parser import MyIPParser, ParserConfig, TableParseError


# ---------------------------------------------------------------------------
# HTML fixtures
# ---------------------------------------------------------------------------

_VALID_TABLE_HTML = """
<html><body>
<table>
  <thead>
    <tr>
      <th>No</th>
      <th>Web Site</th>
      <th>IP Address</th>
      <th>Hosting Company</th>
      <th>IP Location</th>
      <th>City</th>
      <th>Popular Rating</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>1</td>
      <td>example.com</td>
      <td>23.227.38.1</td>
      <td>Shopify Inc.</td>
      <td>US</td>
      <td>Ottawa</td>
      <td>12345</td>
    </tr>
    <tr>
      <td>2</td>
      <td>other.com</td>
      <td>23.227.38.2</td>
      <td>Shopify Inc.</td>
      <td>US</td>
      <td>Ottawa</td>
      <td>67890</td>
    </tr>
  </tbody>
</table>
</body></html>
"""

_HEADER_ONLY_TABLE_HTML = """
<html><body>
<table>
  <thead>
    <tr>
      <th>No</th><th>Web Site</th><th>IP Address</th>
      <th>Hosting Company</th><th>IP Location</th><th>City</th><th>Popular Rating</th>
    </tr>
  </thead>
</table>
</body></html>
"""

_NO_TABLE_HTML = "<html><body><p>Nothing here.</p></body></html>"

_NBSP_HTML = """
<html><body>
<table>
  <thead>
    <tr>
      <th>No</th><th>Web\xa0Site</th><th>IP\xa0Address</th>
      <th>Hosting\xa0Company</th><th>IP\xa0Location</th><th>City</th><th>Popular\xa0Rating</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>1</td><td>\xa0cool.com\xa0</td><td>1.2.3.4</td>
      <td>ACME</td><td>DE</td><td>Berlin</td><td>999</td>
    </tr>
  </tbody>
</table>
</body></html>
"""

_POSITIONAL_FALLBACK_HTML = """
<html><body>
<table>
  <tr>
    <td>1</td>
    <td>fallback.com</td>
    <td>10.0.0.1</td>
    <td>Host Co</td>
    <td>GB</td>
    <td>London</td>
    <td>555</td>
  </tr>
</table>
</body></html>
"""


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestMyIPParserValidTable:
    def setup_method(self):
        self.parser = MyIPParser()

    def test_returns_correct_row_count(self):
        rows = self.parser.parse(_VALID_TABLE_HTML, page=1)
        assert len(rows) == 2

    def test_row_contains_expected_keys(self):
        rows = self.parser.parse(_VALID_TABLE_HTML, page=1)
        expected_keys = {
            "_page", "no", "web_site", "website_ip_address",
            "web_hosting_company", "web_hosting_location",
            "web_hosting_city", "world_site_popular_rating",
        }
        assert set(rows[0].keys()) == expected_keys

    def test_first_row_values(self):
        rows = self.parser.parse(_VALID_TABLE_HTML, page=1)
        row = rows[0]
        assert row["no"] == "1"
        assert row["web_site"] == "example.com"
        assert row["website_ip_address"] == "23.227.38.1"
        assert row["web_hosting_company"] == "Shopify Inc."
        assert row["web_hosting_location"] == "US"
        assert row["web_hosting_city"] == "Ottawa"
        assert row["world_site_popular_rating"] == "12345"

    def test_page_number_injected(self):
        rows = self.parser.parse(_VALID_TABLE_HTML, page=7)
        assert all(r["_page"] == 7 for r in rows)


class TestMyIPParserEdgeCases:
    def setup_method(self):
        self.parser = MyIPParser()

    def test_raises_on_no_table(self):
        with pytest.raises(TableParseError, match="No data table found"):
            self.parser.parse(_NO_TABLE_HTML, page=1)

    def test_raises_on_header_only_table(self):
        with pytest.raises(TableParseError, match="No data rows found"):
            self.parser.parse(_HEADER_ONLY_TABLE_HTML, page=1)

    def test_nbsp_normalised_in_cell_values(self):
        rows = self.parser.parse(_NBSP_HTML, page=1)
        assert rows[0]["web_site"] == "cool.com"

    def test_positional_fallback_when_no_headers(self):
        rows = self.parser.parse(_POSITIONAL_FALLBACK_HTML, page=1)
        assert len(rows) == 1
        assert rows[0]["web_site"] == "fallback.com"
        assert rows[0]["website_ip_address"] == "10.0.0.1"

    def test_custom_css_selector(self):
        html = """
        <html><body>
        <table id="noise"><tr><td>skip</td></tr></table>
        <table id="data">
          <tr><th>No</th><th>Web Site</th><th>IP Address</th>
              <th>Hosting Company</th><th>IP Location</th><th>City</th><th>Popular Rating</th></tr>
          <tr><td>1</td><td>sel.com</td><td>5.5.5.5</td>
              <td>Host</td><td>FR</td><td>Paris</td><td>100</td></tr>
        </table>
        </body></html>
        """
        parser = MyIPParser(ParserConfig(table_selector="#data"))
        rows = parser.parse(html, page=1)
        assert len(rows) == 1
        assert rows[0]["web_site"] == "sel.com"
