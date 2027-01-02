"""Refresh Screenroom's mixed row from the daily US TOP X charts."""
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
import json
import re
from urllib.request import Request, urlopen

from build import STREAMING, catalog_path, preview, publish_json
from posters import add_ratings

TOP = "https://topx.stremio-italia.eu/catalog/{kind}/tx.us.{slug}.{kind}.json"
CINEMETA = "https://v3-cinemeta.strem.io"
SERVICES = {
    "Netflix": "netflix",
    "Prime Video": "amazon-prime",
    "HBO Max": "hbo-max",
    "Disney Plus": "disney",
    "Hulu": "hulu",
    "Apple TV": "apple-tv",
    "Paramount Plus": "paramount-plus",
    "Peacock": "peacock",
}
KINDS = ("movie", "series")
DEPTH = 5
MAX_TITLES = 30
MIN_TITLES = 20
EXCLUDED_GENRES = {"Reality-TV", "Talk-Show", "News", "Game-Show", "Reality", "Talk"}
EXCLUDED_IDS = {"tt0056758", "tt0088526"}


def fetch(url):
    headers = {"User-Agent": "Mozilla/5.0 (screenroom)", "Accept": "application/json"}
    with urlopen(Request(url, headers=headers), timeout=20) as response:
        data = json.load(response)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def read_chart(chart):
    service, kind = chart
    try:
        metas = fetch(TOP.format(slug=SERVICES[service], kind=kind))["metas"]
        if not isinstance(metas, list) or any(not isinstance(meta, dict) for meta in metas):
            raise ValueError("invalid chart")
        return [(rank, meta["id"]) for rank, meta in enumerate(metas[:10], 1)
                if re.fullmatch(r"tt\d+", str(meta.get("id")))]
    except (OSError, KeyError, ValueError) as exc:
        raise ValueError(f"{service} {kind} chart failed ({type(exc).__name__})") from exc


def read_details(title):
    imdb_id, kind = title
    try:
        meta = fetch(f"{CINEMETA}/meta/{kind}/{imdb_id}.json").get("meta")
    except (OSError, ValueError):
        return None
    if (isinstance(meta, dict) and meta.get("type") == kind
            and meta.get("name") and meta.get("poster")):
        return meta
    return None


def family(name):
    """Group sequels by the same title prefix as the Stremio row."""
    prefix = re.sub(r"^(the|a|an) ", "", name.lower().split(":")[0])
    words = re.sub(r"[^a-z0-9 ]", "", prefix).split()
    if len(words) > 2:
        return " ".join(words[:2])
    return " ".join(word for word in words if not word.isdigit())


def collect():
    charts = [(service, kind) for kind in KINDS for service in SERVICES]
    with ThreadPoolExecutor(max_workers=3) as pool:
        ranked = dict(zip(charts, pool.map(read_chart, charts)))
        titles = list(dict.fromkeys((imdb_id, kind) for (_, kind), entries in ranked.items()
                                    for _, imdb_id in entries))
        details = dict(zip(titles, pool.map(read_details, titles)))

    # Like the Stremio row, resolve metadata before taking five from each chart.
    # Carry each original rank through so missing metadata cannot change the annotation.
    known = {(service, kind): [(rank, imdb_id, details[imdb_id, kind])
                               for rank, imdb_id in entries if details[imdb_id, kind]]
             for (service, kind), entries in ranked.items()}
    chosen = {kind: [] for kind in KINDS}
    seen_ids, seen_families = set(), set()
    for index in range(DEPTH):
        for service, kind in charts:
            entries = known[service, kind]
            if index >= len(entries):
                continue
            rank, imdb_id, meta = entries[index]
            title_family = family(meta["name"])
            if (imdb_id in EXCLUDED_IDS or imdb_id in seen_ids or title_family in seen_families
                    or EXCLUDED_GENRES.intersection(meta.get("genres") or [])):
                continue
            seen_ids.add(imdb_id)
            seen_families.add(title_family)
            year = meta.get("releaseInfo") or meta.get("year") or ""
            entry = preview(imdb_id, meta["name"], kind, year)
            label = "movie" if kind == "movie" else "show"
            entry["description"] = f"Number {rank} {label} on {service} in the US."
            chosen[kind].append(entry)

    return [entry for pair in zip_longest(*(chosen[kind] for kind in KINDS))
            for entry in pair if entry is not None][:MAX_TITLES]


def main():
    slug, title, kind = STREAMING
    try:
        entries = collect()
        if len(entries) < MIN_TITLES:
            raise ValueError(f"only {len(entries)} eligible titles (need {MIN_TITLES})")
        output = {catalog_path(kind, slug): {"metas": entries}}
        add_ratings(output)
        changed = publish_json(output)
    except (OSError, ValueError) as exc:
        print(f"Streaming refresh failed, previous catalog preserved: {exc}")
        return 1
    print(f"{title}: {len(entries)} titles ({'updated' if changed else 'unchanged'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
