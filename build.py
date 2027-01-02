"""Build the static catalog and Nuvio import from the checked-in picks."""
from datetime import date, datetime, timezone
import json
import os
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "docs"
# Change this to the HTTPS URL serving docs/, with no trailing slash.
BASE = "https://nexxus22.github.io/screenroom"
ADDON = "org.screenroom.catalogs"
GENRES = [
    ("action", "Action", False),
    ("comedy", "Comedy", True),
    ("thriller", "Thriller", True),
    ("sci-fi", "Sci-Fi", True),
    ("horror", "Horror", False),
]
NEW_GENRES = [
    ("drama", "Drama", True),
    ("romance", "Romance", False),
    ("documentary", "Documentary", True),
]
HOME = [
    ("movies-for-tonight", "Movies for Tonight", "movie"),
    ("shows-worth-starting", "Shows Worth Starting", "series"),
    ("short-episodes", "Short Episodes", "series"),
    ("family-movies", "Family Movies", "movie"),
]
FRESH = [
    ("new-movies-to-watch", "New Movies to Watch", "movie"),
    ("popular-shows", "Popular Shows", "series"),
]
STREAMING = ("streaming", "Popular on Streaming", "all")
CHARTS = [
    ("popular-movies-america", "Popular Movies in America", "movie"),
    ("popular-shows-america", "Popular Shows in America", "series"),
]
THEATERS = ("theaters", "Now in Theaters", "movie")


def folder_tabs(genres):
    tabs = []
    for slug, title, shows in genres:
        tabs.append((f"{slug}-movies", f"{title} Movies", "movie"))
        if shows:
            tabs.append((f"{slug}-shows", f"{title} Shows", "series"))
    return tabs


FOLDER_TABS = folder_tabs(GENRES)
NEW_FOLDER_TABS = folder_tabs(NEW_GENRES)

# Weekly genre lists, used inside the folders only (never as Home rows).
POPULAR = [(f"popular-{slug}", f"Popular {title}", "movie", title) for slug, title, _ in GENRES]

PICKS = json.loads((ROOT / "picks.json").read_text(encoding="utf-8"))
# A Monday anchor gives a continuous ISO-week index across ISO year boundaries.
EPOCH = date(2026, 12, 28)


def window(picks, start, count):
    if not picks:
        return []
    start %= len(picks)
    return (picks[start:] + picks[:start])[:count]


def weekly_picks(day):
    week = (day - EPOCH).days // 7
    # Three familiar lanes followed by five categories of discovery picks.
    lanes = []
    for index, group in enumerate(PICKS["tonight"]):
        step, phase = divmod(week + index % 2, 2)
        pair = window(group, step + index - (1 - index % 2), 2)
        # Advance four lanes each week and switch the opening title in all eight.
        lanes.append(pair if phase else pair[::-1])
    ordered_lanes = [lanes[i] for i in (0, 3, 5, 1, 4, 6, 2, 7)]
    movies = [pick for round_picks in zip(*ordered_lanes) for pick in round_picks]
    familiar, discovery = [window(group, week * 4, 8) for group in PICKS["starting"]]
    shows = [pick for pair in zip(familiar, discovery) for pick in pair]
    family_opening = window(PICKS["family"], week * 8, 8)
    family = family_opening + [pick for pick in PICKS["family"] if pick not in family_opening]
    return dict(zip((slug for slug, _, _ in HOME),
                    (movies, shows, window(PICKS["short"], week * 8, 16), family)))


def home_pool_ids():
    return {pick[0] for group in PICKS["tonight"] + PICKS["starting"]
            + [PICKS["short"], PICKS["family"]] for pick in group}


def curated_catalogs(day):
    selected = weekly_picks(day) | PICKS["folders"]
    return {catalog_path(kind, slug): {"metas": [preview(*pick[:2], kind, pick[2])
                                                for pick in selected[slug]]}
            for slug, _, kind in HOME + FOLDER_TABS + NEW_FOLDER_TABS}


def poster(imdb_id):
    return f"https://images.metahub.space/poster/medium/{imdb_id}/img"


