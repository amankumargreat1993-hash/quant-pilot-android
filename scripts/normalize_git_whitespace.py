#!/usr/bin/env python3
"""Normalize trailing whitespace only in changed, non-private text files.

Markdown hard-breaks are preserved as explicit ``<br>`` tags. Other text files
have trailing spaces/tabs removed. Binary files and runtime/private state are
never opened or modified. Intended to run immediately before the Windows
installer stages the release overlay for its git diff --check gate.
"""
from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

TEXT_SUFFIXES = {
    ".py", ".md", ".txt", ".ps1", ".bat", ".sh", ".js", ".html",
    ".json", ".yml", ".yaml", ".xml", ".gradle", ".properties",
    ".ini", ".toml", ".mq5", ".cfg",
}
TEXT_NAMES = {".gitignore", ".gitattributes"}
PRIVATE_NAMES = {
    ".env", ".multi_stream_secret", ".mt5_bridge_secret",
    ".multi_stream_channels.json", ".multi_stream_settings.json",
    ".youtube_channels.json", ".youtube_live_discovery.json",
}


def normalize_text_file(path: Path) -> bool:
    """Normalize trailing whitespace in one UTF-8 text file; return changed."""
    if path.name in PRIVATE_NAMES or path.suffix.lower() in {".sqlite", ".sqlite3", ".db", ".log", ".bak", ".pyc", ".pyo"}:
        return False
    if path.suffix.lower() not in TEXT_SUFFIXES and path.name not in TEXT_NAMES:
        return False
    try:
        original = path.read_bytes()
        text = original.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return False

    is_markdown = path.suffix.lower() == ".md"
    output: list[str] = []
    changed = False
    for line in text.splitlines(keepends=True):
        if line.endswith("\r\n"):
            body, ending = line[:-2], "\r\n"
        elif line.endswith("\n"):
            body, ending = line[:-1], "\n"
        elif line.endswith("\r"):
            body, ending = line[:-1], "\r"
        else:
            body, ending = line, ""

        trimmed = body.rstrip(" \t")
        if trimmed != body:
            # Keep Markdown's visual hard line break while removing whitespace
            # that makes `git diff --check` reject the staged patch.
            if is_markdown and trimmed and len(body) - len(trimmed) >= 2:
                trimmed += "<br>"
            body = trimmed
            changed = True
        output.append(body + ending)

    if changed:
        path.write_bytes("".join(output).encode("utf-8"))
    return changed


def _git_paths(root: Path, args: list[str]) -> list[str]:
    try:
        raw = subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        return []
    return [os.fsdecode(item) for item in raw.split(b"\0") if item]


def normalize_changed_files(root: Path) -> list[str]:
    """Normalize only modified tracked and untracked non-ignored project files."""
    paths = set(_git_paths(root, ["diff", "--name-only", "--diff-filter=ACM", "-z"]))
    paths.update(_git_paths(root, ["ls-files", "--others", "--exclude-standard", "-z"]))
    changed: list[str] = []
    for relative in sorted(paths):
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root.resolve())
        except ValueError:
            continue
        if candidate.is_file() and normalize_text_file(candidate):
            changed.append(relative)
    return changed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.root.resolve()
    changed = normalize_changed_files(root)
    print(f"Whitespace normalization complete: {len(changed)} changed text file(s).")
    for item in changed:
        print(f"  {item}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
