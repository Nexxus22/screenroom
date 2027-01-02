"""Rotate Home picks and refresh the home-release and legacy catalogs."""
from datetime import date, datetime, timezone
import json
from math import log1p
import re
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from build import FRESH, POPULAR, ROOT, catalog_path, curated_catalogs, home_pool_ids, preview, publish_json
from posters import add_ratings

CINEMETA_URL = "https://v3-cinemeta.strem.io"
MIN_RESULTS = 12
MOVIE_MIN_RESULTS = 1
TARGET = 20
HOME_RELEASE_MAX_AGE = 365
PAGE_SIZE = 50
MAX_PAGES = 4
DELAY = 0.4
# Cinemeta has no reliable adult flag for all previews. Screen obvious terms
# and known exceptions in addition to honoring any adult flag it sends.
EXCLUDED = {
    "tt27543632",  # The Housemaid
    "tt35495073",  # Heated Rivalry
    "tt35298123",  # Teenage Sex and Death at Camp Miasma
    "tt14173636",  # The Invite
    "tt31038430",  # The Hunting Wives
}
ADULT_TEXT = re.compile(
    r"\b(?:adult film(?:s| star| industry)?|erotic\w*|porn\w*|"
    r"softcore|hardcore sex|explicit sex|sexploitation|sex comed(?:y|ies))\b", re.IGNORECASE,
)


def release_date(value):
    try:
        return date.fromisoformat((value or "")[:10])
    except (TypeError, ValueError):
        return None


def aired_episode(meta, today):
    for video in meta.get("videos") or []:
        aired = release_date(video.get("released") or video.get("firstAired"))
        if (aired and aired <= today and isinstance(video.get("season"), int)
                and video["season"] > 0):
            return True
    return False


def movie_evidence():
    return json.loads((ROOT / "home-releases.json").read_text(encoding="utf-8"))


def audience(meta):
    popularity = meta.get("popularities") or {}
    return (float(meta.get("imdbRating") or 0),
            float(popularity.get("trakt") or 0),
            float(popularity.get("moviedb") or 0))


def movie_score(meta):
    rating, trakt, discovery = audience(meta)
    return rating + 0.55 * log1p(trakt) + 0.25 * log1p(discovery)


def candidate(meta, kind, today, evidence=None):
    imdb_id = meta.get("id") or ""
    if (not re.fullmatch(r"tt\d{7,}", imdb_id) or imdb_id in EXCLUDED
            or meta.get("type") != kind or not meta.get("name")
            or not (meta.get("poster") or "").startswith("https://")):
        return None
    if (meta.get("adult") or meta.get("isAdult")
            or ADULT_TEXT.search(" ".join((meta["name"], meta.get("description") or "",
                                          " ".join(meta.get("genres") or []))))):
        return None
    released = release_date(meta.get("released"))
    year = re.match(r"\d{4}", str(meta.get("releaseInfo") or meta.get("year") or ""))
    if not released or not year:
        return None
    if released > today:
        return None
    try:
        rating, trakt, discovery = audience(meta)
    except (TypeError, ValueError):
        return None
    if kind == "movie":
        confirmed = release_date((evidence or {}).get("availableBy"))
        if (not confirmed or not 0 <= (today - confirmed).days <= HOME_RELEASE_MAX_AGE
                or not 0 <= (today - released).days <= HOME_RELEASE_MAX_AGE + 90
                or not 6.5 <= rating <= 10):
            return None
    elif not (7 <= rating <= 10 and trakt >= 120 and discovery >= 10
              and aired_episode(meta, today)):
        return None
    return preview(imdb_id, meta["name"], kind, int(year[0]))


def fetch_page(kind, offset):
    extra = f"/skip={offset}" if offset else ""
    entries = fetch(f"/catalog/{kind}/top{extra}.json")["metas"]
    if not isinstance(entries, list) or any(not isinstance(item, dict) for item in entries):
        raise ValueError(f"invalid {kind} Top page at offset {offset}")
    return entries


