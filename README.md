# myip-data-extractor

A Selenium-based web scraper that extracts IP ownership and hosting data from [myip.ms](https://myip.ms), routing all browser traffic through a Tor SOCKS5 proxy for anonymity. Supports resumable runs via checkpointing, HTML page caching, randomised inter-request delays, and real-time JSON Lines output.

---

## Features

- **Tor-proxied Firefox** — all traffic is routed through a Tor SOCKS5 proxy; WebRTC is disabled to prevent IP leakage
- **Two Tor modes** — system Tor service (`port 9050`) or Tor Browser proxy (`port 9150`)
- **Resumable runs** — JSON checkpoint tracks the last completed page; interrupted runs pick up where they left off
- **HTML page cache** — avoids re-fetching already-scraped pages across runs
- **Real-time JSONL output** — each page's rows are flushed to disk immediately after parsing
- **Rate-limit & CAPTCHA handling** — detects rate-limit redirects and CAPTCHA challenges, guiding the user through manual resolution or automatic browser restart with a new Tor circuit
- **Configurable delays** — randomised inter-request window prevents triggering bot detection
- **Dual output formats** — a streaming `.jl` (JSON Lines) file and a final summary `.json` file
- **Fully configurable via `.env`** — every tunable parameter is exposed as an environment variable

---

## Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.11+ |
| Browser automation | Selenium 4 + Firefox + geckodriver |
| HTML parsing | BeautifulSoup 4 + lxml |
| Anonymisation | Tor SOCKS5 proxy |
| Configuration | python-dotenv |
| Output | JSON / JSON Lines |

---

## Prerequisites

| Dependency | macOS | Debian/Ubuntu |
|---|---|---|
| Firefox | `brew install firefox` | `apt install firefox` |
| geckodriver | `brew install geckodriver` | `apt install firefox-geckodriver` |
| Tor | `brew install tor` | `apt install tor` |
| Python 3.11+ | `brew install python` | `apt install python3` |

---

## Installation

```bash
# 1. Clone the repository
git clone <repo-url>
cd myip-data-extractor/myip-data-extractor

# 2. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Install Python dependencies
pip install -r requirements.txt

# 4. Copy the environment template and edit it
cp .env.example .env
# Open .env and adjust settings (geckodriver path, IP range, page limits, etc.)
```

---

## Tor Setup

### System Tor (recommended)

```bash
# macOS
brew services start tor

# Linux
sudo systemctl start tor

# Verify
nc -vz 127.0.0.1 9050
```

Set in `.env`:

```env
MYIP_TOR_MODE=system
MYIP_TOR_HOST=127.0.0.1
MYIP_TOR_PORT=9050
```

### Tor Browser Proxy

Open Tor Browser and leave it running, then set:

```env
MYIP_TOR_MODE=tor_browser_proxy
MYIP_TOR_PORT=9150
```

To auto-start Tor Browser when the SOCKS port is unreachable:

```env
MYIP_TOR_AUTO_START=true
MYIP_TOR_START_COMMAND=open -a "Tor Browser"   # macOS
```

### Verify your exit IP

```
https://check.torproject.org
```

---

## Usage

```bash
python main.py \
  --ip-start 23.227.38.0 \
  --ip-end   23.227.38.255 \
  --start-page 1 \
  --end-page   10 \
  --output output.json \
  --jl-output output.jl
```

### CLI Arguments

| Argument | Default | Description |
|---|---|---|
| `--ip-start` | `23.227.38.0` | Start of the IP range to query |
| `--ip-end` | `23.227.38.255` | End of the IP range to query |
| `--sort` | `6` | Sort column index on myip.ms |
| `--asc` | `1` | Sort direction: `1` = ascending, `0` = descending |
| `--start-page` | `1` | First pagination page to scrape |
| `--end-page` | `5` | Last pagination page to scrape |
| `--output` | `output.json` | Path for the final JSON summary file |
| `--jl-output` | `output.jl` | Path for the real-time JSON Lines output |
| `--table-selector` | _(auto-detect)_ | CSS selector to force a specific table |

### Interactive prompts

The first page of every run pauses for you to verify the browser has loaded cleanly and to solve any CAPTCHA manually. Subsequent pages are fetched automatically unless a rate-limit or CAPTCHA is encountered.

### Resuming an interrupted run

Checkpointing is on by default. Re-run the same command — the scraper reads `state/myip_checkpoint.json` and skips already-completed pages automatically.

To start fresh, delete the checkpoint:

```bash
rm state/myip_checkpoint.json
```

---

## Output Format

### JSON Lines (`output.jl`) — real-time, one record per line

```json
{"_page": 1, "no": "1", "web_site": "example.com", "website_ip_address": "23.227.38.1", "web_hosting_company": "Shopify Inc.", "web_hosting_location": "US", "web_hosting_city": "Ottawa", "world_site_popular_rating": "12345", "_scraped_at": "2024-04-28T10:00:00+00:00"}
```

### JSON (`output.json`) — final summary written at the end of a run

```json
{
  "source": "myip.ms",
  "url": "https://myip.ms/browse/sites/1/ipID/23.227.38.0/...",
  "ip_range": "23.227.38.0 - 23.227.38.255",
  "pages_requested": "1-10",
  "pages_this_run": "1-5",
  "total_rows": 350,
  "columns": ["no", "web_site", "website_ip_address", "web_hosting_company", "web_hosting_location", "web_hosting_city", "world_site_popular_rating"],
  "rows": [...]
}
```

---

## Configuration Reference

All settings can be placed in `.env` in the project root. CLI arguments take precedence over `.env` for shared keys.

### Scraper

| Variable | Default | Description |
|---|---|---|
| `MYIP_PAGE_LOAD_WAIT` | `2.0` | Stabilisation delay (s) after the table appears |
| `MYIP_PAGE_READY_TIMEOUT` | `10.0` | Max wait (s) for the page table to load |
| `MYIP_PAGE_READY_POLL_FREQUENCY` | `0.25` | WebDriverWait poll interval (s) |
| `MYIP_MAX_RETRIES` | `2` | Retry attempts per page on network errors |
| `MYIP_RETRY_SLEEP_SECONDS` | `90.0` | Sleep between retries (s) |
| `MYIP_INTER_REQUEST_DELAY_MIN` | `120.0` | Minimum inter-page delay (s) |
| `MYIP_INTER_REQUEST_DELAY_MAX` | `240.0` | Maximum inter-page delay (s) |
| `MYIP_MAX_PAGES_PER_RUN` | `2` | Max pages per execution (0 = unlimited) |
| `MYIP_OUTPUT_PATH` | `output.json` | Final JSON output path |
| `MYIP_JL_OUTPUT_PATH` | `output.jl` | JSON Lines output path |

### Rate-limit & CAPTCHA

| Variable | Default | Description |
|---|---|---|
| `MYIP_RATE_LIMIT_SLEEP_SECONDS` | `3600.0` | Sleep duration when rate-limited (s) |
| `MYIP_RATE_LIMIT_MAX_RETRIES` | `1` | Max browser restarts on rate-limit |
| `MYIP_CAPTCHA_STABILIZE_SECONDS` | `5.0` | Wait (s) after CAPTCHA is solved |
| `MYIP_CAPTCHA_STOP_AFTER_DETECT` | `true` | Stop the run on CAPTCHA detection |

### Caching & Checkpointing

| Variable | Default | Description |
|---|---|---|
| `MYIP_CACHE_ENABLED` | `true` | Cache page HTML to disk |
| `MYIP_CHECKPOINT_ENABLED` | `true` | Save progress to a checkpoint file |
| `MYIP_CHECKPOINT_PATH` | `state/myip_checkpoint.json` | Checkpoint file path |

### Browser & Tor

| Variable | Default | Description |
|---|---|---|
| `MYIP_TOR_MODE` | `system` | `system` or `tor_browser_proxy` |
| `MYIP_TOR_HOST` | `127.0.0.1` | Tor SOCKS proxy host |
| `MYIP_TOR_PORT` | _(from mode)_ | Override SOCKS port |
| `MYIP_GECKODRIVER_PATH` | _(PATH auto-detect)_ | Absolute path to geckodriver |
| `MYIP_HEADLESS` | `false` | Run Firefox without a window |
| `MYIP_BROWSER_PROFILE_DIR` | `./profiles/myip_selenium` | Persistent Firefox profile directory |
| `MYIP_USE_TEMP_PROFILE` | `false` | Use a throwaway profile per run |
| `MYIP_TOR_AUTO_START` | `false` | Auto-start Tor if SOCKS port is unreachable |
| `MYIP_TOR_START_COMMAND` | — | Shell command to start Tor |
| `MYIP_PAGE_LOAD_STRATEGY` | `eager` | `normal`, `eager`, or `none` |
| `MYIP_BLOCK_IMAGES` | `true` | Block image loading for speed |
| `MYIP_BLOCK_FONTS` | `true` | Block web fonts for speed |
| `MYIP_USER_AGENT` | _(Firefox default)_ | Override browser user-agent string |

---

## Project Structure

```
myip-data-extractor/
├── main.py            # Entry point — CLI parsing, orchestration, checkpoint logic
├── browser.py         # BrowserManager, BrowserConfig, Firefox+Tor driver factory
├── scraper.py         # MyIPScraper — page fetching, rate-limit & CAPTCHA handling
├── parser.py          # MyIPParser — HTML table extraction with header auto-detection
├── storage.py         # Storage (JSON) and ImmediateFileWriter (JSON Lines)
├── utils.py           # Logger setup, env helpers, text normalisation
├── change_ip_tor.py   # Standalone utility: rotate Tor circuit via control port
├── tor_browser.py     # Standalone smoke-test: verify Tor + Firefox connectivity
├── requirements.txt   # Python dependencies
├── .env               # Runtime configuration (not committed; copy from .env.example)
└── .env.example       # Configuration template with all available variables
```

### Module responsibilities

- **`main.py`** — wires everything together; owns the page loop, checkpoint save/load, and final JSON write
- **`browser.py`** — single source of truth for Firefox profile creation and Tor SOCKS configuration; `BrowserManager` provides a context manager that guarantees `driver.quit()` on exit
- **`scraper.py`** — stateful page fetcher; handles the cache, retries, rate-limit redirects, and CAPTCHA flow; returns raw HTML to the caller
- **`parser.py`** — stateless; converts raw HTML to a list of row dicts using header-based column detection with a positional fallback
- **`storage.py`** — two writers: `Storage` for an atomic end-of-run JSON dump, `ImmediateFileWriter` for per-page JSONL streaming
- **`utils.py`** — shared helpers: logger factory, Unicode-safe text normaliser, typed env-var readers

---

## Architecture Overview

```
main.py
  └─ BrowserManager (browser.py)       ← Firefox + Tor SOCKS5 proxy
       └─ MyIPScraper (scraper.py)      ← fetch HTML, handle rate-limits / CAPTCHAs
            └─ MyIPParser (parser.py)   ← parse HTML table → list[dict]
  └─ ImmediateFileWriter (storage.py)  ← stream rows → output.jl (per page)
  └─ Storage (storage.py)              ← write final summary → output.json
  └─ Checkpoint (main.py)              ← state/myip_checkpoint.json
```

---

## Known Issues & Limitations

- **Interactive-only** — the first page of every run requires a human to confirm the browser is ready. Fully headless/unattended runs are not supported.
- **JSONL file accumulates across runs** — `output.jl` is opened in append mode; repeated runs on overlapping page ranges produce duplicate records. Deduplicate downstream if needed.
- **Single IP range per run** — each invocation targets one `--ip-start`/`--ip-end` pair. Scraping multiple disjoint ranges requires separate runs with separate output files.
- **Tor circuit is shared** — a browser restart is the only way to get a new Tor exit IP; programmatic circuit rotation via `change_ip_tor.py` requires a Tor control port with `HashedControlPassword` configured in `torrc`.
- **myip.ms schema dependency** — the parser uses header text matching to map columns. If the site redesigns its table headers the mapping may need updating in `parser.py`.
- **No proxy fallback** — if Tor goes down mid-run the scraper raises `ScraperError` and stops rather than falling back to a direct connection.

---

## Future Improvements

- Add a `--no-interactive` flag for fully headless CI runs (auto-retry on CAPTCHA instead of blocking on stdin)
- Integrate `change_ip_tor.py` into the main flow to rotate Tor circuits programmatically without restarting Firefox
- Replace the append-mode JSONL writer with a write-mode that deduplicates by page number on resume
- Add a `--csv` output option alongside JSON and JSONL
- Write unit tests for `parser.py` (purely functional, no browser required) and `utils.py`
- Add a `Makefile` / `justfile` with `run`, `clean`, `reset-checkpoint`, and `test` targets
- Support scraping multiple IP ranges in a single run via a config file
- Publish a Docker image bundling Firefox, geckodriver, and the Python environment for zero-setup deployment
- Add structured logging to a rotating file handler alongside the console output
