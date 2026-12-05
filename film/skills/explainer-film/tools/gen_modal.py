"""Generate an asset on a rented GPU on Modal and log it, as gen.py does for a Space.

    python gen_modal.py fetch <repo_id> [revision]            download a model into the Modal volume (CPU only)
    python gen_modal.py image <out_stem> <inputs.json>        text-to-image or image edit, any diffusers pipeline
    python gen_modal.py video <out_stem> <inputs.json>        image-to-video or text-to-video, any diffusers pipeline
    python gen_modal.py voice <out_stem> <inputs.json>        text-to-speech with Chatterbox, built-in voice

Use it when a Space is busy, gone, or too small for the shot. It costs GPU seconds on your Modal account, so read
"Cost" below first. Setup, once: `pip install modal` and `modal token new`.

Run it from the production folder. Outputs go to ./out/<out_stem>.<ext>, and one line per call is appended to
./assets_log.jsonl: date, backend, model repo and the exact commit used, GPU, every input and the file saved.

inputs.json for image and video:

    {"model": "<repo_id>", "revision": "<branch, tag or commit; default main>",
     "pipeline": "<diffusers class name; default DiffusionPipeline, which reads the class from the repo>",
     "dtype": "bfloat16", "variant": null, "vae_dtype": null, "vae_tiling": false, "offload": false,
     "gpu": "L40S", "seed": 1, "fps": 24,
     "image": {"file": "out/keyframe.png"},
     "call": {"prompt": "...", "width": 1280, "height": 704, "num_frames": 49, "num_inference_steps": 30}}

Everything under "call" is passed to the pipeline as written; "image" (optional) is passed as its `image` argument.
A file input must be inside the production folder and the output stem a plain name; anything else is refused.
inputs.json for voice: {"text": "...", "revision": "<optional>", "seed": 1, "exaggeration": 0.5, "cfg_weight": 0.5, "temperature": 0.8, "gpu": "T4"}.
No reference audio is ever sent, so no real person's voice is cloned.

Cost. Nothing is deployed: each call starts a short-lived app that ends with the call, and a call stops after
`timeout_minutes` (default 20, settable in inputs.json) whatever happens. A call pays for loading the model as well
as for the generation, so fetch the model first (CPU, cheap) and pick the smallest GPU that fits it. Model files
stay on the volume `explainer-film-models` until you delete it (`modal volume delete explainer-film-models`).

Checked end to end on Modal: voice with Chatterbox on a T4; an image with
`stabilityai/stable-diffusion-xl-base-1.0` (dtype float16, variant fp16) on a T4; a 49-frame 1280x704 clip from a
still with `Wan-AI/Wan2.2-TI2V-5B-Diffusers` (pipeline WanImageToVideoPipeline, vae_dtype float32, vae_tiling true)
on an L40S. Without vae_tiling that clip ran out of memory at the decode step. Other pipelines use the same path
but have not been run.

Only public material goes into prompts: the prompt and the input image leave your machine for your Modal account.
A gated model needs a Modal secret holding HF_TOKEN; give its name as "hf_secret" in inputs.json (or as the third
argument of fetch).
"""
import datetime
import json
import re
import sys
import time
from pathlib import Path

WORK = Path.cwd()
OUT = WORK / "out"
VOLUME = "explainer-film-models"
VOICE_REPO = "ResembleAI/chatterbox"
PACKAGES = {
    "base": ["huggingface_hub"],
    "diffusers": ["torch", "diffusers", "transformers", "accelerate", "sentencepiece", "protobuf", "ftfy", "pillow",
                  "imageio", "imageio-ffmpeg"],
    # setuptools: the watermarker Chatterbox loads imports pkg_resources
    "voice": ["chatterbox-tts", "setuptools<81"],
}


def inside(rel):
    """A file input, resolved; refused unless it is inside the production folder. Returns (path, relative name)."""
    root = WORK.resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise SystemExit(f"refused: input file '{rel}' is missing or outside the production folder")
    return path, path.relative_to(root).as_posix()


def plain_stem(stem):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", stem):
        raise SystemExit(f"refused: the output stem '{stem}' must be a plain name (letters, digits, dot, dash, underscore)")
    return stem


