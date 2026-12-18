#!/usr/bin/env python3
"""Resolve the official llama.cpp Windows x64 CPU release archive.

The stable `/releases/latest` endpoint intentionally excludes prereleases. llama.cpp
publishes its Windows CPU binaries on the frequently updated `bNNNNN` prereleases,
so use the complete Releases API list and select the newest matching official asset.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from typing import Any

API_URL = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=100"
ASSET_RE = re.compile(r"^llama-b(?P<build>\d+)-bin-win-cpu-x64\.zip$", re.IGNORECASE)
OFFICIAL_PREFIX = "https://github.com/ggml-org/llama.cpp/releases/download/"


def _published_key(release: dict[str, Any]) -> str:
    return str(release.get("published_at") or release.get("created_at") or "")


def select_asset(releases: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Return the newest suitable official Windows x64 CPU archive, or None."""
    matches: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for release in releases:
        tag = str(release.get("tag_name") or "")
        if not tag.startswith("b"):
            # Stable version releases may not carry the platform binaries.
            continue
        for asset in release.get("assets") or []:
            name = str(asset.get("name") or "")
            url = str(asset.get("browser_download_url") or "")
            size = int(asset.get("size") or 0)
            asset_match = ASSET_RE.fullmatch(name)
            if (
                asset_match
                and asset_match.group("build") == tag[1:]
                and url.startswith(OFFICIAL_PREFIX + tag + "/")
                and size >= 10_000_000
            ):
                matches.append((_published_key(release), release, asset))
    if not matches:
        return None
    _, release, asset = max(matches, key=lambda item: (item[0], int(item[1].get("id") or 0)))
    return {
        "tag": str(release.get("tag_name")),
        "name": str(asset["name"]),
        "url": str(asset["browser_download_url"]),
        "size": int(asset.get("size") or 0),
    }


def fetch_releases() -> list[dict[str, Any]]:
    request = urllib.request.Request(
        API_URL,
        headers={
            "User-Agent": "QUANT-PILOT-Windows-Installer/1.0",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, list):
        raise RuntimeError("GitHub Releases API returned an unexpected response shape.")
    return payload


def main() -> int:
    try:
        release_list = fetch_releases()
        result = select_asset(release_list)
        if not result:
            available = [
                f"{r.get('tag_name')}: {a.get('name')}"
                for r in release_list
                for a in (r.get("assets") or [])
                if "win" in str(a.get("name", "")).lower() and "cpu" in str(a.get("name", "")).lower()
            ]
            raise RuntimeError(
                "No official llama.cpp Windows x64 CPU archive was found in the 100 newest releases. "
                "Windows CPU assets are published on bNNNNN prereleases, not necessarily the stable latest release. "
                f"Matching Windows/CPU assets seen: {', '.join(available[:12]) or 'none'}"
            )
        print(json.dumps(result, separators=(",", ":")))
        return 0
    except Exception as exc:
        print(f"llama.cpp asset discovery failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
