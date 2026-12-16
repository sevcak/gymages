"""Build the base athlete: MPFB human + rig, saved to build/athlete.blend.

Run headless:
  blender -b --factory-startup? (no: needs user extensions)  ->
  blender -b --python tools/blender/build_human.py
"""
import json
import pathlib
import sys

import bpy

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "build"
OUT.mkdir(exist_ok=True)

# MPFB lives under bl_ext.<repo>.mpfb; the repo depends on how it was installed
import importlib  # noqa: E402
import addon_utils  # noqa: E402
_MPFB = next((m.__name__ for m in addon_utils.modules() if m.__name__.endswith(".mpfb")), None)
if _MPFB is None:
    raise SystemExit("MPFB add-on not found: install MPFB 2 as a Blender extension (see SETUP.md)")
addon_utils.enable(_MPFB, default_set=True)
HumanService = importlib.import_module(_MPFB + ".services.humanservice").HumanService

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

import os
VARIANT = os.environ.get("ATHLETE", "")           # suffix for build files, e.g. "_lean"
WEIGHT = float(os.environ.get("ATHLETE_WEIGHT", "0.3"))
BOOST = float(os.environ.get("ATHLETE_BOOST", "1.0"))  # >1 extrapolates the max-muscle targets
macro = {
    "gender": 1.0, "age": 0.5, "muscle": 1.0, "weight": WEIGHT, "proportions": 1.0,
    "height": 0.6, "cupsize": 0.5, "firmness": 0.5,
    "race": {"asian": 0.33, "caucasian": 0.34, "african": 0.33},
}
body = HumanService.create_human(macro_detail_dict=macro, scale=0.1)
body.name = "Athlete"
if BOOST != 1.0:
    for kb in body.data.shape_keys.key_blocks:
        if "max$mu" in kb.name:
            kb.slider_max = 3.0
            kb.value = kb.value * BOOST
# Regional definition targets (MPFB data/targets/*): strength scaled by ATHLETE_DEFINE (0 = off)
DEFINE = float(os.environ.get("ATHLETE_DEFINE", "1.0"))
ARMS = float(os.environ.get("ATHLETE_ARMS", "1.0"))     # arm thickness (scale-depth/horiz targets)
DEFINITION = {
    "arms/l-upperarm-muscle-incr": 1.0, "arms/r-upperarm-muscle-incr": 1.0,
    "arms/l-lowerarm-muscle-incr": 1.0, "arms/r-lowerarm-muscle-incr": 1.0,
    "arms/l-upperarm-shoulder-muscle-incr": 1.0, "arms/r-upperarm-shoulder-muscle-incr": 1.0,
    # thick arms to match the torso (thin limbs on a big torso read as rubbery). MPFB's rest pose has the
    # arms sideways: depth/vert = thickness, horiz = length. Forearm slightly shorter.
    "arms/l-upperarm-scale-depth-incr": ARMS, "arms/r-upperarm-scale-depth-incr": ARMS,
    "arms/l-upperarm-scale-vert-incr": ARMS, "arms/r-upperarm-scale-vert-incr": ARMS,
    "arms/l-lowerarm-scale-depth-incr": ARMS, "arms/r-lowerarm-scale-depth-incr": ARMS,
    "arms/l-lowerarm-scale-vert-incr": ARMS, "arms/r-lowerarm-scale-vert-incr": ARMS,
    "arms/l-lowerarm-scale-horiz-decr": 0.3, "arms/r-lowerarm-scale-horiz-decr": 0.3,
    "legs/l-upperleg-muscle-incr": 1.0, "legs/r-upperleg-muscle-incr": 1.0,
    "legs/l-lowerleg-muscle-incr": 1.0, "legs/r-lowerleg-muscle-incr": 1.0,
    "legs/l-upperleg-fat-decr": 1.0, "legs/r-upperleg-fat-decr": 1.0,
    "legs/l-lowerleg-fat-decr": 1.0, "legs/r-lowerleg-fat-decr": 1.0,
    "torso/torso-muscle-pectoral-incr": 1.0, "torso/torso-muscle-dorsi-incr": 1.0,
    "torso/torso-vshape-incr": 0.6, "torso/measure-waist-circ-decr": 0.4,
    "stomach/stomach-tone-incr": 1.0,
}
if DEFINE > 0:
    TargetService = importlib.import_module(_MPFB + ".services.targetservice").TargetService
    LocationService = importlib.import_module(_MPFB + ".services.locationservice").LocationService
    tdir = pathlib.Path(LocationService.get_mpfb_data("targets"))
    for rel, w in DEFINITION.items():
        TargetService.load_target(body, str(tdir / f"{rel}.target.gz"), weight=w * DEFINE, name=rel.split("/")[-1])
if BOOST != 1.0 or DEFINE > 0:
    for kb in body.data.shape_keys.key_blocks:
        kb.slider_max = max(kb.slider_max, 3.0)
rig = HumanService.add_builtin_rig(body, "default")
rig.name = "AthleteRig"

bpy.ops.wm.save_as_mainfile(filepath=str(OUT / f"athlete{VARIANT}.blend"))
info = {
    "verts": len(body.data.vertices),
    "height": body.dimensions.z,
    "bones": [b.name for b in rig.data.bones],
}
(OUT / f"athlete{VARIANT}_info.json").write_text(json.dumps(info, indent=1))
print("OK", info["verts"], info["height"], len(info["bones"]))
