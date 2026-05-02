"""
Central configuration: URLs, timeouts, Tor settings, and scraper defaults.

Values are taken from environment variables (via ``utils`` helpers). Call
``load_dotenv()`` in the application entry point before reading settings.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

from utils import get_env_bool, get_env_float, get_env_int, get_env_str


# ---------------------------------------------------------------------------
# URL defaults (override with MYIP_* env vars where noted)
# ---------------------------------------------------------------------------

DEFAULT_MYIP_BASE_URL = "https://myip.ms"
DEFAULT_IPIFY_URL = "https://api.ipify.org"
DEFAULT_RATE_LIMIT_URL_FRAGMENT = "myip.ms/info/limitexcess"


@dataclass
class BrowserConfig:
    """Firefox + Tor SOCKS settings for :func:`browser.create_driver`."""

    tor_mode: str = "system"
    tor_host: str = "127.0.0.1"
    tor_port: int | None = None
    geckodriver_path: str | None = None
    headless: bool = False
    page_load_timeout: int = 30
    profile_dir: str | None = "./profiles/myip_selenium"
    tor_auto_start: bool = False
    tor_start_command: str | None = None
    tor_startup_timeout: int = 45
    tor_startup_poll_interval: float = 1.0
    page_load_strategy: str = "eager"
    block_images: bool = True
    block_fonts: bool = True


@dataclass
class ScraperConfig:
    """Runtime tuning for :class:`scraper.MyIPScraper`."""

    ip_start: str = "23.227.38.0"
    ip_end: str = "23.227.38.255"
    sort: str = "6"
    asc: str = "1"
    start_page: int = 1
    end_page: int = 5
    page_load_wait: float = 2.0
    page_ready_timeout: float = 10.0
    page_ready_poll_frequency: float = 0.25
    max_retries: int = 2
    retry_sleep_seconds: float = 90.0
    rate_limit_sleep_seconds: float = 3600.0
    rate_limit_max_retries: int = 1
    captcha_stabilize_seconds: float = 5.0
    captcha_stop_after_detect: bool = True
    inter_request_delay_min: float = 120.0
    inter_request_delay_max: float = 240.0
    max_pages_per_run: int = 2
    cache_enabled: bool = True
    cache_dir: str = ".cache"
    checkpoint_enabled: bool = True
    checkpoint_path: str = "state/myip_checkpoint.json"
    browser_profile_dir: str = "./profiles/myip_selenium"
    use_temp_profile: bool = False
    user_agent: str | None = None
    output_path: str = "output.json"
    jl_output_path: str = "output.jl"
    diagnostic_reports_dir: str = "reports"
    myip_base_url: str = DEFAULT_MYIP_BASE_URL
    rate_limit_url_fragment: str = DEFAULT_RATE_LIMIT_URL_FRAGMENT
    ipify_url: str = DEFAULT_IPIFY_URL


def ipify_url_from_env() -> str:
    """Public IP check endpoint (used by :func:`browser.get_current_ip`)."""
    return get_env_str("MYIP_IPIFY_URL", DEFAULT_IPIFY_URL) or DEFAULT_IPIFY_URL


def load_browser_config() -> BrowserConfig:
    """Build ``BrowserConfig`` from ``MYIP_*`` environment variables."""
    tor_port_raw = get_env_int("MYIP_TOR_PORT", 0)
    return BrowserConfig(
        tor_mode=get_env_str("MYIP_TOR_MODE", "system") or "system",
        tor_host=get_env_str("MYIP_TOR_HOST", "127.0.0.1") or "127.0.0.1",
        tor_port=tor_port_raw or None,
        geckodriver_path=get_env_str("MYIP_GECKODRIVER_PATH"),
        headless=get_env_bool("MYIP_HEADLESS", False),
        page_load_timeout=get_env_int("MYIP_PAGE_LOAD_TIMEOUT_SEC", 30),
        profile_dir=get_env_str("MYIP_BROWSER_PROFILE_DIR", "./profiles/myip_selenium")
        or "./profiles/myip_selenium",
        tor_auto_start=get_env_bool("MYIP_TOR_AUTO_START", False),
        tor_start_command=get_env_str("MYIP_TOR_START_COMMAND"),
        tor_startup_timeout=get_env_int("MYIP_TOR_STARTUP_TIMEOUT_SEC", 45),
        tor_startup_poll_interval=get_env_float("MYIP_TOR_STARTUP_POLL_INTERVAL", 1.0),
        page_load_strategy=get_env_str("MYIP_PAGE_LOAD_STRATEGY", "eager") or "eager",
        block_images=get_env_bool("MYIP_BLOCK_IMAGES", True),
        block_fonts=get_env_bool("MYIP_BLOCK_FONTS", True),
    )


def load_scraper_config(args: argparse.Namespace) -> ScraperConfig:
    """Build ``ScraperConfig`` from CLI ``args`` plus ``MYIP_*`` environment."""
    base = get_env_str("MYIP_BASE_URL", DEFAULT_MYIP_BASE_URL) or DEFAULT_MYIP_BASE_URL
    fragment = (
        get_env_str("MYIP_RATELIMIT_URL_FRAGMENT", DEFAULT_RATE_LIMIT_URL_FRAGMENT)
        or DEFAULT_RATE_LIMIT_URL_FRAGMENT
    )
    ipify = get_env_str("MYIP_IPIFY_URL", DEFAULT_IPIFY_URL) or DEFAULT_IPIFY_URL
    return ScraperConfig(
        ip_start=args.ip_start,
        ip_end=args.ip_end,
        sort=args.sort,
        asc=args.asc,
        start_page=args.start_page,
        end_page=args.end_page,
        page_load_wait=get_env_float("MYIP_PAGE_LOAD_WAIT", 2.0),
        page_ready_timeout=get_env_float("MYIP_PAGE_READY_TIMEOUT", 10.0),
        page_ready_poll_frequency=get_env_float("MYIP_PAGE_READY_POLL_FREQUENCY", 0.25),
        max_retries=get_env_int("MYIP_MAX_RETRIES", 2),
        retry_sleep_seconds=get_env_float("MYIP_RETRY_SLEEP_SECONDS", 90.0),
        rate_limit_sleep_seconds=get_env_float("MYIP_RATE_LIMIT_SLEEP_SECONDS", 3600.0),
        rate_limit_max_retries=get_env_int("MYIP_RATE_LIMIT_MAX_RETRIES", 1),
        captcha_stabilize_seconds=get_env_float("MYIP_CAPTCHA_STABILIZE_SECONDS", 5.0),
        captcha_stop_after_detect=get_env_bool("MYIP_CAPTCHA_STOP_AFTER_DETECT", True),
        inter_request_delay_min=get_env_float("MYIP_INTER_REQUEST_DELAY_MIN", 120.0),
        inter_request_delay_max=get_env_float("MYIP_INTER_REQUEST_DELAY_MAX", 240.0),
        max_pages_per_run=get_env_int("MYIP_MAX_PAGES_PER_RUN", 2),
        cache_enabled=get_env_bool("MYIP_CACHE_ENABLED", True),
        checkpoint_enabled=get_env_bool("MYIP_CHECKPOINT_ENABLED", True),
        checkpoint_path=get_env_str("MYIP_CHECKPOINT_PATH", "state/myip_checkpoint.json")
        or "state/myip_checkpoint.json",
        browser_profile_dir=get_env_str("MYIP_BROWSER_PROFILE_DIR", "./profiles/myip_selenium")
        or "./profiles/myip_selenium",
        use_temp_profile=get_env_bool("MYIP_USE_TEMP_PROFILE", False),
        user_agent=get_env_str("MYIP_USER_AGENT"),
        output_path=get_env_str("MYIP_OUTPUT_PATH", "output.json") or "output.json",
        jl_output_path=get_env_str("MYIP_JL_OUTPUT_PATH", "output.jl") or "output.jl",
        diagnostic_reports_dir=get_env_str("MYIP_DIAGNOSTIC_REPORTS_DIR", "reports")
        or "reports",
        myip_base_url=base.rstrip("/"),
        rate_limit_url_fragment=fragment,
        ipify_url=ipify,
    )
