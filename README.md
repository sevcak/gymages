# gymages: exercise line art from photos

<p align="center">
  <img src="docs/img/blender-stages.png" alt="The MPFB athlete in Blender: rigged in rest pose, posed with a barbell and shaded, and the resulting white Line Art SVG" width="100%">
</p>
<p align="center"><sub>Blender's side of the pipeline, rendered by the repo's own scripts on a hand-set deadlift pose (no photo involved).</sub></p>

Original line-art illustrations of 81 gym exercises (a faceless, muscular athlete drawn as white tapered
lines), made by an LLM coding agent driving Blender: photo → 3D pose (SAM 3D Body) → rigged character →
equipment → Line Art SVG → human review rounds.

**This repo contains the tool only: no reference images and no generated illustrations** (the README
images in `docs/img/` come from a hand-set pose, not from any photo). You bring
your own reference photos or drawings and generate the art yourself (see "Reference images and
licensing" below). Finished art is written to `final/svg/` and `final/png/`, which are gitignored.

## The problem

Our macro and exercise tracking app needs a picture for every exercise: about 80 of them, in one
consistent style (a faceless, muscular athlete drawn as white tapered line art). Drawing them by hand
takes too long, and the GIFs of the exercise dataset we use for names and instructions are
copyrighted, so we can't trace them. We wanted original art that we could regenerate whenever the style
changes.

## The pipeline

![gymages pipeline: reference photo, 3D pose (tools/comfy/client.py), retarget (tools/blender/mhr_retarget.py), equipment and Line Art (tools/photo_render.py, tools/blender/audit.py), review rounds (tools/review_round.py)](docs/img/pipeline.svg)

1. **Reference photo.** Each exercise is mapped to a start and end photo from the openly licensed
   free-exercise-db (`refs/photos/mapping.json`). The mapping also says which body part rests on
   something level (feet, thighs, back...), which tells the pipeline which way is "up", because the
   photos' camera angles vary.
2. **3D pose from the photo.** ComfyUI runs SAM 3D Body, which fits a skinned 3D skeleton to the person
   in the photo (`tools/comfy/client.py`).
3. **Retarget to our character.** The pose is copied bone by bone onto a rigged MPFB athlete in Blender
   (`tools/blender/mhr_retarget.py`), and the script writes numbers for each pose: per-segment error
   against the photo, and knee and elbow flexion.
4. **Equipment and render.** Barbells, benches, cables and machines are built around the posed body,
   hands are closed around the bar, and Blender's Line Art turns the scene into an SVG
   (`tools/photo_render.py`). An automatic audit (`tools/blender/audit.py`) flags missing, floating or
   clipping parts before anyone looks.
5. **Review rounds.** `tools/review_round.py` generates an HTML page showing the photo, the previous
   render and the new one, with separate pose and equipment ratings and a note field. We rate in the
   browser and export the notes; the next round re-renders only what isn't approved yet.
   `--finalize` copies approved art to `final/`.

### Annotating muscle lines

Contours alone don't make an athlete, so the muscle lines are annotated on the 3D model itself. In
Blender's Gymages tab you either mark mesh edges or draw curves straight on the body (strokes snap to
the surface and are mirrored left/right). Each annotation becomes part of the Line Art, and a live
preview of six camera views redraws about a quarter of a second after every change.

<p align="center">
  <img src="docs/img/annotate-live-preview.gif" alt="Drawing muscle-line curves on the athlete in Blender (left, orange strokes) while the live Line Art preview of six views updates (right)" width="100%">
</p>

