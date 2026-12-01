#!/usr/bin/env python3
"""Download the JRC/Eurostat 2021 100 m population grid archive."""

from __future__ import annotations

import argparse
import shutil
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "data/raw/population/JRC-ESTAT_Census_Population_2021_100m.zip"
SOURCE = (
    "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/MAPS/"
    "JRC-ESTAT_Census_Population_2021_100m/JRC-ESTAT_Census_Population_2021_100m.zip"
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT, help="downloaded ZIP path")
    args = parser.parse_args()
    if args.out.exists() and args.out.stat().st_size:
        print(f"Population grid archive already exists: {args.out}")
        return
    args.out.parent.mkdir(parents=True, exist_ok=True)
    partial = args.out.with_suffix(args.out.suffix + ".part")
    request = urllib.request.Request(
        SOURCE,
        headers={"User-Agent": "tndp-tools/0.1 (research population-grid input)"},
    )
    print(f"Downloading JRC/Eurostat population grid to {args.out}")
    try:
        with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as dst:
            shutil.copyfileobj(response, dst)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        partial.unlink(missing_ok=True)
        raise SystemExit(f"Population grid download failed: {exc}") from exc
    if not partial.stat().st_size:
        partial.unlink(missing_ok=True)
        raise SystemExit("Downloaded population grid archive is empty")
    partial.replace(args.out)
    print(f"Downloaded {args.out.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
