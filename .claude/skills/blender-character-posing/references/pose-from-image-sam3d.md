# Pose from an image: ComfyUI SAM 3D Body -> Blender rig

Use when code-driven posing (IK targets) keeps producing wrong poses. A real human pose comes from a photo, so the joints bend the way people bend.

Pipeline: real photo or drawing (see Reference sources) -> SAM 3D Body (native ComfyUI nodes) -> skinned GLB (MHR armature) -> retarget onto the rig by world-delta rotations -> level by the support -> numbers + shaded review renders -> props + final line art (`references/props-around-posed-body.md`) -> the user rates.

## ComfyUI side
- The SAM 3D Body nodes ship in ComfyUI core: `SAM3DBody_Loader`, `SAM3DBody_Predict`, `SAM3DBody_Render`, `BuildPoseFile`, plus `SaveGLB`. Weights go in `models/detection/` (Comfy-Org/sam-3d-body on HF).
- Use the **int8_convrot** checkpoint. bf16 crashes with `run_hand_refinement=True` (dtype mismatch).
- Export **GLB body_mesh**, not BVH. The BVH writer garbles the rest skeleton, which breaks retargeting.
- In the API format, DynamicCombo inputs are flattened with dots: `"format": "glb", "format.mesh_style": "body_mesh", "format.mesh_style.bone_vis": "off", "format.mesh_style.shader": "default", "format.bone_smooth_window": 0`. Every nested input of the chosen option must be present. Read the schema from `/object_info`.
- `body_mesh` needs the `sam3d_body_model` input connected to `BuildPoseFile`.
- `SAM3DBody_Render` with `background` = the input image gives a fit overlay. Show it to the user, so a bad fit is caught before retargeting.
- Works on AMD ROCm (RX 9070 XT): about 3-10 s per image.
- **Upload each image under a content-hashed filename** (`<stem>_<sha1[:10]><ext>`). ComfyUI caches node results by their inputs, and the SAM 3D loader only sees the file NAME: re-uploading a new photo under the same name (even with overwrite=true) silently returns the old fit. After any source change, verify the new `build/mhr/<slug>_1.json` differs from the backed-up one (flexion numbers, level_deg) before rendering. Also delete the cached sheet photo `build/refs/photo_<slug>_*.png`.

## MHR skeleton in the GLB
- Bones are named `bone_000`..`bone_126`. Index = `pred_joint_coords` index: 0 = body_world, then MHR's 126 joints in order. Key ones: 1 root, 2/3/4/8 l_upleg/l_lowleg/l_foot/l_ball, 18/19/20/24 the same on the right, 34-37 c_spine0-3, 38-42 r_clavicle/r_uparm/r_lowarm/r_wrist_twist/r_wrist, 52 r_middle1, 74-78 the left arm, 88 l_middle1, 110 c_neck, 113 c_head, 126 c_head_null. `l_` = the person's left.
- The GLB edit bones are the bind pose: A-pose facing -Y with left = +X, the same as MPFB, so no axis swap. Read the posed frame with `frame_set(0)` and `matrix_world @ pose_bone.matrix`.

## Retarget (world-delta + rest swing)
For each mapped bone, parents first, starting from an all-identity pose:
`target_world_rot = D @ C @ rig_rest_world_rot`, where `D = mhr_pose_rot @ mhr_rest_rot^-1` and `C` = the swing from the rig's rest **joint-to-joint** direction to MHR's rest joint-to-joint direction.
- Compute `C` joint to joint (upperleg01 head -> lowerleg01 head), **not** from the bone's own head->tail: MPFB splits limbs into 01/02 twist bones and head->tail leaves 6-21° error.
- Unmapped bones (02 twist bones, pelvis.L/R, shoulder01, neck02/03, fingers) keep identity local.
- Then level (below), turn about Z so the pelvis faces -Y, and place vertically.

