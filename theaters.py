"""Now in Theaters: a listing of movies still in US cinemas, with what to watch before each sequel.

The list and the movie series data come from the now-in-4k addon, which builds them from Wikipedia and Wikidata.
"""
import json
import re

from build import ROOT, THEATERS, catalog_path, preview, publish_json
from posters import add_ratings
from streaming import fetch

LIST = "https://nexxus22.github.io/now-in-4k/catalog/movie/theaters.json"
SERIES = "https://raw.githubusercontent.com/Nexxus22/now-in-4k/main/series.json"
LENGTH = 20
MIN_TITLES = 5


def earlier_movies(imdb, series, chosen):
    """Earlier movies to watch, in order. Hand-picked lists in watch-first.json win."""
    if imdb in chosen:
        return chosen[imdb]
    for group in series:
        ids = [movie.split()[0] for movie in group["movies"]]
        if imdb in ids:
            return [re.sub(r"^tt\d+ | \d{4}$", "", movie) for movie in group["movies"][:ids.index(imdb)]]
    return []


def main():
    try:
        metas = fetch(LIST)["metas"]
        chosen = json.loads((ROOT / "watch-first.json").read_text(encoding="utf-8"))
        try:
            series = fetch(SERIES)["series"]
        except (OSError, KeyError, ValueError) as exc:
            print(f"Series list unavailable, using hand-picked lists only: {exc}")
            series = []
        row = []
        for meta in metas[:LENGTH]:
            entry = preview(meta["id"], meta["name"], "movie", meta.get("releaseInfo") or "")
            since, _, plot = (meta.get("description") or "").partition("\n")
            first = earlier_movies(meta["id"], series, chosen)
            lines = [since.replace("In theaters", "Only in theaters", 1)]
            if first:
                lines.append(f"Watch first: {', '.join(first)}.")
            entry["description"] = "\n".join(lines + [plot]).strip()
            row.append(entry)
        if len({entry["id"] for entry in row}) < MIN_TITLES or len({e["id"] for e in row}) != len(row):
            raise ValueError(f"unusable list of {len(row)} titles")
        slug, title, kind = THEATERS
        output = {catalog_path(kind, slug): {"metas": row}}
        add_ratings(output)
        changed = publish_json(output)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"Theaters refresh failed, previous catalog preserved: {exc}")
        return 1
    print(f"{title}: {len(row)} titles ({'updated' if changed else 'unchanged'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
