"""Minimal ComfyUI API client + the two workflows the pose pipeline uses.

    .venv/bin/python tools/comfy/client.py ref  <name> "<prompt>" [--seed N] [--w 1024 --h 1024] [--n 4]
    .venv/bin/python tools/comfy/client.py pose <image.png> [<name>]

ref  : text -> photo-like reference image (Flux 2 Klein 4B, distilled, 4 steps)
       -> build/refs/<name>_<seed>.png
pose : image -> SAM 3D Body -> skinned GLB (MHR armature, 127 bones) + a mesh overlay render
       -> build/poses/<name>.glb, build/poses/<name>_overlay.png

Only stdlib. Server: $COMFY_URL or http://127.0.0.1:8188.
"""
import json
import os
import pathlib
import random
import sys
import time
import urllib.parse
import urllib.request
import uuid

URL = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
ROOT = pathlib.Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ transport -----
def _req(path, data=None, headers=None):
    r = urllib.request.Request(URL + path, data=data, headers=headers or {})
    with urllib.request.urlopen(r, timeout=60) as f:
        return f.read()


def upload_image(path):
    """Upload under a name that includes the content hash: ComfyUI caches node results by their inputs,
    and the SAM 3D loader only sees the file NAME, so re-using a name returned the old fit."""
    import hashlib
    path = pathlib.Path(path)
    data = path.read_bytes()
    fname = f"{path.stem}_{hashlib.sha1(data).hexdigest()[:10]}{path.suffix}"
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{fname}\"\r\n"
            f"Content-Type: image/png\r\n\r\n").encode() + data + \
        f"\r\n--{b}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{b}--\r\n".encode()
    out = json.loads(_req("/upload/image", body, {"Content-Type": f"multipart/form-data; boundary={b}"}))
    return out["name"] if not out.get("subfolder") else f"{out['subfolder']}/{out['name']}"


def run(graph, timeout=900):
    """Queue an API-format graph, wait, return its history entry. Raises on node errors."""
    cid = uuid.uuid4().hex
    try:
        res = json.loads(_req("/prompt", json.dumps({"prompt": graph, "client_id": cid}).encode(),
                              {"Content-Type": "application/json"}))
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode()) from None
    pid = res["prompt_id"]
    t0 = time.time()
    while time.time() - t0 < timeout:
        h = json.loads(_req(f"/history/{pid}"))
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("status_str") == "error":
                msgs = [m for m in st.get("messages", []) if m[0] == "execution_error"]
                raise RuntimeError(json.dumps(msgs, indent=1)[:4000])
            if st.get("completed"):
                return h[pid]
        time.sleep(1.0)
    raise TimeoutError(pid)


def fetch(item, dest):
    q = urllib.parse.urlencode({"filename": item["filename"], "subfolder": item.get("subfolder", ""),
                                "type": item.get("type", "output")})
    dest = pathlib.Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(_req(f"/view?{q}"))
    return dest


def outputs(hist):
    """All file items of a finished prompt: {node_id: [items]} (images, 3d files, ...)."""
    out = {}
    for nid, o in hist.get("outputs", {}).items():
        for k, v in o.items():
            if isinstance(v, list) and v and isinstance(v[0], dict) and "filename" in v[0]:
                out.setdefault(nid, []).extend(v)
    return out


# ------------------------------------------------------------------ workflows -----
def ref_graph(prompt, seed, w=1024, h=1024, steps=4, prefix="gymages/ref"):
    return {
        "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": "flux-2-klein-4b-fp8.safetensors",
                                                         "weight_dtype": "default"}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_3_4b.safetensors", "type": "flux2",
                                                         "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": "flux2-vae.safetensors"}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["clip", 0]}},
        "neg": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["pos", 0]}},
        "guider": {"class_type": "CFGGuider", "inputs": {"model": ["unet", 0], "positive": ["pos", 0],
                                                         "negative": ["neg", 0], "cfg": 1.0}},
        "noise": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "sampler": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "sched": {"class_type": "Flux2Scheduler", "inputs": {"steps": steps, "width": w, "height": h}},
        "latent": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
        "sample": {"class_type": "SamplerCustomAdvanced", "inputs": {
            "noise": ["noise", 0], "guider": ["guider", 0], "sampler": ["sampler", 0],
            "sigmas": ["sched", 0], "latent_image": ["latent", 0]}},
        "decode": {"class_type": "VAEDecode", "inputs": {"samples": ["sample", 0], "vae": ["vae", 0]}},
        "save": {"class_type": "SaveImage", "inputs": {"images": ["decode", 0], "filename_prefix": prefix}},
    }


def pose_graph(image_name, prefix="gymages/pose", model="sam_3d_body_dinov3_int8_convrot.safetensors"):
    return {
        "img": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "m": {"class_type": "SAM3DBody_Loader", "inputs": {"model_file": model}},
        "pred": {"class_type": "SAM3DBody_Predict", "inputs": {
            "sam3d_body_model": ["m", 0], "image": ["img", 0], "run_hand_refinement": True,
            "fov": 0.0, "batch_size": 8}},
        "glb": {"class_type": "BuildPoseFile", "inputs": {
            "pose_data": ["pred", 0], "sam3d_body_model": ["m", 0],
            "format": "glb", "format.mesh_style": "body_mesh",
            "format.mesh_style.bone_vis": "off", "format.mesh_style.shader": "default",
            "format.bone_smooth_window": 0,
            "fps": 24.0, "camera_translation": "off", "track_index": 0}},
        "save": {"class_type": "SaveGLB", "inputs": {"mesh": ["glb", 0], "filename_prefix": prefix}},
        "render": {"class_type": "SAM3DBody_Render", "inputs": {
            "pose_data": ["pred", 0], "width": 0, "height": 0, "render_style": "mesh",
            "render_style.shader": "default", "render_style.opacity": 0.6,
            "render_style.person_palette_falloff": 0.6, "render_style.region": "full_body",
            "background": ["img", 0]}},
        "save_r": {"class_type": "SaveImage", "inputs": {"images": ["render", 0], "filename_prefix": prefix + "_overlay"}},
    }


# ------------------------------------------------------------------------ CLI -----
def _arg(args, flag, default, cast=str):
    if flag in args:
        i = args.index(flag)
        v = cast(args[i + 1])
        del args[i:i + 2]
        return v
    return default


def main(argv):
    cmd, args = argv[0], list(argv[1:])
    if cmd == "ref":
        seed = _arg(args, "--seed", None, int)
        w, h, n = _arg(args, "--w", 1024, int), _arg(args, "--h", 1024, int), _arg(args, "--n", 1, int)
        name, prompt = args[0], args[1]
        for i in range(n):
            s = (seed + i) if seed is not None else random.randrange(2 ** 31)
            hist = run(ref_graph(prompt, s, w, h, prefix=f"gymages/ref_{name}"))
            for items in outputs(hist).values():
                for it in items:
                    p = fetch(it, ROOT / "build" / "refs" / f"{name}_{s}.png")
                    print("REF", p)
    elif cmd == "pose":
        img = pathlib.Path(args[0])
        name = args[1] if len(args) > 1 else img.stem
        hist = run(pose_graph(upload_image(img), prefix=f"gymages/pose_{name}"))
        for nid, items in outputs(hist).items():
            for it in items:
                ext = pathlib.Path(it["filename"]).suffix
                dest = ROOT / "build" / "poses" / (f"{name}_overlay{ext}" if nid == "save_r" else f"{name}{ext}")
                print("POSE", fetch(it, dest))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
