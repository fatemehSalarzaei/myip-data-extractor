from dataclasses import dataclass
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager

# Cached path to the Chrome driver binary so subsequent calls to
# create_driver() never trigger a download or version check.
_cached_driver_path: str | None = None


@dataclass
class BrowserConfig:
    user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
    page_load_timeout: int = 30
    # Persistent Chrome profile directory. Chrome reuses cookies, local storage,
    # and cached network state across runs when this is set.
    profile_dir: str = "./profiles/myip_selenium"


def create_driver(config: BrowserConfig | None = None) -> webdriver.Chrome:
    """Create a new Chrome WebDriver, reusing the cached driver binary path.

    ChromeDriverManager.install() is called at most once per process; after
    that the cached path is reused so no download or reinstallation occurs.
    """
    global _cached_driver_path
    if _cached_driver_path is None:
        _cached_driver_path = ChromeDriverManager().install()

    cfg = config or BrowserConfig()
    options = Options()
    options.add_argument(f"user-agent={cfg.user_agent}")
    options.add_argument("--disable-blink-features=AutomationControlled")

    if cfg.profile_dir:
        profile_path = Path(cfg.profile_dir).resolve()
        profile_path.mkdir(parents=True, exist_ok=True)
        options.add_argument(f"--user-data-dir={profile_path}")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    driver = webdriver.Chrome(service=Service(_cached_driver_path), options=options)
    driver.set_page_load_timeout(cfg.page_load_timeout)
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"},
    )
    return driver


class BrowserManager:
    """Manages a non-headless Chrome WebDriver session."""

    def __init__(self, config: BrowserConfig | None = None):
        self.config = config or BrowserConfig()
        self.driver: webdriver.Chrome | None = None

    def start(self) -> webdriver.Chrome:
        self.driver = create_driver(self.config)
        return self.driver

    def restart(self) -> webdriver.Chrome:
        """Quit the current driver and create a fresh one without reinstalling."""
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