def remote_fetch(repo, revision):
    """Runs on Modal (CPU): put the model in the volume's cache."""
    import os

    from huggingface_hub import snapshot_download

    path = snapshot_download(repo, revision=revision, token=os.environ.get("HF_TOKEN"))
    files = [p for p in Path(path).rglob("*") if p.is_file()]
    return {"files": len(files), "bytes": sum(p.stat().st_size for p in files)}


def remote_diffusers(job):
    """Runs on Modal (GPU): load one diffusers pipeline, make one image or one clip, return its bytes."""
    import io
    import os

    import diffusers
    import torch

    started = time.time()
    cls = getattr(diffusers, job.get("pipeline") or "DiffusionPipeline")
    extra = {"variant": job["variant"]} if job.get("variant") else {}
    pipe = cls.from_pretrained(job["model"], revision=job["revision"], torch_dtype=getattr(torch, job.get("dtype") or "bfloat16"),
                               token=os.environ.get("HF_TOKEN"), **extra)
    encoder = getattr(pipe, "text_encoder", None)
    if hasattr(encoder, "shared") and hasattr(getattr(encoder, "encoder", None), "embed_tokens"):
        # T5-family encoders share one embedding table; some library versions load the encoder's copy untied,
        # which gives empty prompts and grey output. Tying them is a no-op when they are already tied.
        encoder.encoder.embed_tokens = encoder.shared
    if job.get("vae_dtype") and getattr(pipe, "vae", None) is not None:
        pipe.vae.to(getattr(torch, job["vae_dtype"]))
    if job.get("vae_tiling") and hasattr(getattr(pipe, "vae", None), "enable_tiling"):
        pipe.vae.enable_tiling()   # decode in tiles: a full-frame clip can run out of memory at the last step
    if job.get("offload"):
        pipe.enable_model_cpu_offload()
    else:
        pipe.to("cuda")
    loaded = time.time()

    call = dict(job["call"])
    if job.get("image"):
        from PIL import Image

        img = Image.open(io.BytesIO(job["image"])).convert("RGB")
        if call.get("width") and call.get("height"):   # scale to cover the asked size and centre-crop; never stretch
            w, h = int(call["width"]), int(call["height"])
            scale = max(w / img.width, h / img.height)
            img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
            left, top = (img.width - w) // 2, (img.height - h) // 2
            img = img.crop((left, top, left + w, top + h))
        call["image"] = img
    call["generator"] = torch.Generator("cpu").manual_seed(int(job["seed"]))
    torch.cuda.reset_peak_memory_stats()
    result = pipe(**call)
    if hasattr(result, "frames"):
        from diffusers.utils import export_to_video

        frames = result.frames[0]
        export_to_video(frames, "/tmp/out.mp4", fps=int(job["fps"]))
        data, ext, count = Path("/tmp/out.mp4").read_bytes(), ".mp4", len(frames)
    else:
        buf = io.BytesIO()
        result.images[0].save(buf, format="PNG")
        data, ext, count = buf.getvalue(), ".png", None
    return {"data": data, "ext": ext, "frames": count,
            "seconds": {"load": round(loaded - started, 1), "generate": round(time.time() - loaded, 1)},
            "runtime": {"gpu": torch.cuda.get_device_name(0), "peak_vram_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
                        "torch": str(torch.__version__), "diffusers": str(diffusers.__version__)}}


def remote_voice(job):
    """Runs on Modal (GPU): one line of speech with the model's built-in voice, raw output."""
    import io
    import os
    import random

    import numpy as np
    import torch
    import torchaudio
    from chatterbox.tts import ChatterboxTTS
    from huggingface_hub import snapshot_download

    started = time.time()
    # only the files the English model loads, at the commit that goes into the log
    files = ["ve.safetensors", "t3_cfg.safetensors", "s3gen.safetensors", "tokenizer.json", "conds.pt"]
    folder = snapshot_download(job["model"], revision=job["revision"], allow_patterns=files, token=os.environ.get("HF_TOKEN"))
    model = ChatterboxTTS.from_local(folder, "cuda")
    loaded = time.time()
    seed = int(job["seed"])
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    wav = model.generate(job["text"], exaggeration=float(job["exaggeration"]), cfg_weight=float(job["cfg_weight"]),
                         temperature=float(job["temperature"]))
    torchaudio.save("/tmp/out.wav", wav.cpu(), model.sr)
    return {"data": Path("/tmp/out.wav").read_bytes(), "ext": ".wav", "frames": None,
            "audio_seconds": round(int(wav.shape[-1]) / int(model.sr), 2),
            "seconds": {"load": round(loaded - started, 1), "generate": round(time.time() - loaded, 1)},
            "runtime": {"gpu": torch.cuda.get_device_name(0), "torch": str(torch.__version__)}}


