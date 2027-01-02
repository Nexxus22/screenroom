# Screenroom

Hand-picked movie and TV rows for Nuvio, with covers for browsing by genre. Lists of titles only, no video.

- Addon: `https://nexxus22.github.io/screenroom/manifest.json`
- Collections to import: `https://nexxus22.github.io/screenroom/nuvio-collections.json`

`build.py` makes the rows from `picks.json`. `refresh.py` runs every Monday: it rotates the picks and updates the new
movies and popular shows. Movies count as new only once `home-releases.json` has a home release for them. Posters with
ratings on them come from the free tier of [RatingPosterDB](https://ratingposterdb.com/).

## Popular on Streaming

Screenroom 3.2.0 adds one mixed Home row from the daily US Top 10 charts for Netflix, Prime Video, HBO Max,
Disney Plus, Hulu, Apple TV, Paramount Plus and Peacock. [TOP X](https://topx.stremio-italia.eu/) supplies
the charts and Cinemeta supplies title metadata. The row uses the Stremio selection rules: up to five
positions per chart after matching metadata, duplicate titles and franchise repeats removed, and movies
and shows interleaved. It excludes reality, talk, news and game shows and two long-running daily soaps.
It uses the shared rating-poster cache and caps the row at 30.

Run `python streaming.py` from the repository root to refresh this row. If a chart request fails or fewer
than 20 eligible titles are available, the generator keeps the last successful catalog. GitHub Actions
runs the streaming refresh daily at 05:24 UTC and on pushes to `main` and manual runs on `main`.
The existing Home rotation and current-catalog refresh run on Mondays and on the existing push and
manual triggers.

In NuvioTV 1.1.1, an enabled installation picks up the new manifest on its next background refresh.
The row starts visible and appears at the end of Screenroom's rows with Follow Addons Order enabled.
With a custom Home order, Nuvio appends the row after the saved rows, among the other unsaved add-on rows.
