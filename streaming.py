"""Refresh the two Home charts from the daily U.S. TOP X service rankings.

The weighted ranks, Cinemeta interest multiplier and franchise grouping
follow now-in-4k's streaming generator.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from math import isfinite, log1p
import json
import re
from urllib.request import Request, urlopen

from build import CHARTS, THEATERS, catalog_path, preview, publish_json
from posters import add_ratings
from refresh import ADULT_TEXT, EXCLUDED, aired_episode, movie_evidence, release_date

TOP = "https://topx.stremio-italia.eu/catalog/{kind}/tx.us.{slug}.{kind}.json"
CINEMETA = "https://v3-cinemeta.strem.io"
SERVICES = {
    "Netflix": ("netflix", 1),
    "Prime Video": ("amazon-prime", .8),
    "HBO Max": ("hbo-max", .55),
    "Disney Plus": ("disney", .6),
    "Hulu": ("hulu", .55),
    "Apple TV": ("apple-tv", .3),
    "Paramount Plus": ("paramount-plus", .45),
    "Peacock": ("peacock", .4),
}
LENGTH = 20
MIN_TITLES = LENGTH // 2
KNOWN = .3
EXCLUDED_GENRES = {"Reality-TV", "Talk-Show", "News", "Game-Show", "Reality", "Talk"}


def fetch(url):
    headers = {"User-Agent": "Mozilla/5.0 (screenroom)", "Accept": "application/json"}
    with urlopen(Request(url, headers=headers), timeout=20) as response:
        data = json.load(response)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def read_chart(service, kind):
    slug, _ = SERVICES[service]
    try:
        metas = fetch(TOP.format(slug=slug, kind=kind))["metas"]
        if not isinstance(metas, list) or not metas or any(not isinstance(m, dict) for m in metas):
            raise ValueError("invalid or empty chart")
        # Keep original ranks and count each IMDb ID once per service.
        ranks = {}
        for rank, meta in enumerate(metas[:10], 1):
            imdb = meta.get("id")
            if re.fullmatch(r"tt\d{7,}", str(imdb)):
                ranks.setdefault(imdb, rank)
        if not ranks:
            raise ValueError("no IMDb matches")
        return ranks
    except (OSError, KeyError, ValueError) as exc:
        raise ValueError(f"{service} {kind} chart failed: {exc}") from exc


def read_details(imdb, kind):
    try:
        meta = fetch(f"{CINEMETA}/meta/{kind}/{imdb}.json").get("meta")
    except (OSError, ValueError):
        return None
    if (isinstance(meta, dict) and meta.get("id") == imdb and meta.get("type") == kind
            and meta.get("name") and (meta.get("poster") or "").startswith("https://")):
        return meta
    return None


def family(name):
    prefix = re.sub(r"^(the|a|an) ", "", name.lower().split(":")[0])
    words = re.sub(r"[^a-z0-9 ]", "", prefix).split()
    if words and words[0] == 'shrek':
        return 'shrek'
    if len(words) > 2:
        return " ".join(words[:2])
    return " ".join(word for word in words if not word.isdigit())


def in_theaters():
    path = catalog_path(THEATERS[2], THEATERS[0])
    return {m["id"] for m in json.loads(path.read_text(encoding="utf-8"))["metas"]} if path.exists() else set()


def eligible(meta, kind, today, evidence, cinema):
    if meta is None:
        return False
    genres = set(meta.get("genres") or meta.get("genre") or [])
    if (meta["id"] in EXCLUDED or meta.get("adult") or meta.get("isAdult")
            or EXCLUDED_GENRES & genres
            or ADULT_TEXT.search(f"{meta['name']} {meta.get('description') or ''}")):
        return False
    released = release_date(meta.get("released"))
    if not released or released > today:
        return False
    if kind == "series":
        return aired_episode(meta, today)

    checked = evidence.get(meta["id"], {})
    if checked:
        available = release_date(checked.get("availableBy"))
        return bool(available and available <= today and checked.get("offer")
                    and str(checked.get("source", "")).startswith("https://")
                    and checked.get("title", "").casefold() == meta["name"].casefold())
    # These charts only rank what each service streams, so a place on one means
    # the movie is out at home. The theaters check catches a mismatched ID.
    return meta["id"] not in cinema


def collect(kind, today, evidence):
    points, best = {}, {}
    cinema = in_theaters()
    with ThreadPoolExecutor(max_workers=3) as pool:
        charts = pool.map(lambda service: read_chart(service, kind), SERVICES)
        for service, ranks in zip(SERVICES, charts):
            _, size = SERVICES[service]
            for imdb, rank in ranks.items():
                points[imdb] = points.get(imdb, 0) + size * (11 - rank) / 10
                if imdb not in best or rank < best[imdb][0]:
                    best[imdb] = rank, service
        details = dict(zip(points, pool.map(lambda imdb: read_details(imdb, kind), points)))

    ranked = []
    for imdb, meta in details.items():
        if not eligible(meta, kind, today, evidence, cinema):
            continue
        year = re.match(r"\d{4}", str(meta.get("releaseInfo") or meta.get("year") or ""))
        try:
            fame = float(meta.get("popularity") or 0)
        except (TypeError, ValueError):
            continue
        if not year or not isfinite(fame) or fame < KNOWN:
            continue
        ranked.append((points[imdb] * (1 + log1p(fame)), imdb, year[0]))

    row, seen = [], set()
    for _, imdb, year in sorted(ranked, key=lambda item: (-item[0], item[1])):
        meta = details[imdb]
        group = family(meta["name"])
        if group in seen:
            continue
        seen.add(group)
        rank, service = best[imdb]
        entry = preview(imdb, meta["name"], kind, year)
        label = "movie" if kind == "movie" else "show"
        entry["description"] = (
            f"Number {rank} {label} on {service} in the U.S.\n\n"
            f"{meta.get('description') or ''}"
        ).strip()
        row.append(entry)
    return row[:LENGTH]


def main():
    today = datetime.now(timezone.utc).date()
    failed = False
    for slug, title, kind in CHARTS:
        try:
            entries = collect(kind, today, movie_evidence() if kind == "movie" else {})
            if len(entries) < MIN_TITLES:
                raise ValueError(f"only {len(entries)} eligible titles (need {MIN_TITLES})")
            output = {catalog_path(kind, slug): {"metas": entries}}
            add_ratings(output)
            changed = publish_json(output)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            print(f"{title} refresh failed, previous catalog preserved: {exc}")
            failed = True
            continue
        print(f"{title}: {len(entries)} titles ({'updated' if changed else 'unchanged'})")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
