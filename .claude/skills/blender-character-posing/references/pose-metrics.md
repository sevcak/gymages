# Pose metrics recipe (bpy)

World conventions differ per project. Below: Z up, character faces -Y in rest pose, `joint(rig, bone)` = world head position of a pose bone.

## Signed joint flexion

Find the direction the joint can bend in the ROOT bone's rest frame. In an A/T rest pose facing -Y, knees flex toward +Y (back) and elbows flex toward -Y (front). Rotate that direction into the posed frame and use it as the sign:

```python
def rest_to_pose(rig, bone):
    pb = rig.pose.bones[bone]
    return (rig.matrix_world.to_3x3() @ pb.matrix.to_3x3()
            @ rig.data.bones[bone].matrix_local.to_3x3().inverted())

a, b, c = joint(rig, 'upperleg01.L'), joint(rig, 'lowerleg01.L'), joint(rig, 'foot.L')
u, v = b - a, c - b
ang = math.degrees(u.angle(v))                       # 0 = straight
flex_side = rest_to_pose(rig, 'upperleg01.L') @ Vector((0, 1, 0))
flex = ang if v.normalized().dot(flex_side) >= 0 else -ang   # negative = hyperextended / flipped
```

## Reach / stretch

- `reach = |end - root| / (rest upper length + rest lower length)`. 1.0 means fully straight.
- `seg_stretch = posed segment length / rest segment length`. Anything above ~1.005 means IK stretch is on, or bones are scaled.

Rest lengths come from `rig.data.bones[x].head_local` differences.

## Segment elevation

`atan2(d.z, |d.xy|)` for thigh and shin. Trunk lean = angle of (neck − root) from vertical.

## Contact gap against a horizontal support

Take the posed skin from the evaluated mesh with SUBSURF/MASK disabled. Keep vertices weighted > 0.5 to the segment's bone groups. Bin them by their projection along hip→knee, and report `(lowest z in bin − surface z)` in mm per bin. Expect all bins near −sink (e.g. −10 mm). A rising profile (8 → 139 mm) means the segment is tilted up off the support.

## Shaded review render

```python
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading
sh.light, sh.color_type = 'STUDIO', 'OBJECT'
sh.show_cavity = sh.show_object_outline = True
# body skin-coloured, props grey-blue via obj.color; side camera (yaw -90), 1024 px
```

Write `<pose>.json` (metrics) and `<pose>.png` side by side so the user can check both together.
