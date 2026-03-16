#!/usr/bin/env python
"""
SwissTransfer Download Drainer

Repeatedly downloads files from a SwissTransfer link (consuming only a
configurable amount per request) to exhaust the transfer's download quota.

Usage:
    python swisstransfer_drain.py <url> [--iterations N | --drain-all] [--chunk-size BYTES]

Examples:
    python swisstransfer_drain.py https://www.swisstransfer.com/d/abc123 --iterations 5
    python swisstransfer_drain.py https://www.swisstransfer.com/d/abc123 --drain-all
    python swisstransfer_drain.py https://www.swisstransfer.com/d/abc123 --drain-all --chunk-size 524288
"""

import argparse
import math
import re
import sys
import time
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import json
import ssl


SWISSTRANSFER_API = "https://www.swisstransfer.com/api/links/{link_uuid}"
DOWNLOAD_URL = "https://{host}/api/download/{link_uuid}/{file_uuid}"
DEFAULT_CHUNK_SIZE = 1024 * 1024  # 1 MB

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://www.swisstransfer.com/",
    "Origin": "https://www.swisstransfer.com",
    "Accept": "application/json",
}


def extract_link_uuid(url: str) -> str:
    """Extract the link UUID from a SwissTransfer URL."""
    match = re.search(r"/d/([a-f0-9-]+)", url)
    if not match:
        raise ValueError(f"Could not extract link UUID from URL: {url}")
    return match.group(1)


def fetch_link_data(link_uuid: str) -> dict:
    """Fetch transfer metadata from the SwissTransfer API."""
    api_url = SWISSTRANSFER_API.format(link_uuid=link_uuid)
    req = Request(api_url, headers=HEADERS)
    ctx = ssl.create_default_context()
    with urlopen(req, context=ctx) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "data" not in data:
        raise RuntimeError(f"Unexpected API response: {data}")

    return data["data"]


def download_partial(url: str, chunk_size: int) -> int:
    """
    Start downloading from *url*, read at most *chunk_size* bytes,
    then close the connection. Returns the number of bytes read.
    """
    req = Request(url, headers={
        "User-Agent": HEADERS["User-Agent"],
        "Referer": HEADERS["Referer"],
    })
    ctx = ssl.create_default_context()
    try:
        resp = urlopen(req, context=ctx)
        data = resp.read(chunk_size)
        resp.close()
        return len(data)
    except HTTPError as exc:
        if exc.code == 404:
            return -1  # quota likely exhausted
        raise


def print_transfer_info(link_data: dict) -> None:
    """Display transfer details."""
    container = link_data["container"]
    credits_left = link_data["downloadCounterCredit"]
    limit = container["downloadLimit"]

    print(f"\n{'-' * 60}")
    print(f"  Transfer UUID : {link_data['linkUUID']}")
    print(f"  Download host : {link_data['downloadHost']}")
    print(f"  Quota         : {credits_left} / {limit} remaining")
    print(f"  Expires       : {link_data['expiredDate']}")
    print(f"  Files:")
    for f in container["files"]:
        size_mb = f["fileSizeInBytes"] / (1024 * 1024)
        print(f"    * {f['fileName']}  ({size_mb:.2f} MB)  [downloads: {f['downloadCounter']}]")
    print(f"{'-' * 60}\n")


def drain(link_uuid: str, iterations: int | None, chunk_size: int) -> None:
    """
    Core loop: download each file partially for *iterations* rounds,
    or until the quota is exhausted when *iterations* is None (drain-all).
    """
    link_data = fetch_link_data(link_uuid)
    print_transfer_info(link_data)

    host = link_data["downloadHost"]
    files = link_data["container"]["files"]
    credits_left = link_data["downloadCounterCredit"]

    if credits_left == 0:
        print("Quota is already exhausted — nothing to do.")
        return

    num_files = len(files)

    if iterations is None:
        # drain-all: each iteration consumes one credit per file
        iterations = math.ceil(credits_left / num_files)
        print(f"Drain-all mode: ~{iterations} iterations needed "
              f"({credits_left} credits, {num_files} file(s))\n")
    else:
        print(f"Running {iterations} iteration(s) across {num_files} file(s)\n")

    chunk_label = (
        f"{chunk_size} B" if chunk_size < 1024
        else f"{chunk_size / 1024:.0f} KB" if chunk_size < 1024 * 1024
        else f"{chunk_size / (1024 * 1024):.2f} MB"
    )

    completed = 0
    for i in range(1, iterations + 1):
        for f in files:
            url = DOWNLOAD_URL.format(
                host=host, link_uuid=link_uuid, file_uuid=f["UUID"]
            )
            bytes_read = download_partial(url, chunk_size)

            if bytes_read < 0:
                print(f"  [{i}/{iterations}] {f['fileName']}: request failed (quota likely exhausted)")
                # Verify
                updated = fetch_link_data(link_uuid)
                if updated["downloadCounterCredit"] == 0:
                    print("\nQuota fully exhausted.")
                    return
            else:
                read_label = (
                    f"{bytes_read} B" if bytes_read < 1024
                    else f"{bytes_read / 1024:.0f} KB" if bytes_read < 1024 * 1024
                    else f"{bytes_read / (1024 * 1024):.2f} MB"
                )
                print(f"  [{i}/{iterations}] {f['fileName']}: read {read_label}, connection closed")

        completed = i

        # Brief pause to avoid hammering the server
        if i < iterations:
            time.sleep(0.1)

    # Final status
    print(f"\nCompleted {completed} iteration(s).")
    try:
        updated = fetch_link_data(link_uuid)
        remaining = updated["downloadCounterCredit"]
        print(f"Credits remaining: {remaining} / {updated['container']['downloadLimit']}")
    except Exception:
        print("Could not fetch final quota status.")


def parse_size(value: str) -> int:
    """Parse a human-friendly size string like '1MB', '512KB', '2048'."""
    value = value.strip().upper()
    multipliers = {"B": 1, "KB": 1024, "K": 1024, "MB": 1024**2, "M": 1024**2, "GB": 1024**3, "G": 1024**3}
    for suffix, mult in sorted(multipliers.items(), key=lambda x: -len(x[0])):
        if value.endswith(suffix):
            return int(float(value[: -len(suffix)]) * mult)
    return int(value)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Drain download quota from a SwissTransfer link.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("url", help="SwissTransfer download URL (https://www.swisstransfer.com/d/...)")

    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "-n", "--iterations",
        type=int,
        default=None,
        help="Number of download iterations to perform",
    )
    group.add_argument(
        "--drain-all",
        action="store_true",
        help="Keep downloading until the quota is fully exhausted",
    )

    parser.add_argument(
        "-s", "--chunk-size",
        type=str,
        default="1MB",
        help="Max bytes to read per request before closing (default: 1MB). "
             "Accepts human-friendly sizes: 512KB, 1MB, etc.",
    )

    args = parser.parse_args()

    link_uuid = extract_link_uuid(args.url)
    chunk_size = parse_size(args.chunk_size)
    iterations = None if args.drain_all else (args.iterations or 1)

    print(f"Link UUID  : {link_uuid}")
    print(f"Chunk size : {chunk_size} bytes ({args.chunk_size})")

    drain(link_uuid, iterations, chunk_size)


if __name__ == "__main__":
    main()
