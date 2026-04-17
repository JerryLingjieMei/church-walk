import sys
import subprocess
import argparse
import glob
import json
import os
from datetime import datetime, timezone
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

AGENT_BROWSER_GLOB = (
    "~/.agent-browser/browsers/chrome-*/"
    "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
)

POSITIVE_CHURCH_HINTS = {
    "church",
    "chapel",
    "cathedral",
    "basilica",
    "parish",
    "abbey",
    "monastery",
    "kirk",
    "kirche",
    "eglise",
    "église",
    "chiesa",
    "catedral",
    "katedra",
    "duomo",
}

NEGATIVE_CHURCH_HINTS = {
    "statue",
    "bust",
    "window",
    "table",
    "desk",
    "themepark",
    "museum",
    "fortress",
    "temple",
}

INDOOR_HINTS = {
    "indoor",
    "inside",
    "interior",
    "altar",
    "nave",
    "sanctuary",
    "crypt",
    "chapel",
    "chancel",
}

OUTDOOR_HINTS = {
    "outdoor",
    "outside",
    "exterior",
    "facade",
    "façade",
    "street",
    "plaza",
    "courtyard",
    "cemetery",
    "graveyard",
    "tower",
    "rock",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def find_agent_browser_executable() -> str:
    paths = sorted(glob.glob(os.path.expanduser(AGENT_BROWSER_GLOB)))
    if not paths:
        raise RuntimeError(
            "agent-browser Chrome binary not found under ~/.agent-browser/browsers/"
        )
    return paths[-1]


def fetch_rendered_html(url: str, max_scrolls: int, wait_ms: int) -> str:
    executable = find_agent_browser_executable()
    print(f"Fetching rendered page with agent-browser Chrome: {executable}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=executable)
        page = browser.new_page()
        page.goto(url, wait_until="networkidle", timeout=120_000)

        stagnant_rounds = 0
        last_height = 0
        for _ in range(max_scrolls):
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(wait_ms)
            new_height = page.evaluate("document.body.scrollHeight")
            if new_height <= last_height:
                stagnant_rounds += 1
            else:
                stagnant_rounds = 0
                last_height = new_height
            if stagnant_rounds >= 6:
                break

        html = page.content()
        browser.close()
    return html


def _contains_any(text: str, hints: set[str]) -> bool:
    lower = text.lower()
    return any(h in lower for h in hints)


def judge_is_church_from_title(title: str) -> bool | None:
    lower = title.lower()
    positive = sum(1 for h in POSITIVE_CHURCH_HINTS if h in lower)
    negative = sum(1 for h in NEGATIVE_CHURCH_HINTS if h in lower)
    if positive > negative:
        return True
    if negative > positive:
        return False
    return None


def judge_setting_from_title(title: str) -> str:
    lower = title.lower()
    has_indoor = _contains_any(lower, INDOOR_HINTS)
    has_outdoor = _contains_any(lower, OUTDOOR_HINTS)
    if has_indoor and not has_outdoor:
        return "indoor"
    if has_outdoor and not has_indoor:
        return "outdoor"
    return "unknown"


def resolve_is_church(entry: dict) -> bool:
    text_parts = [
        entry.get("title", ""),
        entry.get("url", ""),
        entry.get("thumbnail", ""),
        entry.get("meta", {}).get("anchor_text", ""),
        " ".join(entry.get("meta", {}).get("anchor_attributes", {}).values()),
        " ".join(entry.get("meta", {}).get("image_attributes", {}).values()),
    ]
    text = " ".join(text_parts).lower()
    positive = sum(1 for h in POSITIVE_CHURCH_HINTS if h in text)
    negative = sum(1 for h in NEGATIVE_CHURCH_HINTS if h in text)
    return positive >= negative


def resolve_setting(entry: dict) -> str:
    text_parts = [
        entry.get("title", ""),
        entry.get("url", ""),
        entry.get("meta", {}).get("anchor_text", ""),
        " ".join(entry.get("meta", {}).get("anchor_attributes", {}).values()),
        " ".join(entry.get("meta", {}).get("image_attributes", {}).values()),
    ]
    text = " ".join(text_parts).lower()
    indoor_score = sum(1 for h in INDOOR_HINTS if h in text)
    outdoor_score = sum(1 for h in OUTDOOR_HINTS if h in text)
    if indoor_score > outdoor_score:
        return "indoor"
    if outdoor_score > indoor_score:
        return "outdoor"
    # Force a deterministic final label when unknown.
    return "indoor"


def finalize_entry(entry: dict) -> dict:
    if entry.get("is_church") is None:
        entry["is_church"] = resolve_is_church(entry)
    if entry.get("setting") not in {"indoor", "outdoor"}:
        entry["setting"] = resolve_setting(entry)
    entry["church_status"] = "valid" if entry["is_church"] else "invalid"
    return entry


def _normalize_attrs(attrs: dict) -> dict:
    normalized = {}
    for key, value in attrs.items():
        if isinstance(value, list):
            normalized[key] = " ".join(str(v) for v in value)
        else:
            normalized[key] = str(value)
    return normalized


def _default_entry(url: str, title: str, thumbnail: str, meta: dict) -> dict:
    entry = {
        "url": url,
        "title": title,
        "thumbnail": thumbnail,
        "setting": judge_setting_from_title(title),
        "is_church": judge_is_church_from_title(title),
        "meta": meta,
    }
    return finalize_entry(entry)


def load_existing_entries(path: str) -> tuple[list[dict], dict]:
    if not os.path.exists(path):
        return [], {}

    try:
        with open(path, "r", encoding="utf-8") as f:
            existing = json.load(f)
    except (json.JSONDecodeError, OSError):
        return [], {}

    entries: list[dict] = []
    if isinstance(existing, list):
        for item in existing:
            if isinstance(item, dict) and item.get("url"):
                entries.append(item)
    elif isinstance(existing, dict):
        # Backward compatibility with old url-keyed schema.
        for url, data in existing.items():
            if not isinstance(data, dict):
                continue
            title = data.get("title") or "untitled"
            thumbnail = data.get("thumbnail") or ""
            if not thumbnail:
                continue
            entry = _default_entry(
                url=url,
                title=title,
                thumbnail=thumbnail,
                meta={"migrated_from_legacy_schema": True},
            )
            if "is_church" in data:
                entry["is_church"] = bool(data["is_church"])
            if "setting" in data:
                entry["setting"] = data["setting"]
            entry = finalize_entry(entry)
            entries.append(entry)

    by_url = {entry["url"]: entry for entry in entries if entry.get("url")}
    return entries, by_url


def main():
    parser = argparse.ArgumentParser(description="Scrape superspl.at for church splats")
    parser.add_argument(
        "--output",
        "-o",
        default="church_splats.json",
        help="Path to output JSON file",
    )
    parser.add_argument(
        "--max-scrolls",
        type=int,
        default=120,
        help="Maximum number of scroll rounds when loading more results",
    )
    parser.add_argument(
        "--wait-ms",
        type=int,
        default=900,
        help="Wait time (ms) after each scroll round",
    )
    parser.add_argument(
        "--max-new",
        type=int,
        default=2000,
        help="Maximum number of new entries to add in one run",
    )
    args = parser.parse_args()

    output_file = args.output
    entries, by_url = load_existing_entries(output_file)

    source_url = "https://superspl.at/?q=church&time=all"
    print(f"Fetching {source_url}")
    html = fetch_rendered_html(source_url, args.max_scrolls, args.wait_ms)
    soup = BeautifulSoup(html, "html.parser")

    seen_links = set()
    added = 0
    scanned = 0
    run_time = now_iso()

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/scene/" not in href:
            continue

        url = urljoin("https://superspl.at", href)
        if url in seen_links:
            continue
        seen_links.add(url)
        scanned += 1

        img = a.find("img")
        if not img:
            continue

        title = (a.get("title") or img.get("alt") or a.text.strip() or "untitled").strip()
        thumb_src = img.get("src")
        if not thumb_src:
            continue
        thumbnail = urljoin("https://superspl.at", thumb_src)

        meta = {
            "source_query_url": source_url,
            "source_rank": scanned,
            "scraped_at": run_time,
            "anchor_text": a.get_text(" ", strip=True),
            "anchor_attributes": _normalize_attrs(a.attrs),
            "image_attributes": _normalize_attrs(img.attrs),
        }

        entry = _default_entry(url=url, title=title, thumbnail=thumbnail, meta=meta)
        print(
            f"Processing: {title} ({url}) -> is_church={entry['is_church']} ({entry['church_status']}), setting={entry['setting']}"
        )

        if url in by_url:
            # Refresh with latest metadata/judgement each run.
            by_url[url].update(entry)
        else:
            entries.append(entry)
            by_url[url] = entry
            added += 1
            if added >= args.max_new:
                break

    entries.sort(key=lambda e: (e.get("meta", {}).get("source_rank", 10**9), e.get("url", "")))
    entries = [finalize_entry(entry) for entry in entries]

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)

    print(f"Done! Results saved to {output_file}. scanned={scanned}, added={added}, total={len(entries)}")
    
    # Automatically run the filtering/generation script if it exists in the same scripts directory
    filter_script = os.path.join(os.path.dirname(__file__), "filter_splats.py")
    if os.path.exists(filter_script):
        print("\n--- Running filter_splats.py to regenerate splats.js ---")
        try:
            subprocess.run([sys.executable, filter_script], check=True)
        except Exception as e:
            print(f"Error running filter script: {e}")



if __name__ == "__main__":
    main()
