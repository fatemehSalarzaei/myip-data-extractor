import logging
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from selenium.common.exceptions import NoSuchElementException, TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

if TYPE_CHECKING:
    from browser import BrowserManager

RATELIMIT_URL_FRAGMENT = "myip.ms/info/limitexcess"

# CSS selectors for known CAPTCHA / bot-detection elements.
# An element must exist *and* be visible to count as a strong indicator.
_CAPTCHA_SELECTORS: tuple[str, ...] = (
    "iframe[src*='captcha']",
    "iframe[src*='recaptcha']",
    "div.g-recaptcha",
    "div#captcha",
    "input[name='captcha']",
    "form[action*='captcha']",
)

# URL / title fragments used as a secondary (weaker) signal.
_CAPTCHA_URL_TITLE_SIGNALS: frozenset[str] = frozenset(
    {"captcha", "recaptcha", "bot-check", "bot_check", "are you human", "verify you are human"}
)


def is_captcha_present(driver: WebDriver, logger: logging.Logger | None = None) -> bool:
    """Return True only when a real CAPTCHA element is visible in the DOM.

    Detection strategy (at least one strong indicator required):
    1. A known CAPTCHA CSS selector is found *and* the element is visible.
    2. Both the URL *and* the page title contain a CAPTCHA-related keyword
       (title-only or URL-only matches are ignored to prevent false positives).

    A ``logger`` may be passed to receive debug-level detail about why the
    CAPTCHA was detected.
    """
    log = logger or logging.getLogger("myip_ms_scraper")

    # --- Strong indicator 1: visible CAPTCHA DOM element ---
    # Use find_elements() for an immediate non-blocking DOM query instead of
    # WebDriverWait, which adds up to 2 s of unnecessary delay per selector
    # on normal pages that have no CAPTCHA at all.
    for selector in _CAPTCHA_SELECTORS:
        for element in driver.find_elements(By.CSS_SELECTOR, selector):
            if element.is_displayed():
                log.debug("CAPTCHA element found and visible: %r", selector)
                return True
            log.debug("CAPTCHA element found but hidden: %r", selector)

    # --- Strong indicator 2: CAPTCHA keyword in *both* URL and title ---
    url_lower = driver.current_url.lower()
    title_lower = driver.title.lower()
    url_hit = any(sig in url_lower for sig in _CAPTCHA_URL_TITLE_SIGNALS)
    title_hit = any(sig in title_lower for sig in _CAPTCHA_URL_TITLE_SIGNALS)
    if url_hit and title_hit:
        log.debug(
            "CAPTCHA inferred from URL+title. URL: %s | Title: %r",
            driver.current_url,
            driver.title,
        )
        return True

    # --- Strong indicator 3: "I'm a human being" challenge text in page body ---
    # This challenge is embedded directly in the page text (e.g. on myip.ms
    # rate-limit pages) and is not covered by CSS selectors or URL/title signals.
    try:
        body_text = driver.find_element(By.CSS_SELECTOR, "body").text.lower()
        if "i'm a human being" in body_text or "i am a human being" in body_text:
            log.debug("CAPTCHA inferred from 'I'm a human being' page text.")
            return True
    except Exception:
        pass

    return False


class ScraperError(Exception):
    pass


def handle_captcha(
    driver: WebDriver,
    logger: logging.Logger,
    *,
    stabilize_seconds: float = 5.0,
    max_recheck: int = 3,
    stop_after_detect: bool = False,
) -> bool:
    """Pause and wait for the user to solve a CAPTCHA if one is detected.

    Keeps the browser open and prompts the user via stdin. The run only
    continues after the user confirms the CAPTCHA has been solved.

    Uses is_captcha_present() for DOM-based detection to avoid false positives.
    Returns True if a CAPTCHA was detected (and handling was triggered),
    False if the page looks normal.
    """
    if not is_captcha_present(driver, logger):
        return False

    logger.warning(
        "CAPTCHA / bot-detection page detected. URL: %s | Title: %r",
        driver.current_url,
        driver.title,
    )

    for attempt in range(1, max_recheck + 1):
        print("\n" + "=" * 60)
        print("CAPTCHA detected. Please solve it manually in the browser.")
        input("Press Enter after solving CAPTCHA to continue...  ")
        print("=" * 60 + "\n")

        logger.debug("Waiting %.1f s for page to stabilise after CAPTCHA solve.", stabilize_seconds)
        time.sleep(stabilize_seconds)

        if not is_captcha_present(driver, logger):
            logger.info("CAPTCHA cleared. Resuming scraping.")
            return True

        logger.warning(
            "CAPTCHA still present after solve attempt %s/%s.", attempt, max_recheck
        )

    logger.error("CAPTCHA was not cleared after %s attempts. Continuing anyway.", max_recheck)
    return True


