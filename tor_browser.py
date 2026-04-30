"""
Selenium automation using Firefox proxied through the Tor SOCKS5 service.

Prerequisites:
  - Tor system service running:  brew services start tor  (macOS)
                                  sudo systemctl start tor  (Linux)
  - Firefox installed on the system.
  - geckodriver installed and available on PATH (brew install geckodriver).
"""

import logging
import shutil
import socket
import time
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from selenium.webdriver.firefox.service import Service as FirefoxService

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

TOR_HOST: str = "127.0.0.1"
TOR_PORT: int = 9050
TOR_SOCKS_PROXY: str = f"socks5://{TOR_HOST}:{TOR_PORT}"

# Override to an absolute path if geckodriver is not on PATH.
GECKODRIVER_PATH: str | None = None

_log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _resolve_geckodriver() -> str:
    """Return path to geckodriver, searching PATH if GECKODRIVER_PATH is unset."""
    if GECKODRIVER_PATH:
        p = Path(GECKODRIVER_PATH)
        if not p.is_file():
            raise FileNotFoundError(
                f"geckodriver not found at GECKODRIVER_PATH={GECKODRIVER_PATH!r}. "
                "Install it (e.g. 'brew install geckodriver') or update GECKODRIVER_PATH."
            )
        return str(p)
    found = shutil.which("geckodriver")
    if not found:
        raise FileNotFoundError(
            "geckodriver not found on PATH. "
            "Install it (e.g. 'brew install geckodriver' or 'apt install firefox-geckodriver') "
            "or set GECKODRIVER_PATH in tor_browser.py."
        )
    return found


def _check_tor_running(host: str = TOR_HOST, port: int = TOR_PORT, timeout: float = 3.0) -> bool:
    """Return True if the Tor SOCKS5 port is accepting connections."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def create_tor_driver(headless: bool = False) -> webdriver.Firefox:
    """Create a Firefox WebDriver that routes all traffic through Tor.

    Configures Firefox via profile preferences to use the Tor SOCKS5 proxy
    and disables WebRTC to prevent IP leakage.

    Args:
        headless: Run Firefox without a visible window when True.

    Raises:
        RuntimeError: If the Tor service is not reachable on TOR_HOST:TOR_PORT.
        FileNotFoundError: If geckodriver is not installed.
    """
    if not _check_tor_running():
        raise RuntimeError(
            f"Tor is not running on {TOR_HOST}:{TOR_PORT}. "
            "Start it with: brew services start tor  (macOS) "
            "or: sudo systemctl start tor  (Linux)"
        )

    profile = webdriver.FirefoxProfile()

    # Route all traffic through Tor SOCKS5 proxy.
    profile.set_preference("network.proxy.type", 1)
    profile.set_preference("network.proxy.socks", TOR_HOST)
    profile.set_preference("network.proxy.socks_port", TOR_PORT)
    profile.set_preference("network.proxy.socks_version", 5)
    # Send DNS queries through the SOCKS5 proxy (prevents DNS leaks).
    profile.set_preference("network.proxy.socks_remote_dns", True)

    # Disable WebRTC to prevent IP leakage through media connections.
    profile.set_preference("media.peerconnection.enabled", False)
    profile.set_preference("media.peerconnection.turn.disable", True)
    profile.set_preference("media.peerconnection.use_document_iceservers", False)
    profile.set_preference("media.peerconnection.video.enabled", False)
    profile.set_preference("media.peerconnection.identity.timeout", 1)

    # General privacy hardening.
    profile.set_preference("privacy.trackingprotection.enabled", True)
    profile.set_preference("geo.enabled", False)

    options = FirefoxOptions()
    options.profile = profile
    if headless:
        options.add_argument("--headless")

    service = FirefoxService(executable_path=_resolve_geckodriver())
    driver = webdriver.Firefox(service=service, options=options)
    driver.set_page_load_timeout(60)
    return driver


def get_current_ip(driver: webdriver.Firefox) -> str:
    """Return the public IP as seen through the Tor proxy.

    Navigates to https://api.ipify.org and returns the plain-text IP address.
    """
    safe_get(driver, "https://api.ipify.org")
    return driver.find_element("tag name", "body").text.strip()


def safe_get(driver: webdriver.Firefox, url: str, retries: int = 3) -> None:
    """Navigate to *url*, retrying up to *retries* times on failure.

    Uses exponential back-off (2 s, 4 s) between attempts.
    Raises the last WebDriverException if all attempts are exhausted.
    """
    last_exc: WebDriverException | None = None
    for attempt in range(1, retries + 1):
        try:
            driver.get(url)
            return
        except WebDriverException as exc:
            last_exc = exc
            _log.warning(
                "Navigation to %s failed (attempt %s/%s): %s",
                url,
                attempt,
                retries,
                exc,
            )
            if attempt < retries:
                time.sleep(2 ** attempt)
    raise last_exc  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Quick smoke-test (python tor_browser.py)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    driver = create_tor_driver()
    try:
        _log.info("Navigating to Tor check page…")
        safe_get(driver, "https://check.torproject.org")
        _log.info("Page title: %s", driver.title)

        ip = get_current_ip(driver)
        _log.info("Detected IP via Tor: %s", ip)
    finally:
        driver.quit()
