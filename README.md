# Screenroom

Hand-picked movie and TV rows for Nuvio, with covers for browsing by genre. Lists of titles only, no video.

- Addon: `https://nexxus22.github.io/screenroom/manifest.json`
- Collections to import: `https://nexxus22.github.io/screenroom/nuvio-collections.json`

`build.py` makes the rows from `picks.json`. `refresh.py` runs every Monday: it rotates the picks and updates the new
movies and popular shows. Movies count as new only once `home-releases.json` has a home release for them. Posters with
ratings on them come from the free tier of [RatingPosterDB](https://ratingposterdb.com/).