def run_remote(fn, packages, gpu, timeout_minutes, hf_secret, *args):
    """Start a short-lived Modal app, call fn(*args) in it once, and stop the app."""
    import modal

    app = modal.App("explainer-film")
    volume = modal.Volume.from_name(VOLUME, create_if_missing=True)
    image = (modal.Image.debian_slim(python_version="3.12").apt_install("ffmpeg")
             .pip_install(*PACKAGES["base"], *packages).env({"HF_HOME": "/models/hf"}))

    def job(*a):
        try:
            return fn(*a)
        finally:
            volume.commit()   # keep whatever the call downloaded for the next one

    remote = app.function(image=image, gpu=gpu, volumes={"/models": volume}, timeout=int(timeout_minutes * 60),
                          secrets=[modal.Secret.from_name(hf_secret)] if hf_secret else [], serialized=True,
                          name=fn.__name__)(job)
    with modal.enable_output(), app.run():
        return remote.remote(*args)


def gpu_of(inputs, default):
    gpu = str(inputs.get("gpu") or default)
    return None if gpu.lower() in ("none", "cpu") else gpu


def log(record):
    with open(WORK / "assets_log.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> int:
    if len(sys.argv) < 3 or sys.argv[1] not in ("fetch", "image", "video", "voice"):
        print(__doc__)
        return 2
    kind = sys.argv[1]
    import huggingface_hub as hub

    if kind == "fetch":
        repo = sys.argv[2]
        sha = hub.HfApi().model_info(repo, revision=sys.argv[3] if len(sys.argv) > 3 else None).sha
        info = run_remote(remote_fetch, [], None, 120, sys.argv[4] if len(sys.argv) > 4 else None, repo, sha)
        print(f"fetched {repo} at {sha}: {info['files']} files, {info['bytes']} bytes")
        return 0

    stem = plain_stem(sys.argv[2])
    inputs = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
    timeout = float(inputs.get("timeout_minutes", 20))
    if kind == "voice":
        revision = hub.HfApi().model_info(VOICE_REPO, revision=inputs.get("revision")).sha
        job = {"model": VOICE_REPO, "revision": revision, "text": inputs["text"], "seed": inputs.get("seed", 0),
               "exaggeration": inputs.get("exaggeration", 0.5), "cfg_weight": inputs.get("cfg_weight", 0.5),
               "temperature": inputs.get("temperature", 0.8)}
        gpu = gpu_of(inputs, "T4")
        reply = run_remote(remote_voice, PACKAGES["voice"], gpu, timeout, inputs.get("hf_secret"), job)
    else:
        revision = hub.HfApi().model_info(inputs["model"], revision=inputs.get("revision")).sha
        job = {k: inputs.get(k) for k in ("model", "pipeline", "dtype", "variant", "vae_dtype", "vae_tiling", "offload")}
        job.update(revision=revision, seed=inputs.get("seed", 0), fps=inputs.get("fps", 24), call=inputs["call"])
        if "image" in inputs:
            path, rel = inside(inputs["image"]["file"])
            job["image"] = path.read_bytes()
            inputs["image"] = {"file": rel}   # the log carries the relative name, never a local path
        gpu = gpu_of(inputs, "L40S")
        reply = run_remote(remote_diffusers, PACKAGES["diffusers"], gpu, timeout, inputs.get("hf_secret"), job)
        wanted = ".mp4" if kind == "video" else ".png"
        if reply["ext"] != wanted:
            print(f"the pipeline returned a {reply['ext']} but '{kind}' was asked for; nothing saved")
            return 1

    OUT.mkdir(exist_ok=True)
    dst = OUT / f"{stem}{reply['ext']}"
    dst.write_bytes(reply["data"])
    record = {"date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "backend": "modal",
              "kind": kind, "model": job["model"], "revision": revision, "gpu": gpu, "inputs": inputs,
              "outputs": [dst.name], "frames": reply.get("frames"), "audio_seconds": reply.get("audio_seconds"),
              "seconds": reply["seconds"], "runtime": reply["runtime"]}
    log(record)
    print("saved:", [dst.name], "| seconds:", reply["seconds"], "|", reply["runtime"].get("gpu"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
