# Reference images

No reference images are stored in this repo. `refs/photos/mapping.json` points each exercise at its
start/end images, which `tools/photo_batch.py` downloads on demand into `refs/photos/` (gitignored):

- `id`, or `fedb:<id>/<n>.jpg`: free-exercise-db (https://github.com/yuhonas/free-exercise-db).
- `commons:<file>`: Wikimedia Commons (https://commons.wikimedia.org/wiki/File:<file>); see each file page
  for author and license.
- `url:<https://...>`: any other image, e.g. Everkinetic drawings (https://github.com/everkinetic/data,
  CC BY-SA 4.0).
- `sources/<file>`: a local image you supply in this folder (not committed). `front-squat`, `machine-row`
  and `standing-calf-raise` were made from photos that are not redistributed: put your own side-view
  photo at the listed path, or point the entry at another source.

Using your own photos works the same way: add them under `refs/photos/sources/` and list them in `files`.
