"""Tests for utils.py — pure helper functions with no I/O or browser dependency."""
import os

import pytest

from utils import (
    get_env_bool,
    get_env_float,
    get_env_int,
    get_env_str,
    normalize_text,
    unique_headers,
)


# ---------------------------------------------------------------------------
# normalize_text
# ---------------------------------------------------------------------------

class TestNormalizeText:
    def test_collapses_whitespace(self):
        assert normalize_text("  hello   world  ") == "hello world"

    def test_replaces_nbsp(self):
        assert normalize_text("hello\xa0world") == "hello world"

    def test_empty_string(self):
        assert normalize_text("") == ""

    def test_tabs_and_newlines(self):
        assert normalize_text("a\t b\n c") == "a b c"

    def test_already_clean(self):
        assert normalize_text("clean text") == "clean text"


# ---------------------------------------------------------------------------
# unique_headers
# ---------------------------------------------------------------------------

class TestUniqueHeaders:
    def test_no_duplicates(self):
        assert unique_headers(["A", "B", "C"]) == ["A", "B", "C"]

    def test_single_duplicate(self):
        result = unique_headers(["Col", "Col"])
        assert result == ["Col", "Col_2"]

    def test_triple_duplicate(self):
        result = unique_headers(["X", "X", "X"])
        assert result == ["X", "X_2", "X_3"]

    def test_mixed_duplicates(self):
        result = unique_headers(["A", "B", "A", "C", "B"])
        assert result == ["A", "B", "A_2", "C", "B_2"]

    def test_empty_header_gets_column_index(self):
        result = unique_headers(["", "B"])
        assert result[0].startswith("column_")
        assert result[1] == "B"

    def test_nbsp_in_header(self):
        result = unique_headers(["Col\xa0A", "Col B"])
        assert result == ["Col A", "Col B"]


# ---------------------------------------------------------------------------
# get_env_int
# ---------------------------------------------------------------------------

class TestGetEnvInt:
    def test_returns_default_when_unset(self, monkeypatch):
        monkeypatch.delenv("_TEST_INT", raising=False)
        assert get_env_int("_TEST_INT", 42) == 42

    def test_parses_valid_int(self, monkeypatch):
        monkeypatch.setenv("_TEST_INT", "7")
        assert get_env_int("_TEST_INT", 0) == 7

    def test_returns_default_on_invalid(self, monkeypatch):
        monkeypatch.setenv("_TEST_INT", "not_a_number")
        assert get_env_int("_TEST_INT", 99) == 99

    def test_returns_default_on_empty(self, monkeypatch):
        monkeypatch.setenv("_TEST_INT", "")
        assert get_env_int("_TEST_INT", 5) == 5


# ---------------------------------------------------------------------------
# get_env_float
# ---------------------------------------------------------------------------

class TestGetEnvFloat:
    def test_returns_default_when_unset(self, monkeypatch):
        monkeypatch.delenv("_TEST_FLOAT", raising=False)
        assert get_env_float("_TEST_FLOAT", 1.5) == 1.5

    def test_parses_valid_float(self, monkeypatch):
        monkeypatch.setenv("_TEST_FLOAT", "3.14")
        assert get_env_float("_TEST_FLOAT", 0.0) == pytest.approx(3.14)

    def test_returns_default_on_invalid(self, monkeypatch):
        monkeypatch.setenv("_TEST_FLOAT", "abc")
        assert get_env_float("_TEST_FLOAT", 2.0) == 2.0


# ---------------------------------------------------------------------------
# get_env_bool
# ---------------------------------------------------------------------------

class TestGetEnvBool:
    @pytest.mark.parametrize("value", ["1", "true", "True", "TRUE", "yes", "Yes"])
    def test_truthy_values(self, monkeypatch, value):
        monkeypatch.setenv("_TEST_BOOL", value)
        assert get_env_bool("_TEST_BOOL", False) is True

    @pytest.mark.parametrize("value", ["0", "false", "no", "off"])
    def test_falsy_values(self, monkeypatch, value):
        monkeypatch.setenv("_TEST_BOOL", value)
        assert get_env_bool("_TEST_BOOL", True) is False

    def test_empty_string_returns_default(self, monkeypatch):
        # An empty env var is treated the same as unset — the default is returned.
        monkeypatch.setenv("_TEST_BOOL", "")
        assert get_env_bool("_TEST_BOOL", True) is True
        assert get_env_bool("_TEST_BOOL", False) is False

    def test_returns_default_when_unset(self, monkeypatch):
        monkeypatch.delenv("_TEST_BOOL", raising=False)
        assert get_env_bool("_TEST_BOOL", True) is True


# ---------------------------------------------------------------------------
# get_env_str
# ---------------------------------------------------------------------------

class TestGetEnvStr:
    def test_returns_value_when_set(self, monkeypatch):
        monkeypatch.setenv("_TEST_STR", "hello")
        assert get_env_str("_TEST_STR") == "hello"

    def test_returns_none_when_unset(self, monkeypatch):
        monkeypatch.delenv("_TEST_STR", raising=False)
        assert get_env_str("_TEST_STR") is None

    def test_returns_default_when_unset(self, monkeypatch):
        monkeypatch.delenv("_TEST_STR", raising=False)
        assert get_env_str("_TEST_STR", "fallback") == "fallback"

    def test_returns_none_on_empty_string(self, monkeypatch):
        monkeypatch.setenv("_TEST_STR", "")
        assert get_env_str("_TEST_STR") is None
