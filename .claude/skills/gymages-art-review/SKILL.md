---
name: gymages-art-review
description: Use when working on gymages photo-posed exercise art. Pipeline, review rounds, fixes.
---

# gymages: photo-posed exercise art, end to end

How the exercise illustrations in `final/` (generated locally, not committed) are made and approved, and how to change or add one the same way.
General posing/prop lessons are in the `blender-character-posing` skill; this one is the project's commands and conventions.

## How the owner works (follow this)

- **The human judges the images; the agent judges numbers.** Never call a pose good from a render, least of all from line art. Use vision only for technical checks: something missing, floating, clipping, cut off, blank, or a face hidden.
- **Poses come from real photos** (SAM 3D Body in ComfyUI), not from hand-built IK and never from text-to-image references. Only small, named, measurable corrections on top (flags below).
- **Work in review rounds.** Each round shows only the items not yet approved (`pose=ok gear=ok`), as photo | previous round | new, with the last note under each. Approved images must not change: gate every shared-code change per exercise.
- **Before re-rendering, measure every fix** in a no-render diagnostic build and report before -> after numbers. A fix the human calls a "bump" (repeated note) means the last change was invisible: find the number, make the change bigger and target-driven ("until the wrists are 27 cm toward the hips"), not a fixed nudge.
- **Fix only what the note says.** If a fix causes a new problem (arms now hide the face), report it with the cause and propose an option; don't silently change an approved aspect.
- **Small style requests stay small** ("a bit thinner" = one modest step).
- **When one exercise cycles for many rounds, offer a restart** (new source photo + fresh pose / drop corrections / a specific pose change / approve as is). Keep the old version restorable.
- **Licensing:** this repo is public and stores no reference images. Point `mapping.json` at a downloadable source (`id`, `fedb:`, `commons:`, `url:`) or a local file under `refs/photos/sources/` that stays uncommitted. Never trace the exercises-dataset GIFs (see CLAUDE.md).
- Stock sites (Pexels, Unsplash) show bot checks to automation browsers: don't bypass them, ask the human to download the photo into `refs/photos/inbox/` or paste it.

## Pipeline

| Step | Command | Output |
|---|---|---|
| Photo -> SAM 3D -> retarget | `.venv/bin/python tools/photo_batch.py <slug ...>` | `refs/photos/<slug>_{0,1}.jpg`, `build/poses/<slug>_*.glb`, `build/mhr/<slug>_*.json` + shaded views, `build/review/` pose sheets |
| Final line art + equipment | `PREV=round<N> .venv/bin/python tools/photo_render.py --jobs 6 <slug ...>` | `build/photo_art/<slug>_1.{svg,png}`, sheet `build/photo_art/review/<slug>.png`, log `build/photo_art/log/<slug>_1.log` |
| Numbers, no render (~30 s each) | `"$BLENDER" -b --python tools/blender/diag.py -- <slug ...>` | `DIAG <slug> {...}`: elbow/knee flex, wrist offsets, trunk angle, head vs bar, prop bboxes, plus every correction's own print (`HANDS_BACK`, `RACK`, `SQUATBAR`, `ELBOWLOOP` ...) |
| Review round | `.venv/bin/python tools/review_round.py refs/feedback/round<N>.txt` | archives open items to `build/photo_art/round<N>/`, re-renders them, writes `build/photo_art/review/index.html` |
| Publish | `.venv/bin/python tools/review_round.py --finalize` | `final/svg/<slug>.svg`, `final/png/<slug>.png` |

- ComfyUI with SAM 3D Body must run at `$COMFY_URL` (default `http://127.0.0.1:8188`); see the sam3d reference in `blender-character-posing`.
- `photo_render.py` skips slugs whose SVG exists: delete `build/photo_art/<slug>_1.*` to re-render (review_round does it).
- Only frame 1 (end of rep) is rendered. `PREV` names the folder used as the middle "previous" column.
- Grip solves are cached in `build/grip_cache.json`; `GRIP_CACHE=0` forces a fresh solve.

## The review loop

