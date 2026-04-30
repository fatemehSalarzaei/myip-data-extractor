import logging
import os
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from selenium.webdriver.firefox.service import Service as FirefoxService

_log = logging.getLogger(__name__)

# Valid Tor mode identifiers.
_TOR_MODE_SYSTEM = "system"
_TOR_MODE_TOR_BROWSER_PROXY = "tor_browser_proxy"
_VALID_TOR_MODES = (_TOR_MODE_SYSTEM, _TOR_MODE_TOR_BROWSER_PROXY)

# Default SOCKS ports per mode.
_DEFAULT_PORT: dict[str, int] = {
    _TOR_MODE_SYSTEM: 9050,
    _TOR_MODE_TOR_BROWSER_PROXY: 9150,
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _check_tor_running(host: str, port: int, timeout: float = 3.0) -> bool:
    """Return True if the Tor SOCKS port is accepting connections."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _resolve_geckodriver_path(override: str | None) -> str:
    """Return the geckodriver binary path, resolving it from PATH when unset."""
    if override:
        p = Path(override)
        if not p.is_file():
            raise FileNotFoundError(
                f"geckodriver not found at MYIP_GECKODRIVER_PATH={override!r}. "
                "Install it (e.g. 'brew install geckodriver') or correct the env var."
            )
        return str(p)
    found = shutil.which("geckodriver")
    if not found:
        raise FileNotFoundError(
            "geckodriver not found on PATH. "
            "Install it (e.g. 'brew install geckodriver' or 'apt install firefox-geckodriver') "
            "or set MYIP_GECKODRIVER_PATH."
        )
    return found


def _wait_for_tor(
    host: str,
    port: int,
    *,
    timeout: int,
    poll_interval: float,
) -> bool:
    """Poll the Tor SOCKS port until it accepts connections or timeout expires."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _check_tor_running(host, port, timeout=2.0):
            return True
        time.sleep(poll_interval)
    return False


# ---------------------------------------------------------------------------
# Public dataclass
# ---------------------------------------------------------------------------

@dataclass
class BrowserConfig:
    # "system"            — use system Tor service (default port 9050)
    # "tor_browser_proxy" — use Tor Browser SOCKS proxy (default port 9150)
    tor_mode: str = _TOR_MODE_SYSTEM
    tor_host: str = "127.0.0.1"
    # None means: derive from tor_mode using _DEFAULT_PORT.
    tor_port: int | None = None
    # Path to geckodriver binary. None = auto-detect via PATH.
    geckodriver_path: str | None = None
    headless: bool = False
    page_load_timeout: int = 30
    # Persistent Firefox profile directory. Reused across runs for cookies/session state.
    profile_dir: str | None = "./profiles/myip_selenium_firefox_tor"
    # Auto-start Tor before creating the driver when SOCKS port is unreachable.
    tor_auto_start: bool = False
    # Shell command used to start Tor when tor_auto_start=True.
    # Example: "brew services start tor" or 'open -a "Tor Browser"'
    tor_start_command: str | None = None
    tor_startup_timeout: int = 45
    tor_startup_poll_interval: float = 1.0
    # Page load strategy: "normal" | "eager" | "none"
    # "eager" (default) fires as soon as the DOM is ready, without waiting for
    # images/stylesheets — significantly reduces per-page wait time.
    page_load_strategy: str = "eager"
    # Block images and web fonts to reduce bandwidth and page load time.
    block_images: bool = True
    block_fonts: bool = True


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------

def create_driver(config: BrowserConfig | None = None) -> webdriver.Firefox:
    """Create a Firefox WebDriver routing all traffic through a Tor SOCKS5 proxy.

    Selenium always launches normal system Firefox — never the Tor Browser binary.
    Traffic is anonymised by directing Firefox through the Tor SOCKS5 proxy.

    Raises:
        ValueError: If tor_mode is not a recognised value.
        ValueError: If page_load_strategy is not a recognised value.
        RuntimeError: If MYIP_REQUIRE_TOR_BROWSER is still set (deprecated).
        RuntimeError: If the Tor SOCKS port is unreachable after optional auto-start.
    """
    cfg = config or BrowserConfig()

    _VALID_PAGE_LOAD_STRATEGIES = {"normal", "eager", "none"}
    if cfg.page_load_strategy not in _VALID_PAGE_LOAD_STRATEGIES:
        raise ValueError(
            f"Unknown MYIP_PAGE_LOAD_STRATEGY={cfg.page_load_strategy!r}. "
            f"Valid values: {', '.join(sorted(_VALID_PAGE_LOAD_STRATEGIES))}"
        )

    # Hard block on the deprecated flag so operators know to update their config.
    if os.environ.get("MYIP_REQUIRE_TOR_BROWSER", "").lower() in ("1", "true", "yes"):
        raise RuntimeError(
            "MYIP_REQUIRE_TOR_BROWSER is no longer supported. "
            "Direct Selenium control of the Tor Browser binary is disabled because it "
            "can break Tor Browser startup. "
            "Use MYIP_TOR_MODE=system or MYIP_TOR_MODE=tor_browser_proxy instead."
        )

    if cfg.tor_mode not in _VALID_TOR_MODES:
        raise ValueError(
            f"Unknown MYIP_TOR_MODE={cfg.tor_mode!r}. "
            f"Valid values: {', '.join(_VALID_TOR_MODES)}"
        )

    # Resolve effective SOCKS port.
    effective_port: int = cfg.tor_port if cfg.tor_port else _DEFAULT_PORT[cfg.tor_mode]

    # Check reachability; optionally auto-start Tor.
    if not _check_tor_running(cfg.tor_host, effective_port):
        if cfg.tor_auto_start and cfg.tor_start_command:
            _log.info(
                "Tor not reachable on %s:%s — running start command: %s",
                cfg.tor_host,
                effective_port,
                cfg.tor_start_command,
            )
            subprocess.Popen(cfg.tor_start_command, shell=True)  # noqa: S602
            if not _wait_for_tor(
                cfg.tor_host,
                effective_port,
                timeout=cfg.tor_startup_timeout,
                poll_interval=cfg.tor_startup_poll_interval,
            ):
                _raise_tor_unreachable(cfg.tor_mode, cfg.tor_host, effective_port)
        else:
            _raise_tor_unreachable(cfg.tor_mode, cfg.tor_host, effective_port)

    # Build a Firefox profile, optionally loaded from a persistent directory.
    if cfg.profile_dir:
        profile_path = Path(cfg.profile_dir).resolve()
        profile_path.mkdir(parents=True, exist_ok=True)
        profile = webdriver.FirefoxProfile(str(profile_path))
    else:
        profile = webdriver.FirefoxProfile()

    # Route all traffic through Tor SOCKS5 proxy.
    profile.set_preference("network.proxy.type", 1)
    profile.set_preference("network.proxy.socks", cfg.tor_host)
    profile.set_preference("network.proxy.socks_port", effective_port)
    profile.set_preference("network.proxy.socks_version", 5)
    # Send DNS queries through the proxy — prevents DNS leaks.
    profile.set_preference("network.proxy.socks_remote_dns", True)

    # Disable WebRTC to prevent real-IP leakage through media connections.
    profile.set_preference("media.peerconnection.enabled", False)
    profile.set_preference("media.peerconnection.turn.disable", True)
    profile.set_preference("media.peerconnection.use_document_iceservers", False)
    profile.set_preference("media.peerconnection.video.enabled", False)
    profile.set_preference("media.peerconnection.identity.timeout", 1)

    # Privacy hardening.
    profile.set_preference("geo.enabled", False)
    profile.set_preference("privacy.trackingprotection.enabled", True)

    # Optional performance: block images and web fonts.
    if cfg.block_images:
        # 2 = block all images; 1 = allow; 3 = allow from same origin only.
        profile.set_preference("permissions.default.image", 2)
    if cfg.block_fonts:
        profile.set_preference("browser.display.use_document_fonts", 0)

    options = FirefoxOptions()
    options.page_load_strategy = cfg.page_load_strategy
    options.profile = profile
    # NOTE: options.binary_location is intentionally NOT set.
    # Selenium must launch normal system Firefox, never the Tor Browser binary.

    if cfg.headless:
        options.add_argument("--headless")

    service = FirefoxService(executable_path=_resolve_geckodriver_path(cfg.geckodriver_path))
    driver = webdriver.Firefox(service=service, options=options)
    driver.set_page_load_timeout(cfg.page_load_timeout)
    return driver


def _raise_tor_unreachable(mode: str, host: str, port: int) -> None:
    if mode == _TOR_MODE_SYSTEM:
        hint = (
            "Start the system Tor service:\n"
            "  macOS: brew services start tor\n"
            "  Linux: sudo systemctl start tor\n"
            "Verify with: nc -vz 127.0.0.1 9050"
        )
    else:
        hint = (
            "Open Tor Browser so its SOCKS proxy is available on port 9150, "
            "or set MYIP_TOR_AUTO_START=true with "
            'MYIP_TOR_START_COMMAND=\'open -a "Tor Browser"\' to start it automatically.\n'
            "Verify with: nc -vz 127.0.0.1 9150"
        )
    raise RuntimeError(
        f"Tor SOCKS proxy is not reachable on {host}:{port} (MYIP_TOR_MODE={mode!r}).\n"
        + hint
    )


def get_current_ip(driver: webdriver.Firefox) -> str:
    """Return the public IP address as seen through the Tor proxy.

    Navigates to https://api.ipify.org and returns the plain-text IP.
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
                time.sleep(2 ** attempt)  # exponential back-off: 2 s, 4 s
    raise last_exc  # type: ignore[misc]


class BrowserManager:
    """Manages a Firefox WebDriver session proxied through Tor."""

    def __init__(self, config: BrowserConfig | None = None):
        self.config = config or BrowserConfig()
        self.driver: webdriver.Firefox | None = None

    def start(self) -> webdriver.Firefox:
        self.driver = create_driver(self.config)
        return self.driver

    def restart(self) -> webdriver.Firefox:
        """Quit the current driver and create a fresh one."""
        self.quit()
        return self.start()

    def quit(self) -> None:
        if self.driver:
            self.driver.quit()
            self.driver = None

    def __enter__(self) -> "BrowserManager":
        self.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.quit()


