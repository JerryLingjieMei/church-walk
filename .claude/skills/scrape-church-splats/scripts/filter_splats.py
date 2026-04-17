#!/usr/bin/env python3
"""Filter church_splats.json and regenerate splats.json for the viewer.

Removes entries that are not actual churches/chapels/cathedrals based on
title analysis — video games, statues, test scans, non-church buildings, etc.

Usage:
    python3 filter_splats.py                # filter and regenerate
    python3 filter_splats.py --dry-run      # preview what would be removed
"""

import json
import sys
from pathlib import Path

CWD_DIR = Path.cwd()
SPLATS_JSON = CWD_DIR / "church_splats.json"
VIEWER_JS = CWD_DIR / "splats.js"

# ── Entries to EXCLUDE by exact title match ──────────────────────────────────
# These were marked is_church=true by the scraper but are not actual churches.
EXCLUDE_TITLES = {
    # Video game scenes
    "Resident Evil 2 : Police Station",
    "Resident Evil 4 Remake Church Save Room",
    # Not churches — named after Churchill / Christchurch city
    "Chartwell, Winston Churchill's Study",
    "Queen Victoria statue, Christchurch NZ",
    "Captain Cook Statue, Christchurch NZ",
    "christchurch-cathedral-statue",
    # Geological / natural formations
    "Church Rock",
    # Fragments / details only (not full church scans)
    "Church Window",
    "Church Arch Luma",
    "Church Arch",
    "Church altar",
    "Furstenau altar",
    "Oltar Jermenska",
    "Khachkar set - Bjni Church in Armenia",
    "Starry Sky Coffered Ceiling",
    # Technical / test names
    "Church test",
    "Location0016-Churchel001_Super",
    "splat_45000",
    "byz_splat_60000",
    "byz_splat_31252",
    "Portal4M_340",
    "Portal1,5M_340",
    "Production_2",
    "issad",
    "Panxworth3",
    "gs_FOA_plant_v2",
    "gs_Cristo_Coronacion",
    "kaaba15m_normals",
    "san francisco de asis prueba",
    # Non-church art / architecture
    "psiche",
    "Sala di Psiche, Mantua",
    "Loggia di Psiche",
    "Loggia di Galatea",
    "Piccolomini Library",
    "Hintze Hall",
    # Not churches
    "Reynoldston v1",
    "Grandin Print Shop",
    "Villa Morelos",
    "Pizarro's room, preview",
    "Mausoleum of Don Francisco Pizarro / Sala Sepulcro de Don Francisco Pizarro",
    "Basilica of Maxentius",
    "Abandoned Themepark Church",
    "Submerged Ancient Church at Sapanca Lake",
    # Sculptures / artworks (not church scans)
    "The resurrected and the Devil",
    "WIDOW IN TEARS",
    # Non-Latin titles that aren't churches
    "碧血剑01",
    "双林寺造像03",
    "tumbochka2",
    # Non-church structures
    "jaisalmer dame porte",
}


def load_splats():
    with open(SPLATS_JSON) as f:
        return json.load(f)


def filter_entries(data):
    """Return (kept, removed) lists."""
    kept, removed = [], []
    for entry in data:
        title = entry["title"]
        if not entry.get("is_church"):
            removed.append((entry, "is_church=false"))
        elif title in EXCLUDE_TITLES:
            removed.append((entry, "excluded by title"))
        else:
            kept.append(entry)
    return kept, removed


def build_viewer_json(filtered):
    """Build the slim [{id, title, thumb}, …] list for the HTML viewer."""
    items = []
    for entry in filtered:
        scene_id = entry["url"].split("/")[-1]
        items.append({
            "id": scene_id,
            "title": entry["title"],
            "thumb": entry["thumbnail"],
            "setting": entry.get("setting", "indoor"),
        })
    return items


def main():
    dry_run = "--dry-run" in sys.argv

    data = load_splats()
    kept, removed = filter_entries(data)

    print(f"Total:   {len(data)}")
    print(f"Kept:    {len(kept)}")
    print(f"Removed: {len(removed)}")

    if removed:
        print("\n── Removed ──")
        for entry, reason in removed:
            print(f"  ✗ {entry['title']}  ({reason})")

    if dry_run:
        print("\n(dry run — no files modified)")
        return

    # Write filtered full JSON
    with open(SPLATS_JSON, "w") as f:
        json.dump(kept, f, indent=2, ensure_ascii=False)
    print(f"\n✓ Wrote {SPLATS_JSON.name} ({len(kept)} entries)")

    # Write slim viewer JS
    viewer_data = build_viewer_json(kept)
    with open(VIEWER_JS, "w") as f:
        f.write("// Auto-generated from church_splats.json — do not edit by hand\n")
        f.write("const SPLATS_DATA = ")
        json.dump(viewer_data, f, indent=2, ensure_ascii=False)
        f.write(";\n")
    print(f"✓ Wrote {VIEWER_JS.name} ({len(viewer_data)} entries)")


if __name__ == "__main__":
    main()