1. The owner opens `build/photo_art/review/index.html`, rates pose and gear (ok / fix / wrong + note), presses Export and pastes the text.
2. Save it verbatim as `refs/feedback/round<N>.txt` (commit it: it's the project history).
3. Plan: systemic fixes first, then one-offs. For each open item, find the measured cause (diag), change code or mapping flags, re-measure.
4. `tools/review_round.py refs/feedback/round<N>.txt`, then do a technical vision check of the new sheets (missing/floating/clipping/occlusion only).
5. Report per item: what changed, the before -> after number, and anything you could not measure or verify. Open the page for the owner.

## Where a fix goes

`refs/photos/mapping.json`, one entry per slug:
- Source: `id` (free-exercise-db id) or `files` (two images under `refs/photos/sources/`; the same file twice if only one photo), `level` (support rule: `stand`, `feet`, `thighs`, `back`, `front`, `plank`, `hang`, `hang_chest`, `lunge`, `balance_seat`, `supine_line`, `kneel`, ... see `mhr_retarget.py`), `pitch`, `load` (hand load for balance).
- Pose corrections (all in `poses_photo.build()`, each prints what it achieved):

| Flag | Effect |
|---|---|
| `blend: 0.75` | slerp start->end frame; use when the end photo over-does the movement (over-pulled rows, too-deep dip, arms stretched too high) |
| `sym: true` / `"high"` | mirror the arms (average, or copy the higher one) |
| `spread: 0.45` | share of upper-arm rotation given to `shoulder01` (cures "dislocated shoulder" skinning) |
| `hands_back: cm` | push-up: slide planted hands toward the hips (arm IK, baked) |
| `bend_knees: deg`, `feet_below_hips: m` | bend knees by degrees / until ankles are below hips + m |
| `max_elbow: deg`, `elbows: deg` | straighten to at most / set exact elbow flex (`elbows` rebuilds until the grip keeps it) |
| `bend_after_grip: deg` | dumbbell presses: bend elbows after gripping, dumbbells carried, wrists straight, handles level |
| `press_vertical`, `press_forward: deg`, `press_out: deg` | overhead press arms: frontal plane, tilt forward, angle out from the trunk |
| `arms_forward: deg`, `shoulders_forward: cm`, `shoulders_down: cm` | swing arms / move shoulder joints via clavicles |
| `curl: deg`, `flat_trunk`, `roll_upright`, `untwist`, `straight_body`, `relevel` | trunk fixes |
| `neutral_head`, `head_level` + `chin_up: deg`, `head_down` | head |
| `fly_open`, `hands_to_head`, `legs_down`, `feet_to_floor`, `close_fingers: f`, `forearm_twist: f` | exercise-specific helpers |

- Equipment and camera live in `tools/blender/poses_photo.py`: `BUILD` (slug -> builder), `SUPPORT` (what the body rests on and its height), `HEAD_ON_PAD`, `TILT`, `PALMS_FLAT`, `FEET_FLAT`, `LIFT`, `CAM` (yaw 0 = front, +90 = his left; pitch up), `FRONT_GRIP`.
- Line weights: body 2.2 px, equipment 1.7 px. Machines are built around measured skin and joints; pads sink ~12 mm.
- New correction = new small function with a measured target, a printed result line, and a mapping flag so only that exercise is affected.

## Changing an exercise's source photo

1. Show the owner a candidate sheet first (free-exercise-db, Everkinetic drawings, Wikimedia Commons, or their own photos), labelled with what the final scene will be.
2. Save the old mapping entry to a side JSON; move `refs/photos/<slug>_*`, `build/poses/<slug>_*`, `build/mhr/<slug>_*` and `build/refs/photo_<slug>_*` to a backup dir.
3. Write the new entry with base fields only, run `photo_batch.py <slug>`, and **check the new `build/mhr/<slug>_1.json` differs from the old one** (flexion, `level_deg`). Identical numbers mean a cached fit was reused.

## Delivering to Figma

The maintainers' Figma file (key not published; ask them or use your own); page "Photo poses" holds the 81 finals (page "Exercises" is older work, leave it). Needs Figma's remote MCP server `https://mcp.figma.com/mcp` (OAuth; `bootstrap.py` adds it to `.mcp.json`).
1. `use_figma` to create or clear a page; `upload_assets(fileKey, currentPageId, count<=60)` returns single-use URLs.
2. POST each SVG as multipart field `file` with filename `<slug>.svg` (filename = layer name); repeat for the rest.
3. `use_figma` to sort and grid the frames. **The art is white line art**: give the frames a dark fill (#17171A) or it's invisible.
4. Verify with `get_screenshot` on the page.

## Pitfalls that cost rounds

- A correction can be undone by a later step (grip IK, levelling, placement). Measure the finished scene (diag), not right after the correction.
- Bake IK (copy matrices, drop constraints) before the body is moved, or hands stay pinned in the air.
- Props seen end-on vanish from the side camera; turn the prop or the camera.
- Bars "on the shoulders": place them after the arms are final and slide onto the skin to a ~2 mm gap; for front rack count only delt skin, not the forearms.
- The grip slides a hand to wherever the arm can reach: pre-aim the arm near its own grip point, or both hands end up in the middle.
- ComfyUI caches by image filename: `tools/comfy/client.py` uploads under a content-hashed name; don't revert that.
- Browsers cache sheet PNGs: the page uses `?r=<timestamp>`; regenerate it if the owner "sees the same thing".