def handle_rate_limit(
    driver: WebDriver,
    logger: logging.Logger,
    *,
    rl_attempt: int = 1,
    base_sleep: float = 120.0,
) -> bool:
    """Return True and sleep if the driver landed on the rate-limit page.

    Sleep duration uses exponential backoff: base_sleep * 2^(rl_attempt-1),
    so the first hit waits 120 s, the second 240 s, and so on.
    Returns False immediately when no rate-limit is detected.
    """
    if RATELIMIT_URL_FRAGMENT not in driver.current_url:
        return False
    wait = base_sleep * (2 ** (rl_attempt - 1))
    logger.warning(
        "Rate-limit page detected (attempt %s/%s). Current URL: %s — sleeping %.0f s.",
        rl_attempt,
        "?",
        driver.current_url,
        wait,
    )
    time.sleep(wait)
    return True


@dataclass
class ScraperConfig:
    ip_start: str = "23.227.38.0"
    ip_end: str = "23.227.38.255"
    sort: str = "6"
    asc: str = "1"
    start_page: int = 1
    end_page: int = 5
    # Stabilization delay applied *after* the table is found (seconds).
    # Reduced from the old fixed 8 s — the explicit wait handles the heavy lifting.
    page_load_wait: float = 2.0
    # How long to wait for the target table/content before giving up (seconds).
    page_ready_timeout: float = 10.0
    # Poll interval for WebDriverWait (seconds).
    page_ready_poll_frequency: float = 0.25
    max_retries: int = 2
    retry_sleep_seconds: float = 90.0
    rate_limit_sleep_seconds: float = 3600.0
    rate_limit_max_retries: int = 1
    captcha_stabilize_seconds: float = 5.0
    captcha_stop_after_detect: bool = True
    # Randomised inter-request delay window (seconds)
    inter_request_delay_min: float = 120.0
    inter_request_delay_max: float = 240.0
    max_pages_per_run: int = 2
    cache_enabled: bool = True
    cache_dir: str = ".cache"
    checkpoint_enabled: bool = True
    checkpoint_path: str = "state/myip_checkpoint.json"
    browser_profile_dir: str = "./profiles/myip_selenium"
    use_temp_profile: bool = False
    # Override browser user-agent; None = use BrowserConfig default
    user_agent: str | None = None
    output_path: str = "output.json"
    jl_output_path: str = "output.jl"
    diagnostic_reports_dir: str = "reports"