*Left: curves (orange) being drawn on the chest and abs of the editable athlete (a replay of the
project's saved `groove_curves.json`); green are marked edges.
Right: the live preview, which draws the same processed strokes as the final SVG export. See
[Edge-mark (muscle line) control](#edge-mark-muscle-line-control) for how to use it.*

The work was done with an LLM coding agent driving Blender through the Blender MCP. What we learned is
written into project skill files (`.claude/skills/`), so the next session starts from it.

## What failed, and how we fixed it

- **Hand-built poses broke anatomy.** The first poses were set by hand with IK targets. Knees bent
  backwards and joints twisted, and nudging a target only moved the error somewhere else. *Fix:* poses
  now come from real photos through SAM 3D Body, with only small, named and measured corrections on top.
- **Judging line art by eye missed real errors.** Upside-down limbs and floating hands look fine as
  thin lines. *Fix:* poses are judged by numbers (joint angles, error against the photo) and by shaded
  renders; the human judges the final image, and the render audit catches technical problems.
- **Grips looked broken.** Curling each finger until it touched the bar gave mangled hands. *Fix:* one
  canonical closed fist with the bar running through it, checked in a render looking along the bar.
  Bad wrists are fixed through the arm pose, not the fingers.
- **Machines and bodies fought each other.** Thighs and backs have to really rest on seats and pads,
  and hands have to hold the handles. *Fix:* settle the body first, then build the machine around it,
  never the other way round.
- **Fixes that didn't show up.** The same note came back round after round because a change was too
  small to see from that camera. *Fix:* every fix is measured in a fast no-render diagnostic first
  (before and after numbers), and repeated notes trigger a bigger, target-driven change or a new source
  photo.
- **Fixes that broke approved images.** Shared code changes moved images we had already approved.
  *Fix:* changes are gated per exercise, and each round re-renders only the open items.
- **Slow renders.** Searching for a valid grip took 2 to 5 minutes per render. *Fix:* accepted grips are
  cached, so a re-render takes about 4 seconds.

## Results

- 81 exercise illustrations approved (they are not included in this repo, see above).
- 16 review rounds: the first approved 5 of 80, and each later round only re-rendered what was still open.
- The pipeline is reproducible on Windows, Linux and macOS (`bootstrap.py`), and a new exercise goes
  through the same steps: map a photo, run the batch, review.

## Reference images and licensing

- **You supply the references, and you are responsible for them.** `refs/photos/mapping.json` points each
  exercise at a start and end image: a free-exercise-db id, a `commons:` / `url:` link that is downloaded on
  demand, or your own file under `refs/photos/sources/` (gitignored). See
  `refs/photos/sources/ATTRIBUTION.md`. Check that you have the rights you need for each reference image,
  and for the illustrations you make from it, before you publish or sell them.
- Exercise names, equipment and instructions come from the MIT-licensed text data of
  [exercises-dataset](https://github.com/hasaneyldrm/exercises-dataset). Its GIFs and thumbnails
  (© Gym visual) must not be traced or used as pose references.
- The character is built with MPFB, whose output is CC0. SAM 3D Body (SAM License) and the MHR body
  model (Apache 2.0) are installed separately at run time and are not included.
- This repo's code is MIT-licensed (see `LICENSE`). Blender, MPFB, ComfyUI and SAM 3D Body keep their own
  licenses and are not included.

## Setup (Windows, Linux, macOS)

```bash
python bootstrap.py        # Windows: py bootstrap.py   (add --blender <path> if Blender isn't found)
```

This sets up `.venv`, Blender's MPFB and MCP add-ons, and `.mcp.json` for Claude Code. See `CLAUDE.md` for details.
Below, `$B` is your Blender executable and `.venv/bin/python` is `.venv\Scripts\python` on Windows.

## Blender pipeline (illustration style)

The 3D athlete is built with the MPFB add-on (its output is CC0). It is posed for each exercise, drawn with Blender's line-art modifier and exported as white tapered-stroke SVG.

```bash
B="$(python tools/blender_path.py)"   # or the path to blender(.exe)
"$B" -b --python tools/blender/build_human.py      # -> build/athlete.blend
"$B" -b --python tools/blender/prep_athlete.py     # faceless head, shorts, muscle-groove marks
"$B" -b --python tools/blender/render.py -- squat_standing   # -> assets/blender/squat_standing.svg
```

Poses live in `tools/blender/poses.py` and posing/equipment/export helpers in `tools/blender/kit.py`.

### Edge-mark (muscle line) control

- `tools/blender/edge_marks.json`, per region (torso, arms, legs, neck, hands):
  - `deg`: how sharp a fold must be to get a line. Lower means more lines; `null` turns the region off.
  - `min_chain`: line pieces shorter than this many edges are dropped.
- Manual edits work in Blender. Open `build/athlete_prepped.blend`, select Athlete, Edit Mode, edge select, then Edge menu → Mark / Clear Freestyle Edge. Then run `tools/blender/capture_edge_marks.py`, which writes `add` / `remove` into the JSON.
- Live preview: in Blender run `tools/blender/live_preview.py`. The left view is an editable copy of the athlete; the right view is the camera, with the final line art drawn on top and updated about 0.25 s after each mark change. Change the camera angle with `setup(yaw=..., pitch=...)`.
- Mirroring: with **Mirror L/R** on (sidebar N → Gymages tab), marking or clearing an edge does the same to its mirror on the other side. Pairs come from the symmetric rest mesh, so this works in any pose. **Symmetrize marks** copies existing one-sided marks across. **Capture marks to config** runs the capture script.
- Drawn curves, for smooth lines that don't follow the quads: press **Draw curves** in the Gymages tab and draw on the body; strokes snap to the surface. Each curve becomes a hidden strip just under the skin, bound to the rig. The line art draws where the strip crosses the skin, and those lines get the muscle-line style. With Mirror L/R on, curves are mirrored too, except curves on the centre line. To delete curves, use Grease Pencil's eraser, or its Edit Mode. **Capture marks + curves** saves the curves to `tools/blender/groove_curves.json`. Renders read that file directly, so no prep rerun is needed for curves.
- Rerun `prep_athlete.py` to bake settings and edits into the renders. Edge indices never change, so edits survive rebuilds of the body.
## Poses from photos (ComfyUI + SAM 3D Body)

Code-built poses (hand-placed IK targets) kept producing impossible joints, such as knees bent backwards. Poses now come from real photos:

1. `refs/photos/mapping.json` maps each exercise to a [free-exercise-db](https://github.com/yuhonas/free-exercise-db) entry, which has a start photo and an end photo. It also sets a `level` rule: which body part rests on something level (feet, thighs, back, ...). That decides "up", because the photos' camera angles vary.
2. `tools/comfy/client.py` drives ComfyUI (Desktop, `127.0.0.1:8188`). SAM 3D Body (core nodes, `models/detection/sam_3d_body_dinov3_int8_convrot.safetensors`) turns a photo into a skinned MHR skeleton (GLB) and a fit overlay.
3. `tools/blender/mhr_retarget.py` copies the pose onto the MPFB athlete. For each bone it applies the rotation away from rest, plus the rest-direction swing between the two rigs. `tools/blender/pose_from_mhr.py` writes numbers and shaded review renders.
4. `tools/photo_batch.py` runs everything, with caching. Its outputs are `build/review/<slug>.png` (photo | fit | athlete side | athlete 3/4) and `build/review/summary.json`.

```bash
.venv/bin/python tools/photo_batch.py                 # all exercises, or pass slugs: bench-press squat
.venv/bin/python tools/comfy/client.py pose my.png me  # any photo, e.g. your own phone shot
```

Judge poses from the numbers (`build/mhr/*.json`: per-segment error against the photo, knee/elbow flexion) and from the shaded renders, not from the line art.

## Earlier attempt

Before the photo pipeline, poses were set by hand with IK targets in Blender. That code is still in
`tools/blender/poses*.py` and `render.py` (output in `assets/blender/`), and it shows why the pipeline
moved to photo-based poses.
