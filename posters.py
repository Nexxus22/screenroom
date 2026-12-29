"""Use posters with rating scores on them where the free tier of RatingPosterDB has one.

https://ratingposterdb.com/ - titles it does not have keep their normal poster.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

URL = "https://api.ratingposterdb.com/t0-free-rpdb-rounded-blocks/imdb/poster-default/{}.jpg"
CACHE = Path(__file__).resolve().parent / "cache-posters.json"
RETRY_DAYS = 6


def has_poster(imdb_id):
    request = Request(URL.format(imdb_id), method="HEAD",
                      headers={"User-Agent": "Mozilla/5.0 (screenroom)"})
    try:
        with urlopen(request, timeout=20) as response:
            return (response.status == 200 and "ratingposterdb" in response.url
                    and response.headers.get("Content-Type", "").startswith("image/"))
    except HTTPError as exc:
        return False if exc.code == 404 else None
    except OSError:
        return None


def add_ratings(outputs):
    today = date.today()
    known = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    metas = [meta for value in outputs.values() for meta in value["metas"]]
    ids = list(dict.fromkeys(meta["id"] for meta in metas))
    ask = [i for i in ids if known.get(i) is not True and (
        i not in known or (today - date.fromisoformat(known[i])).days >= RETRY_DAYS)]
    with ThreadPoolExecutor(4) as pool:
        for imdb_id, found in zip(ask, pool.map(has_poster, ask)):
            if found is not None:
                known[imdb_id] = True if found else str(today)
    for meta in metas:
        if known.get(meta["id"]) is True:
            meta["poster"] = URL.format(meta["id"])
    CACHE.write_text(json.dumps(dict(sorted(known.items())), indent=0) + "\n", encoding="utf-8")
    print(f"Rating posters: {sum(known.get(i) is True for i in ids)} of {len(ids)} titles")