class MyIPScraper:
    """Navigates myip.ms pages using a Selenium WebDriver and returns raw HTML."""

    def __init__(
        self,
        driver: WebDriver,
        config: ScraperConfig,
        browser_manager: "BrowserManager | None" = None,
    ):
        self.driver = driver
        self.config = config
        self.browser_manager = browser_manager
        self.logger = logging.getLogger("myip_ms_scraper")

    def _wait_for_page_ready(self, page: int) -> None:
        """Wait for the page table or content to be present in the DOM.

        Priority order:
        1. Configured table selector (from parser, passed via config if available).
        2. Generic <table> element.
        3. <body> fallback — proceeds even if no table is found.

        Uses WebDriverWait so the scraper moves on as soon as the element
        appears instead of always sleeping the full fixed delay.
        """
        # The rate-limit redirect page has no data table — skip the expensive
        # content-wait so the rate-limit handler can take over immediately.
        if RATELIMIT_URL_FRAGMENT in self.driver.current_url:
            self.logger.debug(
                "Page %s: rate-limit URL detected — skipping content wait.", page
            )
            return

        wait = WebDriverWait(
            self.driver,
            timeout=self.config.page_ready_timeout,
            poll_frequency=self.config.page_ready_poll_frequency,
        )
        for selector in ("table", "body"):
            try:
                wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, selector)))
                self.logger.debug(
                    "Page %s ready — selector %r found.", page, selector
                )
                return
            except TimeoutException:
                if selector == "table":
                    self.logger.debug(
                        "Page %s: no <table> within %.1f s, falling back to body.",
                        page,
                        self.config.page_ready_timeout,
                    )
                else:
                    self.logger.warning(
                        "Page %s: page did not appear within %.1f s.",
                        page,
                        self.config.page_ready_timeout,
                    )

    def _restart_browser(self, rl_attempt: int) -> None:
        """Close the browser and immediately reopen it when the rate-limit page is hit.

        Tor assigns a new circuit (new IP) on restart, so the server-side limit
        for the old IP no longer applies — no sleep is needed.
        """
        if self.browser_manager is None:
            raise ScraperError(
                "Rate-limit restart requested but no BrowserManager was provided."
            )
        self.logger.warning(
            "Rate-limit page detected (attempt %s) — closing and reopening browser. "
            "Current URL: %s",
            rl_attempt,
            self.driver.current_url,
        )
        self.driver = self.browser_manager.restart()
        self.logger.info("Browser restarted successfully.")

        print("\n" + "=" * 60)
        print("Browser restarted with a new Tor circuit (new IP).")
        print("Wait for the browser to be ready, then")
        input("press Enter to continue...  ")
        print("=" * 60 + "\n")

    # ------------------------------------------------------------------
    # HTML cache helpers
    # ------------------------------------------------------------------

    def _cache_path(self, page: int) -> Path:
        safe_start = self.config.ip_start.replace(".", "_")
        safe_end = self.config.ip_end.replace(".", "_")
        return Path(self.config.cache_dir) / f"page_{page}_{safe_start}_{safe_end}.html"

    def _load_from_cache(self, page: int) -> str | None:
        if not self.config.cache_enabled:
            return None
        path = self._cache_path(page)
        if path.exists():
            self.logger.info("Cache hit for page %s: %s", page, path)
            return path.read_text(encoding="utf-8")
        return None

    def _save_to_cache(self, page: int, html: str) -> None:
        if not self.config.cache_enabled:
            return
        path = self._cache_path(page)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
        self.logger.debug("Cached page %s -> %s", page, path)

    # ------------------------------------------------------------------

    def build_page_url(self, page: int) -> str:
        return (
            f"https://myip.ms/browse/sites/{page}"
            f"/ipID/{self.config.ip_start}"
            f"/ipIDii/{self.config.ip_end}"
            f"/sort/{self.config.sort}"
            f"/asc/{self.config.asc}/"
        )

    def open_first_page(self, page: int | None = None) -> str:
        """Open *page* (defaulting to start_page) and pause for CAPTCHA / table check.

        If the page is already in the HTML cache the browser is not opened and
        the cached HTML is returned immediately, allowing unattended resume.
        """
        target = page if page is not None else self.config.start_page

        cached = self._load_from_cache(target)
        if cached is not None:
            return cached

        url = self.build_page_url(target)
        self.logger.info("Opening: %s", url)
        self.driver.get(url)

        print("\n" + "=" * 60)
        print("Browser is open. If a captcha appears, solve it now.")
        print("Once the page has fully loaded with the table visible,")
        input("press ENTER here to continue...  ")
        print("=" * 60 + "\n")

        html = self.driver.page_source
        self._save_to_cache(target, html)
        return html

    def fetch_page(self, page: int) -> str:
        """Return HTML for *page*, using cache when available.

        Cache hit: returns stored HTML without touching the browser.
        Cache miss: fetches via browser, saves to cache on success.
        """
        cached = self._load_from_cache(page)
        if cached is not None:
            return cached

        url = self.build_page_url(page)
        last_error: Exception | None = None

        for attempt in range(1, self.config.max_retries + 1):
            try:
                self.logger.info("Fetching page %s (attempt %s)", page, attempt)
                self.driver.get(url)
                self._wait_for_page_ready(page)
                if self.config.page_load_wait > 0:
                    time.sleep(self.config.page_load_wait)

                handle_captcha(
                    self.driver,
                    self.logger,
                    stabilize_seconds=self.config.captcha_stabilize_seconds,
                    stop_after_detect=self.config.captcha_stop_after_detect,
                )

                for rl_attempt in range(1, self.config.rate_limit_max_retries + 1):
                    if RATELIMIT_URL_FRAGMENT not in self.driver.current_url:
                        break

                    # CAPTCHA has higher priority than restart logic.
                    # The rate-limit page may embed a human-verification challenge
                    # (e.g. "I'm a human being") — detect and handle it first so
                    # we never do an unnecessary browser restart.
                    self.logger.info(
                        "Rate-limit URL detected (attempt %s) — checking for CAPTCHA first.",
                        rl_attempt,
                    )
                    captcha_was_present = handle_captcha(
                        self.driver,
                        self.logger,
                        stabilize_seconds=self.config.captcha_stabilize_seconds,
                        stop_after_detect=False,
                    )
                    if captcha_was_present:
                        # CAPTCHA was shown and user confirmed it is solved.
                        if RATELIMIT_URL_FRAGMENT not in self.driver.current_url:
                            self.logger.info(
                                "CAPTCHA solved — rate-limit page cleared, resuming scraping."
                            )
                            break
                        # Still on rate-limit page even after CAPTCHA solve;
                        # fall through to the generic restart prompt below.
                        self.logger.warning(
                            "CAPTCHA solved but still on rate-limit page — will restart browser."
                        )

                    # No CAPTCHA detected (or it didn't clear the rate-limit):
                    # pause for the user before triggering a browser restart.
                    print("\n" + "=" * 60)
                    print("Rate-limit page still active (attempt %s)." % rl_attempt)
                    print("If any challenge remains in the browser, solve it now.")
                    print("Press Enter to restart the browser with a new Tor circuit,")
                    input("or just press Enter to proceed...  ")
                    print("=" * 60 + "\n")

                    if RATELIMIT_URL_FRAGMENT not in self.driver.current_url:
                        self.logger.info(
                            "Rate-limit page cleared by user action — no restart needed."
                        )
                        break

                    self._restart_browser(rl_attempt)
                    self.logger.info("Page reloaded — navigating to page %s after restart.", page)
                    self.driver.get(url)
                    self._wait_for_page_ready(page)
                    if self.config.page_load_wait > 0:
                        time.sleep(self.config.page_load_wait)

                    # CAPTCHA (including "I'm a human being" challenges) must be
                    # handled BEFORE evaluating the rate-limit URL.  Solving the
                    # CAPTCHA may itself navigate the browser to the target page.
                    if is_captcha_present(self.driver, self.logger):
                        self.logger.info(
                            "CAPTCHA detected after restart — waiting for user to solve..."
                        )
                        # Let the user solve; re-check in a loop so that if solving
                        # the challenge keeps the browser on the rate-limit page we
                        # navigate explicitly to the target URL and try again.
                        for _cap_retry in range(1, 4):
                            print("\n" + "=" * 60)
                            print("CAPTCHA detected after browser restart.")
                            print("Solve the CAPTCHA in the browser (e.g. click 'I\u2019m a human being'),")
                            input("then press Enter to continue...  ")
                            print("=" * 60 + "\n")
                            time.sleep(self.config.captcha_stabilize_seconds)
                            if RATELIMIT_URL_FRAGMENT not in self.driver.current_url:
                                self.logger.info("User confirmed → resuming scraping on page %s.", page)
                                break
                            # Still on rate-limit URL — navigate explicitly to target.
                            self.logger.info(
                                "Still on rate-limit URL after CAPTCHA solve (try %s) — "
                                "navigating to target page.", _cap_retry
                            )
                            self.driver.get(url)
                            self._wait_for_page_ready(page)
                            if self.config.page_load_wait > 0:
                                time.sleep(self.config.page_load_wait)
                            if not is_captcha_present(self.driver, self.logger):
                                self.logger.info("User confirmed → resuming scraping on page %s.", page)
                                break

                    if RATELIMIT_URL_FRAGMENT not in self.driver.current_url:
                        self.logger.info("Data extracted successfully — rate-limit resolved.")
                        break
                else:
                    raise ScraperError(
                        f"Rate limit persisted on page {page} after "
                        f"{self.config.rate_limit_max_retries} browser restarts."
                    )

                html = self.driver.page_source
                self._save_to_cache(page, html)
                return html

            except (TimeoutException, WebDriverException) as exc:
                self.logger.warning(
                    "Page %s attempt %s failed: %s", page, attempt, exc
                )
                last_error = exc
                if attempt < self.config.max_retries:
                    time.sleep(self.config.retry_sleep_seconds)

        raise ScraperError(
            f"Failed to load page {page} after {self.config.max_retries} attempts"
        ) from last_error