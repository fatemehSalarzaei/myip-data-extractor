import logging
import os


def setup_logger() -> logging.Logger:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    return logging.getLogger("myip_ms_scraper")


def normalize_text(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def unique_headers(headers: list[str]) -> list[str]:
    """Ensures duplicated table headers do not overwrite each other in row dicts."""
    seen: dict[str, int] = {}
    result: list[str] = []

    for index, header in enumerate(headers, start=1):
        clean_header = normalize_text(header) or f"column_{index}"

        if clean_header not in seen:
            seen[clean_header] = 1
            result.append(clean_header)
            continue

        seen[clean_header] += 1
        result.append(f"{clean_header}_{seen[clean_header]}")

    return result


def get_env_int(name: str, default: int) -> int:
    raw_value = os.getenv(name)
    if not raw_value:
        return default

    try:
        return int(raw_value)
    except ValueError:
        return default


def get_env_float(name: str, default: float) -> float:
    raw_value = os.getenv(name)
    if not raw_value:
        return default

    try:
        return float(raw_value)
    except ValueError:
        return default


def get_env_bool(name: str, default: bool) -> bool:
    raw_value = os.getenv(name)
    if not raw_value:
        return default

    return raw_value.strip().lower() in ("1", "true", "yes")


def get_env_str(name: str, default: str | None = None) -> str | None:
    """Return the env var value, or *default* when the var is unset or empty."""
    raw_value = os.getenv(name)
    if not raw_value:
        return default
    return raw_value