## Levelling rules (store one per exercise)
Photo cameras are tilted, so "up" comes from what the body rests on:
- `stand`: centre of mass (+ hand load) above mid-foot; `stand_one`: above the lower foot (one leg working). Then flatten soles.
- `lunge`: the line between the two balls of the feet horizontal, front sole as flat as that allows (balance or sole rules leave a split squat "on a slope").
- `balance_seat`: centre of mass above the buttocks (Russian twist, feet up); then put the seat at z=0.
- `supine_line`: body face up along the heels->neck line, + pitch (inverted row).
- `thighs` (seated), `back`/`front` (lying on a bench, + optional pitch for incline/decline), `plank`, `knees_hands`, `kneel` (shins flat: cable crunch), `sit_floor`, `shoulders_feet` (bridge), `hang` (wrists above pelvis), `hang_chest` (wrists above shoulders), `upright`, `none`.
- Before blaming the retarget for a lean, compare joint angles source vs rig relative to each rig's rest pose; the two rigs define the trunk line differently.

## Verify by numbers
- Per-segment direction error after a **best-fit global rotation** (Kabsch on unit segment directions). Expect limbs <= 1°, flexion equal to the source, trunk ~7°.
- Shaded review render: fit the Workbench lens to the posed bbox diagonal (`lens = 36 mm * dist / (diag * 1.15)`).
- The pose is only as good as the source. Sheet per exercise (photo | SAM overlay | rig side | rig 3/4) for the **user** to judge; use vision only for technical checks.

## Reference sources (in order of preference)
- **The user's own phone photos** (side view, start and end of the rep): best control; offer this when no open source shows a standard machine.
- **free-exercise-db** (github.com/yuhonas/free-exercise-db, Unlicense): 887 exercises, `exercises/<id>/0.jpg` and `1.jpg` via raw.githubusercontent.com. Read the `images` list in `dist/exercises.json` first: some entries have none and a blind download kills a batch. Frame 0/1 are not reliably start/end: pick per exercise the frame that makes the exercise recognisable (Romanian deadlift: the bar-low frame), and store it in the mapping. Several machine photos show unusual leverage machines the user rejects.
- **Everkinetic** (github.com/everkinetic/data, `exercises.json` + `dist/png/<name>-1.png/-2.png`): side-view start/end line drawings of standard machines (seated chest press = `machine-bench-press`, `seated-shoulder-press-machine`, `butterfly-machine`, `body-row`). SAM 3D Body fits these drawings as well as photos; flatten transparency onto white and add a border first.
- **Wikimedia Commons API** (`action=query&generator=search&gsrsearch=filetype:bitmap <q>&prop=imageinfo&iiurlwidth=640`, with a User-Agent): photo sequences (e.g. a side-view burpee series). It rate-limits quickly (429): batch queries, sleep between downloads, cache results to a file. Download with `urlopen(Request(url, headers={'User-Agent': ...}))` and write the bytes (`urlretrieve` sends no UA and gets 403), then check every file with `magick identify`: rate-limited responses leave truncated JPEGs that break the montage.
- Stock sites (Pexels, Unsplash): if a bot-check page appears, don't try to get past it. Check whether the automation browser is headless (user agent) before asking the user to click anything; if it is, ask the user to download the photo in their own browser into `refs/photos/inbox/` (or paste it in chat). One good side-view end-of-rep photo is enough when only the end frame is rendered: list it as both files.
- Never use text-to-image references (the user rejects them). Build a hand-checked slug->id map (fuzzy matching picks wrong exercises) and mark approximate matches.
- Keep the slug mapping source-agnostic: each entry is either a dataset id or `files` = two local images under `refs/photos/sources/` (flattened onto white and padded on import), so any new source (drawing, Commons, the user's own photo) plugs in without code changes. Swapping frames = listing the files in the other order.
- When a slug's source changes, move every cached artefact for it (`refs/photos/<slug>_*`, `build/poses/<slug>_*`, `build/mhr/<slug>_*`) into a backup dir and save the old mapping entry to a side JSON, then write the new entry with only the base fields (id, level, load, sym): the step caches are keyed by slug and silently reuse the old pose otherwise, and the backup lets the user switch back. Then `photo_batch.py <slugs>` (SAM 3D + retarget) and `photo_render.py` with `PREV=<last round>`; label the sheet 'new photo | old | new'.
- Batches: cache every step, wrap each item in try/except so one bad entry is logged and skipped.

## Licensing note
SAM 3D Body code and weights: SAM License (commercial use allowed; no military/weapons use; ship the license if you redistribute the weights). MHR body model: Apache 2.0. Neither restricts the rendered art. Reference sources vary (Everkinetic CC BY-SA 4.0, Commons per file, free-exercise-db Unlicense): only commit openly licensed sources, with attribution; keep the rest local.
