import argparse
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from browser import BrowserConfig, BrowserManager
from parser import MyIPParser, ParserConfig, TableParseError
from scraper import MyIPScraper, ScraperConfig, ScraperError
from storage import ImmediateFileWriter, Storage
from utils import get_env_bool, get_env_float, get_env_int, get_env_str, setup_logger


# ---------------------------------------------------------------------------
# Checkpoint helpers
# ---------------------------------------------------------------------------

def _load_checkpoint(path: str) -> int:
    """Return the last successfully completed page number, or 0 if none."""
    p = Path(path)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return int(data.get("last_completed_page", 0))
        except (json.JSONDecodeError, ValueError, KeyError):
            pass
    return 0


def _save_checkpoint(path: str, page: int) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps({"last_completed_page": page}), encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    arg_parser = argparse.ArgumentParser(
        description="Scrape myip.ms browse pages using Selenium and save to JSON."
    )
    arg_parser.add_argument("--ip-start", default="23.227.38.0", help="Start of IP range")
    arg_parser.add_argument("--ip-end", default="23.227.38.255", help="End of IP range")
    arg_parser.add_argument("--sort", default="6", help="Sort column index (default: 6)")
    arg_parser.add_argument("--asc", default="1", help="Sort direction: 1=asc, 0=desc")
    arg_parser.add_argument("--start-page", type=int, default=1)
    arg_parser.add_argument("--end-page", type=int, default=5)
    arg_parser.add_argument(
        "--output", default=os.getenv("MYIP_OUTPUT_PATH", "output.json")
    )
    arg_parser.add_argument(
        "--jl-output",
        default=os.getenv("MYIP_JL_OUTPUT_PATH", "output.jl"),
        help="Path for JSON Lines real-time output (default: output.jl)",
    )
    arg_parser.add_argument(
        "--table-selector",
        default=os.getenv("MYIP_TABLE_SELECTOR", ""),
        help="CSS selector to force a specific table. Leave empty for auto-detect.",
    )
    return arg_parser


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> int:
    load_dotenv()
    logger = setup_logger()
    args = build_arg_parser().parse_args()

    scraper_config = ScraperConfig(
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
        checkpoint_path=get_env_str("MYIP_CHECKPOINT_PATH", "state/myip_checkpoint.json"),
        browser_profile_dir=get_env_str("MYIP_BROWSER_PROFILE_DIR", "./profiles/myip_selenium"),
        use_temp_profile=get_env_bool("MYIP_USE_TEMP_PROFILE", False),
        user_agent=get_env_str("MYIP_USER_AGENT"),
        output_path=get_env_str("MYIP_OUTPUT_PATH", "output.json"),
        jl_output_path=get_env_str("MYIP_JL_OUTPUT_PATH", "output.jl"),
        diagnostic_reports_dir=get_env_str("MYIP_DIAGNOSTIC_REPORTS_DIR", "reports"),
    )

    table_parser = MyIPParser(ParserConfig(table_selector=args.table_selector))
    storage = Storage(args.output)

    # ------------------------------------------------------------------
    # Determine effective start page from checkpoint
    # ------------------------------------------------------------------
    effective_start = args.start_page
    if scraper_config.checkpoint_enabled:
        last_done = _load_checkpoint(scraper_config.checkpoint_path)
        if last_done >= args.start_page:
            effective_start = last_done + 1
            logger.info(
                "Checkpoint found | last_completed_page=%s | resuming from page %s",
                last_done,
                effective_start,
            )
        if effective_start > args.end_page:
            logger.info(
                "All pages already completed per checkpoint (last=%s). Nothing to do.",
                last_done,
            )
            return 0

    all_rows: list[dict[str, Any]] = []
    pages_this_run = 0

    with ImmediateFileWriter(args.jl_output) as writer:
        with BrowserManager(BrowserConfig(
            profile_dir=scraper_config.browser_profile_dir,
            tor_mode=get_env_str("MYIP_TOR_MODE", "system"),
            tor_host=get_env_str("MYIP_TOR_HOST", "127.0.0.1"),
            tor_port=get_env_int("MYIP_TOR_PORT", 0) or None,
            geckodriver_path=get_env_str("MYIP_GECKODRIVER_PATH"),
            headless=get_env_bool("MYIP_HEADLESS", False),
            tor_auto_start=get_env_bool("MYIP_TOR_AUTO_START", False),
            tor_start_command=get_env_str("MYIP_TOR_START_COMMAND"),
            page_load_strategy=get_env_str("MYIP_PAGE_LOAD_STRATEGY", "eager"),
            block_images=get_env_bool("MYIP_BLOCK_IMAGES", True),
            block_fonts=get_env_bool("MYIP_BLOCK_FONTS", True),
        )) as browser:
            scraper = MyIPScraper(
                driver=browser.driver,
                config=scraper_config,
                browser_manager=browser,
            )

            logger.info(
                "Scraping started | pages=%s-%s | effective_start=%s | max_pages_per_run=%s",
                args.start_page,
                args.end_page,
                effective_start,
                scraper_config.max_pages_per_run,
            )

            try:
                for page in range(effective_start, args.end_page + 1):
                    # Honour max_pages_per_run (0 = unlimited)
                    if (
                        scraper_config.max_pages_per_run > 0
                        and pages_this_run >= scraper_config.max_pages_per_run
                    ):
                        logger.info(
                            "Reached max_pages_per_run=%s. Stopping run.",
                            scraper_config.max_pages_per_run,
                        )
                        break

                    # First page of this run gets the interactive user-confirm flow
                    if pages_this_run == 0:
                        html = scraper.open_first_page(page)
                    else:
                        html = scraper.fetch_page(page)

                    logger.info("Parsing page %s", page)

                    try:
                        page_rows = table_parser.parse(html, page=page)
                    except TableParseError as error:
                        logger.error("Parsing failed on page %s: %s", page, error)
                        # Still count the page and save checkpoint so we skip it on resume
                        if scraper_config.checkpoint_enabled:
                            _save_checkpoint(scraper_config.checkpoint_path, page)
                        pages_this_run += 1
                        continue

                    all_rows.extend(page_rows)
                    logger.info("Page %s | rows extracted: %s", page, len(page_rows))
                    writer.write(page_rows)
                    pages_this_run += 1

                    if scraper_config.checkpoint_enabled:
                        _save_checkpoint(scraper_config.checkpoint_path, page)

                    # Randomised inter-request delay (skip after the last page)
                    remaining = args.end_page - page
                    more_pages_allowed = (
                        scraper_config.max_pages_per_run == 0
                        or pages_this_run < scraper_config.max_pages_per_run
                    )
                    if remaining > 0 and more_pages_allowed:
                        delay = random.uniform(
                            scraper_config.inter_request_delay_min,
                            scraper_config.inter_request_delay_max,
                        )
                        logger.info(
                            "Waiting %.0f s before next request (%.0f–%.0f s window)",
                            delay,
                            scraper_config.inter_request_delay_min,
                            scraper_config.inter_request_delay_max,
                        )
                        time.sleep(delay)

            except ScraperError as error:
                logger.error("Scraper error: %s", error)
                return 1

    output_payload = {
        "source": "myip.ms",
        "url": (
            f"https://myip.ms/browse/sites/{effective_start}"
            f"/ipID/{args.ip_start}/ipIDii/{args.ip_end}"
            f"/sort/{args.sort}/asc/{args.asc}/"
        ),
        "ip_range": f"{args.ip_start} - {args.ip_end}",
        "pages_requested": f"{args.start_page}-{args.end_page}",
        "pages_this_run": f"{effective_start}-{effective_start + pages_this_run - 1}",
        "total_rows": len(all_rows),
        "columns": [
            "no",
            "web_site",
            "website_ip_address",
            "web_hosting_company",
            "web_hosting_location",
            "web_hosting_city",
            "world_site_popular_rating",
        ],
        "rows": all_rows,
    }

    storage.save(output_payload)
    logger.info(
        "Done | pages_this_run=%s | total_rows=%s | output=%s",
        pages_this_run,
        len(all_rows),
        args.output,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
