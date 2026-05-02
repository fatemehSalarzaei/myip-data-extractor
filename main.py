import argparse
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from browser import BrowserManager
from config import load_browser_config, load_scraper_config
from parser import MyIPParser, ParserConfig, TableParseError
from scraper import MyIPScraper, ScraperError
from storage import ImmediateFileWriter, Storage
from utils import setup_logger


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

    scraper_config = load_scraper_config(args)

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
        with BrowserManager(load_browser_config()) as browser:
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
