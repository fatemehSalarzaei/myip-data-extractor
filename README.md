# myip-data-extractor

Scrapes IP data from myip.ms using Selenium (Firefox) with all traffic routed
through a Tor SOCKS5 proxy.

---

## Browser architecture

**Selenium always launches normal system Firefox.**
The Tor Browser binary is never controlled directly by Selenium.

Anonymity comes from routing Firefox traffic through the Tor SOCKS5 proxy —
not from which Firefox binary is used. A normal Firefox window does **not**
mean your real IP is exposed, provided the proxy preferences are correctly set.

---

## Tor modes

Set `MYIP_TOR_MODE` in `.env`:

| Mode | Port | How to start Tor |
|---|---|---|
| `system` (recommended) | 9050 | `brew services start tor` / `sudo systemctl start tor` |
| `tor_browser_proxy` | 9150 | Open Tor Browser app — do **not** close it |

### Verify Tor is running before scraping

```bash
# system Tor
nc -vz 127.0.0.1 9050

# Tor Browser proxy
nc -vz 127.0.0.1 9150
```

Then confirm the exit node in Firefox:

```
https://check.torproject.org
```

---

## Quick start (system Tor — recommended)

```bash
# 1. Install dependencies
brew install tor geckodriver firefox
brew services start tor

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Run
python main.py --start-page 1 --end-page 1
```

`.env` settings for system Tor:

```env
MYIP_TOR_MODE=system
MYIP_TOR_HOST=127.0.0.1
MYIP_TOR_PORT=9050
MYIP_GECKODRIVER_PATH=/opt/homebrew/bin/geckodriver
```

---

## Tor Browser proxy mode

Use this if you prefer Tor Browser as the Tor provider but still want Selenium
to control a normal Firefox instance.

1. Open Tor Browser and leave it running (do not close it).
2. Set in `.env`:

```env
MYIP_TOR_MODE=tor_browser_proxy
MYIP_TOR_HOST=127.0.0.1
MYIP_TOR_PORT=9150
```

To start Tor Browser automatically when the SOCKS port is not yet reachable:

```env
MYIP_TOR_AUTO_START=true
MYIP_TOR_START_COMMAND=open -a "Tor Browser"
```

---

## All browser environment variables

| Variable | Default | Description |
|---|---|---|
| `MYIP_TOR_MODE` | `system` | `system` or `tor_browser_proxy` |
| `MYIP_TOR_HOST` | `127.0.0.1` | Tor SOCKS proxy host |
| `MYIP_TOR_PORT` | derived from mode | Override SOCKS port |
| `MYIP_GECKODRIVER_PATH` | auto-detect | Path to geckodriver binary |
| `MYIP_HEADLESS` | `false` | Run Firefox headlessly |
| `MYIP_BROWSER_PROFILE_DIR` | `./profiles/myip_selenium_firefox_tor` | Persistent Firefox profile |
| `MYIP_TOR_AUTO_START` | `false` | Start Tor automatically if unreachable |
| `MYIP_TOR_START_COMMAND` | — | Shell command to start Tor |