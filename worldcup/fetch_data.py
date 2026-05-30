"""Download the raw World Cup CSVs to a local cache.

Source: a pinned commit of github.com/martj42/international_results (public, no
auth) -- see config.DATASET_REF. The three files cover matches, individual goals
and penalty shootouts for international football back to 1872; the analysis layer
filters them down to the World Cup.

Robustness:
  * pinned commit   -> reproducible (the branch can't shift under us)
  * retry + backoff -> survives transient network / GitHub blips
  * atomic write    -> a dropped connection can't leave a truncated CSV that a
                       later run mistakes for a good cache
"""

from __future__ import annotations

import logging
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config

log = logging.getLogger(__name__)


def _download(url: str, dest: Path) -> None:
    """Fetch one URL into dest atomically, retrying transient failures."""
    last_exc: Exception | None = None
    for attempt in range(1, config.HTTP_RETRIES + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
            with urllib.request.urlopen(req, timeout=config.HTTP_TIMEOUT) as resp:
                data = resp.read()
            # A valid file here starts with a header row naming the date column.
            if not data.startswith(b"date,"):
                raise ValueError(
                    f"unexpected content from {url} (first bytes: {data[:40]!r})"
                )
            tmp = dest.with_suffix(dest.suffix + ".part")
            tmp.write_bytes(data)
            os.replace(tmp, dest)  # atomic on the same filesystem
            return
        except (urllib.error.URLError, ValueError, TimeoutError) as exc:
            last_exc = exc
            if attempt < config.HTTP_RETRIES:
                wait = config.HTTP_BACKOFF * (2 ** (attempt - 1))
                log.warning(
                    "  retry   %s (attempt %d failed: %s)", dest.name, attempt, exc
                )
                time.sleep(wait)
    raise RuntimeError(
        f"failed to download {url} after {config.HTTP_RETRIES} attempts"
    ) from last_exc


def fetch(force: bool = False) -> list[Path]:
    """Download each CSV into data/, skipping files already cached.

    Set force=True to re-download even when a cached copy exists.
    """
    config.DATA_DIR.mkdir(exist_ok=True)
    paths: list[Path] = []
    for name in config.FILES:
        dest = config.DATA_DIR / name
        if dest.exists() and not force:
            log.info("  cached  %s", name)
        else:
            log.info("  fetch   %s", name)
            _download(f"{config.BASE_URL}/{name}", dest)
        paths.append(dest)
    return paths


if __name__ == "__main__":
    config.setup_logging()
    fetch()
