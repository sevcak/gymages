---
name: blender-character-posing
description: Use when posing a Blender rig. Photo poses, props, verify.
---

# Posing rigged characters in Blender (scripted, verifiable)

For scripted posing of a humanoid rig: exercise illustrations, reference poses, line-art renders. The rig is driven by Python (`blender -b --python script.py -- args`), IK constraints and bone rotations.

## Standing rules

- **Never judge a pose by looking at a render yourself, least of all line art.** Vision on line art misses upside-down limbs, backward-bent knees and floating contacts. Judge with numbers (below), and give the user a **shaded side-view render** to look at. Don't call a pose "fine" from a thumbnail.
- **When the user says a pose looks wrong, believe them and measure.** Find the number that proves it before changing code.
- **Don't fix a pose by flipping the IK pole or nudging a target until it looks different.** If the target is anatomically impossible, IK just moves the error elsewhere (a twisted leg turns into a lifted thigh). Fix the target.
- **If hand-built IK poses fail repeatedly, switch to poses from real photos** (SAM 3D Body -> retarget). Don't use text-to-image references as the source: they are anatomically and mechanically poor, and the user rejects them.
- **The user judges the final image, equipment included.** A pose-only review isn't enough, because the machine is half the problem. Deliver photo | final line art sheets with separate pose and equipment ratings, and work through their exported feedback in rounds (systemic fixes first, then one-offs).
- **Feedback repeated across rounds means the previous fix didn't reach the image.** Before re-applying it, zoom the actual render (is the feature visible from this camera?) and read the log numbers (did the parameter change anything?). Tell the user plainly what was wrong last time.
- **Each round, re-render and show only the items not yet approved;** gate shared-code changes per exercise so approved images don't change. Before re-rendering, measure every fix in a no-render diagnostic build and report before -> after numbers to the user.
- **Style tweaks are small and incremental** ("a little thinner", "a bit lower"): change one number by a modest step, render one sample, and let the user ask for more rather than overshooting.
- **Fix only what the note names; side effects get reported, not silently fixed by changing the pose.** If a requested fix causes a new problem (arms now hide the face), report it with the measured cause and propose the pose change (e.g. more upright trunk) instead of altering an approved aspect unasked. After each fix, check the render for new occlusions or clipping it caused.
- **When a source photo is the problem (odd machine, unrecognisable frame), find a replacement source and show the user a candidate sheet before switching;** don't keep patching code around a bad source. Label each candidate with what the final scene will be ("dumbbell pose -> cable column, low pulley"), not just the source name: a candidate showing a different implement looks like the wrong exercise to the user.
- **When one exercise keeps cycling (each fix draws a new complaint over many rounds), offer a restart instead of another patch:** ask with choices (new source photo + fresh pose / drop the corrections and restart from the current photo / keep and make a specific pose change / approve as is). On restart, all per-exercise corrections are dropped, and if the new source is a different variant (e.g. clean grip instead of crossed arms) tell the user, and that the old version is kept and can be restored.
- **Check each reference source's license before committing it.** Pose extraction from openly shared photos is fine, but the photos themselves are only committed when their license allows redistribution (with attribution); otherwise keep them local or download them on demand.

## Procedure

1. **Specify poses as joint angles and contacts, not free endpoint points.** For example: thigh tilt below horizontal; knee flexion ≥ 0; the shin direction follows from thigh + flexion; the ankle target = knee + shin direction × shin length × ~0.999. Free endpoint targets often imply hyperextension. Example: "thigh horizontal, shin 18° above horizontal" is a knee bent 18° backward.
2. **Place the IK pole on the side the joint really points to:** kneecap side for knees (above and forward of a seated knee), the back of the arm for elbows. Put it about 1 m away, perpendicular to the limb, so it can't swap sides.
3. **Solve contacts from measurements, not guesses.** Lower the hips onto supports until the skin sinks a set depth into the padding (~10–12 mm). For limbs resting on a surface (thighs on a seat), search the segment tilt until the far end of the underside sinks as deep as the near end.
4. **Build props around the posed body.** Machine pivots go at the joint, pads at the measured skin.
5. **Measure** (signed flexion, reach, segment elevation, contact gaps; recipe in `references/pose-metrics.md`) and fail the pose on:
   - any flexion < 0 (bent the wrong way)
   - reach or segment stretch > ~1.0 (IK stretch)
   - contact gaps ≫ 0 where the body should rest, or ≪ −25 mm where it would sink through
   - segment angles outside the exercise's intended range
6. **Render shaded for review:** Workbench, studio light, object colours, a side camera. Put the PNG next to the metrics JSON and show both to the user. Render final line art only after the numbers pass.
7. **Add each check to the project's audit** so it can't regress. An audit that only checks grips and penetration will pass an upside-down leg.

## When scripted posing keeps failing

Get the pose from a real photo or an open side-view drawing instead: ComfyUI SAM 3D Body -> GLB -> retarget -> level by the support. See `references/pose-from-image-sam3d.md` (ComfyUI API, MHR joint map, retarget math, levelling rules, reference sources incl. Everkinetic drawings and Commons). Then build the equipment around the posed body and render the final art: `references/props-around-posed-body.md` (scene order, pose tools like start/end blend and shoulder spreading, contact measuring, props by kind, the user's checklist, equipment line weight, batch + feedback rounds).

## Pitfalls

- **Nearly straight limbs** (reach ≥ ~0.97) let the pole decide almost everything. A tiny pole error then rotates the limb 180° about its own length. Keep a few degrees of real flexion or pin the bend direction explicitly.
- **Settling the hips moves the root but not the pinned IK targets.** Re-pin the limb targets after every settle, and loop settle → re-pin until both are stable.
- **Mesh-height checks need bone groups.** Filter skin vertices by bone vertex group (weight > 0.5) before taking the lowest point per slice. Otherwise the buttocks or the other leg get counted.
- **Measure the final state, after every later pipeline step.** A correction printed as achieved can be undone by a later step: grip IK, levelling or placement. Take each verification number at the end of the build (the diagnostic build prints the finished scene), never right after the correction itself.
- **Long headless Blender runs** can go over the foreground terminal limit. Run them in the background with notify, and don't start a second copy.
- **Never smooth thin parts (toes, fingers) with a strong SMOOTH modifier:** many iterations collapse them into claw-like points. Keep them out of the smoothing vertex group. Verify any replacement modifier's effect numerically (vertex displacement) before keeping it.
- **Every live modifier runs on each depsgraph update, and grip/IK solvers make thousands.** A 120-iteration SMOOTH made each update ~9x slower. Profile with cProfile (count `view_layer.update` calls) and switch smoothing modifiers off during solves they can't affect.
- **Keep batch steps as plain script files** (`tools/*.py`), not inline `python -c` / heredocs: agent harnesses often need approval for inline code, which stalls unattended runs.
- **Project specifics** (gymages commands, review rounds, correction flags, Figma delivery) are in the `gymages-art-review` skill next to this one.
