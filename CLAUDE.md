# gymages: notes for coding agents

Original anatomical line-art illustrations of gym exercises (white tapered contour plus muscle lines on dark,
generated into `final/`, which is not committed). Read `README.md` for the pipeline.

## Setup on a new machine (Windows, Linux, macOS)

Run `python bootstrap.py` once (on Windows `py bootstrap.py`; add `--blender <path>` if it can't find Blender). It:
- creates `.venv`;
- installs the Blender Lab MCP server into it;
- installs the MPFB 2 and Blender MCP add-ons into Blender if they're missing;
- writes a machine-specific `.mcp.json` (gitignored).

After that, start Blender (the MCP bridge starts on port 9876 by itself) and approve the `blender` MCP server in Claude Code.

`build/` is gitignored and must be generated, so on a fresh clone build the athlete first (bootstrap prints the exact commands):

```bash
export BLENDER=/path/to/blender                       # PowerShell: $env:BLENDER = "C:\...\blender.exe"
"$BLENDER" -b --python tools/blender/build_human.py   # PowerShell: & $env:BLENDER -b --python ...
"$BLENDER" -b --python tools/blender/prep_athlete.py
```

Scripts find Blender through `tools/blender_path.py`, in this order:
1. `$BLENDER`;
2. `blender` on PATH;
3. the usual Steam or blender.org install locations.

On Windows the venv Python is `.venv\Scripts\python`; on Linux and macOS it is `.venv/bin/python`.
`tools/*.sh` are bash helpers; on Windows run them from Git Bash. PNG previews need `rsvg-convert` and ImageMagick's `magick` on PATH.

For the Blender MCP: use it to inspect or edit the live scene, e.g. edge marks, `live_preview.py`, `capture_edge_marks.py`.
Do batch renders headless with `$BLENDER -b --python ...` instead.

## Skills (read these first)

The project's know-how lives in `.claude/skills/` (Claude Code loads them automatically; other agents: read the SKILL.md files):
- `gymages-art-review`: how the photo-posed art is made and reviewed: commands, review rounds, mapping correction flags,
  source swaps, Figma delivery, and how the maintainers want feedback handled.
- `blender-character-posing`: general lessons on posing a rig, SAM 3D Body retargeting, building equipment around the
  body and verifying by numbers (with `references/`).
Update them when you learn something new, so the next person gets it too.

## Hard rules

- **Licensing.** Only the MIT text data (names, equipment, instructions) of
  [exercises-dataset](https://github.com/hasaneyldrm/exercises-dataset) may be used. Its GIFs and thumbnails are © Gym visual.
  Never trace them or use them as pose references. Poses come from code, or from the free-exercise-db photos via the ComfyUI pipeline.
- **No images in git.** Reference images and generated art (`assets/blender/`, `final/`) stay local; the code and `mapping.json` are the source of truth.
  The only images in git are the README images in `docs/img/`, made from hand-set poses with no reference photo.
  Figma, if you use it, is only for review and polish.
- **Style.** Muscular, faceless athlete, usually in three-quarter view. There is no shorts mesh: the shorts are drawn as lines on the skin
  (`kit.GARMENT`): a waistband below the navel and hems above the knees, with nothing in between.
  `ATHLETE_SHORTS=1` brings the old mesh back.

## Rules for every render iteration

1. **Run the audit and fix every problem.** `render.py` runs `tools/blender/audit.py` automatically (set `AUDIT=0` to turn it off)
   and writes `assets/blender/_debug/<pose>_audit.json`. Fix every `AUDIT` line before you show a result.
   When a new kind of failure slips past the audit, add a rule for it to `audit.py`.
2. **Review the pose critically.** Passing the audit is not enough. Look at the full-size render and list the flaws for each part before you report:
   - arm and leg bends, including the direction of the bend;
   - knees tracking over the feet;
   - feet orientation: feet on the floor are levelled, any other foot keeps its natural angle to the shin (`body.foot_flex`);
   - thighs and back actually resting on seats and pads;
   - head and neck in line with the spine;
   - hands really holding the equipment;
   - equipment that reads as what it is, not a featureless box;
   - a camera angle that shows the movement rather than hiding it behind plates.
   Build machines around the settled body; never settle the body after placing the machine.
3. **Bar grips use one canonical closed fist, with the bar actually running through it.**
   - Don't use per-finger "curl until contact" hands. They look broken.
   - Fix bad wrist angles through the arm or elbow pose, not through the fingers.
   - Check every grip in a shaded render looking along the bar axis, with the plates hidden. Front views hide a bar that sits beside the fist.
   - Test contact against the posed skin, never against bone axes: the palm-side finger skin is 17-25 mm from the bone.
   - Palm skin is weighted to `metacarpal1-4.<side>`, not to `wrist`; include those groups in any hand-skin selection.
   - The heel/thenar skin follows the forearm partly, so check palm clearance after final placement.
4. Accepted grips are cached in `build/grip_cache.json` (about 4 s per render instead of 2-5 min). Set `GRIP_CACHE=0` to force a fresh search.
   A few px of run-to-run Line Art noise is normal and does not mean the cache is broken.

## Where things live

- Poses: `tools/blender/poses*.py`. Posing, equipment and export helpers: `kit.py`, `body.py`, `gear.py`, `machines.py`.
- Muscle-line control: `tools/blender/edge_marks.json` and `groove_curves.json` (see README, "Edge-mark control").
- Photo poses: `tools/photo_batch.py` (needs ComfyUI at `$COMFY_URL`, default `http://127.0.0.1:8188`, with SAM 3D Body).
  Final renders: `tools/photo_render.py` writes to `build/photo_art/`. Review rounds: `tools/review_round.py refs/feedback/round<N>.txt`;
  `tools/review_round.py --finalize` copies finished art to `final/svg` and `final/png`. Numbers without rendering: `tools/blender/diag.py`.
  Feedback history: `refs/feedback/round*.txt`.