def fetch(path):
    request = Request(f"{CINEMETA_URL}{path}",
                      headers={"User-Agent": "Screenroom catalog refresh/3.0"})
    with urlopen(request, timeout=20) as response:
        result = json.load(response)
    time.sleep(DELAY)
    return result


def collect_movies(today, seen):
    selections = []
    for imdb_id, evidence in movie_evidence().items():
        available = release_date(evidence["availableBy"])
        if (imdb_id in seen or imdb_id in EXCLUDED or not available
                or not 0 <= (today - available).days <= HOME_RELEASE_MAX_AGE):
            continue
        if not evidence["offer"] or urlsplit(evidence["source"]).scheme != "https":
            raise ValueError(f"Missing home release source for {imdb_id}")
        meta = fetch(f"/meta/movie/{imdb_id}.json")["meta"]
        if meta["id"] != imdb_id or meta["name"].casefold() != evidence["title"].casefold():
            raise ValueError(f"Unexpected movie metadata for {imdb_id}")
        item = candidate(meta, "movie", today, evidence)
        if item:
            selections.append((movie_score(meta), item))
    selections.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    return [item for _, item in selections[:TARGET]]


def collect_series(today, seen):
    selections = []
    for offset in range(0, MAX_PAGES * PAGE_SIZE, PAGE_SIZE):
        entries = fetch_page("series", offset)
        for meta in entries:
            if meta.get("id") in seen:
                continue
            item = candidate(meta, "series", today)
            if item:
                selections.append(item)
                seen.add(item["id"])
                if len(selections) == TARGET:
                    return selections
        if not entries:
            break
    return selections


def collect_genre(genre, today):
    """Popular released movies in one genre, in Cinemeta's order."""
    selections = []
    seen = set()
    for meta in fetch(f"/catalog/movie/top/genre={genre}.json")["metas"]:
        imdb_id = meta.get("id") or ""
        released = release_date(meta.get("released"))
        year = re.match(r"\d{4}", str(meta.get("releaseInfo") or ""))
        text = " ".join((meta.get("name") or "", meta.get("description") or ""))
        try:
            rating = float(meta.get("imdbRating") or 0)
        except (TypeError, ValueError):
            continue
        if (re.fullmatch(r"tt\d{7,}", imdb_id) and imdb_id not in EXCLUDED
                and meta.get("type") == "movie" and imdb_id not in seen
                and meta.get("name") and year and released and released <= today
                and rating >= 6 and not ADULT_TEXT.search(text)):
            selections.append(preview(imdb_id, meta["name"], "movie", int(year[0])))
            seen.add(imdb_id)
    return selections


def main():
    today = datetime.now(timezone.utc).date()
    pending = curated_catalogs(today)
    seen = home_pool_ids()
    failed = False

    def queue(slug, kind, minimum, collect):
        nonlocal failed
        try:
            entries = collect()
            if len(entries) < minimum:
                raise ValueError(f"only {len(entries)} eligible titles")
            pending[catalog_path(kind, slug)] = {"metas": entries}
        except (OSError, KeyError, TypeError, ValueError) as exc:
            print(f"{slug} refresh failed, previous catalog preserved: {exc}")
            failed = True
            return []
        return entries

    (movie_slug, _, movie_kind), (show_slug, _, show_kind) = FRESH
    movies = queue(movie_slug, movie_kind, MOVIE_MIN_RESULTS, lambda: collect_movies(today, seen))
    queue(show_slug, show_kind, MIN_RESULTS,
          lambda: collect_series(today, seen | {item["id"] for item in movies}))
    for slug, _, kind, genre in POPULAR:
        queue(slug, kind, MIN_RESULTS, lambda: collect_genre(genre, today))

    try:
        add_ratings(pending)
        changed = publish_json(pending)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"Refresh failed, previous catalogs preserved: {exc}")
        return 1

    for path, contents in pending.items():
        print(f"{path.stem}: {len(contents['metas'])} titles "
              f"({'updated' if path in changed else 'unchanged'})")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
