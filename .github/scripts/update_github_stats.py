#!/usr/bin/env python3
"""Fetch GitHub Stats SVGs from available github-readme-stats mirrors."""

from __future__ import annotations

import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

USERNAME = "saad2134"
REQUEST_TIMEOUT_SECONDS = 15

# Ordered list of mirrors to try when downloading GitHub Stats SVGs.
MIRRORS = [
    "https://github-readme-stats-davevad93s-projects.vercel.app",
    "https://github-stats-extended.vercel.app",
    "https://github-readme-stats.vercel.app",
    "https://github-readme-stats-fast.vercel.app",
]

# Locales referenced across README.md and locales/README.*.md.
LOCALES = [
    "en",
    "ar",
    "cn",
    "de",
    "es",
    "fr",
    "id",
    "ja",
    "pt-br",
    "ru",
]

BASE_QUERY = {
    "username": USERNAME,
    "show_icons": "true",
    "theme": "dark",
    "show": "discussions_answered,prs_merged,reviews",
    "include_all_commits": "true",
}

ERROR_MARKERS = (
    "something went wrong",
    "api error",
    "rate limit",
    "maximum retry",
    "could not resolve to a user",
)

OUTPUT_DIR = Path(__file__).resolve().parents[2] / "assets" / "stats"


def validate_svg(raw_bytes: bytes) -> tuple[bool, str, str]:
    """Validate that response bytes represent a healthy github-readme-stats SVG."""
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return False, f"invalid UTF-8: {exc}", ""

    normalized = text.replace("\r\n", "\n").strip() + "\n"
    lowered = normalized.lower()

    if "<svg" not in lowered:
        return False, "missing <svg> element", ""

    for marker in ERROR_MARKERS:
        if marker in lowered:
            return False, f"error card detected ({marker})", ""

    if 'data-testid="card-title"' not in normalized or 'data-testid="main-card-body"' not in normalized:
        return False, "missing expected stats card structure", ""

    try:
        root = ET.fromstring(normalized)
    except ET.ParseError as exc:
        return False, f"malformed XML/SVG: {exc}", ""

    if not root.tag.endswith("svg"):
        return False, f"unexpected root tag: {root.tag}", ""

    return True, "ok", normalized


def fetch_locale_svg(locale: str, mirrors: list[str]) -> tuple[str | None, str | None]:
    """Try mirrors in order and return (mirror_url, svg_text) for the first valid response."""
    params = {**BASE_QUERY, "locale": locale}
    query = urllib.parse.urlencode(params)

    for mirror in mirrors:
        url = f"{mirror.rstrip('/')}/api?{query}"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "saad2134-github-stats-updater/1.0",
                "Accept": "image/svg+xml,application/xml;q=0.9,*/*;q=0.8",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
                status = getattr(resp, "status", 200)
                if status != 200:
                    print(f"  [skip] {mirror} ({locale}): HTTP {status}", file=sys.stderr)
                    continue
                body = resp.read()
        except urllib.error.HTTPError as exc:
            print(f"  [skip] {mirror} ({locale}): HTTP {exc.code}", file=sys.stderr)
            continue
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"  [skip] {mirror} ({locale}): {exc}", file=sys.stderr)
            continue

        ok, reason, svg_text = validate_svg(body)
        if not ok:
            print(f"  [skip] {mirror} ({locale}): {reason}", file=sys.stderr)
            continue

        return mirror, svg_text

    return None, None


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    preferred_mirrors = list(MIRRORS)

    updated = 0
    unchanged = 0
    kept_stale = 0
    hard_failures = 0

    for locale in LOCALES:
        target = OUTPUT_DIR / f"github-stats-{locale}.svg"
        print(f"Fetching locale={locale}...")
        mirror, svg_text = fetch_locale_svg(locale, preferred_mirrors)

        if mirror is None or svg_text is None:
            if target.exists():
                print(
                    f"  [warn] All mirrors failed for locale={locale}; keeping existing {target.name}",
                    file=sys.stderr,
                )
                kept_stale += 1
            else:
                print(
                    f"  [error] All mirrors failed for locale={locale} and no cached file exists",
                    file=sys.stderr,
                )
                hard_failures += 1
            continue

        # Move the working mirror to the front so subsequent locales avoid dead mirrors.
        if preferred_mirrors[0] != mirror:
            preferred_mirrors.remove(mirror)
            preferred_mirrors.insert(0, mirror)

        existing = target.read_text(encoding="utf-8") if target.exists() else None
        if existing == svg_text:
            print(f"  [ok] {target.name} unchanged (from {mirror})")
            unchanged += 1
        else:
            target.write_text(svg_text, encoding="utf-8", newline="\n")
            print(f"  [updated] {target.name} (from {mirror})")
            updated += 1

    print(
        f"Summary: updated={updated}, unchanged={unchanged}, "
        f"kept_existing={kept_stale}, failed={hard_failures}"
    )

    if hard_failures > 0 or (updated == 0 and unchanged == 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