def source(addon, media_type, catalog_id, genre=""):
    return {"provider": "addon", "addonId": addon, "type": media_type,
            "catalogId": catalog_id, "genre": genre}


def folder(slug, title, sources):
    return {
        "id": f"screenroom-{slug}", "title": title, "tileShape": "LANDSCAPE",
        "hideTitle": True, "focusGifEnabled": False,
        "coverImageUrl": f"{BASE}/covers/{slug}.jpg",
        "sources": sources,
        "catalogSources": [{k: v for k, v in item.items() if k != "provider"}
                           for item in sources],
    }


def collection(slug, title, folders):
    return {"id": f"screenroom-{slug}", "title": title, "pinToTop": False,
            "focusGlowEnabled": False, "viewMode": "TABBED_GRID",
            "showAllTab": False, "folders": folders}


def collections():
    folders = []
    for slug, title, shows in GENRES + NEW_GENRES:
        tabs = [source(ADDON, "movie", f"{slug}-movies")]
        if shows:
            tabs.append(source(ADDON, "series", f"{slug}-shows"))
        if slug in {genre[0] for genre in GENRES}:
            tabs.append(source(ADDON, "movie", f"popular-{slug}"))
        folders.append(folder(slug, title, tabs))
    return [collection("browse", "Browse by Genre", folders)]


def publish_json(outputs):
    """Stage every write before replacing any file, and roll back on write errors."""
    with ExitStack() as cleanup:
        pending = []
        for path, value in outputs.items():
            content = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
            previous = path.read_bytes() if path.exists() else None
            if previous == content:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            # Sibling files inherit the destination directory's permissions on Windows.
            stage = path.with_name(f".screenroom-{uuid4().hex}")
            cleanup.callback(stage.unlink, missing_ok=True)
            stage.write_bytes(content)
            backup = None
            if previous is not None:
                backup = stage.with_suffix(".bak")
                cleanup.callback(backup.unlink, missing_ok=True)
                backup.write_bytes(previous)
            pending.append((path, stage, backup))
        replaced = []
        try:
            for path, stage, backup in pending:
                os.replace(stage, path)
                replaced.append((path, backup))
        except OSError:
            for path, backup in reversed(replaced):
                if backup is None:
                    path.unlink()
                else:
                    os.replace(backup, path)
            raise
    return {path for path, _, _ in pending}


def catalog_specs():
    public = {slug for slug, _, _ in HOME + FRESH[:1] + CHARTS + [THEATERS]}
    catalogs = (HOME + FRESH + FOLDER_TABS + [(s, n, k) for s, n, k, _ in POPULAR]
                + [STREAMING] + CHARTS + NEW_FOLDER_TABS + [THEATERS])
    return [{"id": slug, "name": title, "type": kind, "extra": [],
             **({} if slug in public else {"showInHome": False})}
            for slug, title, kind in catalogs]


def catalog_path(kind, slug):
    return DOCS / "catalog" / kind / f"{slug}.json"


def preview(imdb_id, title, kind, year):
    return {"id": imdb_id, "type": kind, "name": title, "poster": poster(imdb_id),
            "posterShape": "poster", "releaseInfo": str(year)}


def main():
    url = urlsplit(BASE)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.query or url.fragment or BASE.endswith("/")):
        raise SystemExit("BASE must be a public HTTPS directory URL with no trailing slash.")
    manifest = {
        "id": ADDON, "version": "3.3.0", "name": "Screenroom",
        "description": "Hand-picked movie and TV catalogs, checked home releases and daily U.S. service charts.",
        "resources": ["catalog"], "types": ["movie", "series", STREAMING[2]],
        "catalogs": catalog_specs(),
    }
    outputs = curated_catalogs(datetime.now(timezone.utc).date())
    outputs[DOCS / "manifest.json"] = manifest
    outputs[DOCS / "nuvio-collections.json"] = collections()
    publish_json(outputs)
    print(f"Built {len(HOME) + len(FOLDER_TABS) + len(NEW_FOLDER_TABS)} curated catalogs and one collection.")


if __name__ == "__main__":
    main()
