# Screenroom

Hand-picked movie and TV rows for Nuvio, with covers for browsing by genre. Lists of titles only, no video.

- [Screenroom addon](https://nexxus22.github.io/screenroom/manifest.json)
- [Browse by Genre collection](https://nexxus22.github.io/screenroom/nuvio-collections.json)

## Shared TV Home

In Nuvio, refresh Screenroom, import Browse by Genre and open **Reorder Home Catalogs**. Turn off **Follow Addons Order** and arrange Home in this order.

1. Continue Watching
2. Movies for Tonight
3. Shows Worth Starting
4. Popular Movies in America
5. Popular Shows in America
6. Short Episodes
7. Family Movies
8. New Movies to Watch
9. Now in Theaters
10. Browse by Genre

Continue Watching comes from Nuvio. The manifest leaves both legacy popularity rows and all genre catalogs off Home. It retains their IDs for existing links. The two new chart catalogs are appended to the manifest, so their order on the TV comes from the saved Home settings. Browse by Genre contains Action, Comedy, Thriller, Sci-Fi, Horror, Drama, Romance and Documentary.

## Generators

- `python build.py` builds the manifest, collection and curated catalogs. Bump the manifest version when adding catalogs or changing their visibility.
- `python refresh.py` rotates the weekly picks and refreshes New Movies to Watch from the existing checked U.S. home-release data. It also refreshes the legacy catalog feeds. A feed with an error retains its previous copy.
- `python streaming.py` refreshes the two U.S. chart rows independently. [TOP X](https://topx.stremio-italia.eu/) supplies the daily U.S. rankings for Netflix, Prime Video, HBO Max, Disney Plus, Hulu, Apple TV, Paramount Plus and Peacock. The rows use the best service ranks, approximate service weights and Cinemeta interest. A place on a service's own chart counts as being out at home, unless the movie is still in the theaters row or its checked home release is later. Actual access depends on the household's services. A failed or undersized chart keeps its previous copy.
- `python theaters.py` refreshes Now in Theaters, a listing of movies still in U.S. cinemas. Sequels name the earlier movies to watch first. The list comes from [now-in-4k](https://github.com/Nexxus22/now-in-4k) (release dates from Wikipedia, CC BY-SA). Hand-picked orders are in `watch-first.json`.
- `python render.py --covers-only` generates missing genre covers using the existing landscape style. It requires Pillow and Requests.

The Pages workflow refreshes the charts daily and runs the rotation and current-catalog refresh on Mondays, pushes to `main`, and manual runs on `main`. Both refresh commands reuse the [RatingPosterDB](https://ratingposterdb.com/) cache.
