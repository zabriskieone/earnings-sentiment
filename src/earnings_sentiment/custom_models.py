"""Bring your own sentiment model: from a Hugging Face repo, a folder on this Mac, or a download link.

A model is accepted when it has the three files EarningsPulse runs with: an ONNX graph
(`model.onnx`), a fast tokenizer (`tokenizer.json`) and a `config.json` whose labels map to
positive / negative / neutral. ONNX files contain only a computation graph and weights, so
loading one does not run code from its author (unlike pickled PyTorch files, which are
refused). Before it is added, the model is run on sample sentences: its speed is measured
and its labels are compared with the active model's (or FinBERT's) on the same sentences.

Hugging Face repos often publish only PyTorch weights. Those need converting to ONNX first,
which needs PyTorch and is not possible inside the app; the error says so and how to do it.
"""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
import uuid
import zipfile
from pathlib import Path

import requests

from . import models

HF_API = "https://huggingface.co/api/models/{repo}"
HF_FILE = "https://huggingface.co/{repo}/resolve/main/{path}"
MAX_DOWNLOAD = 3 * 1024**3          # 3 GB
REPO_RE = re.compile(r"^[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9][\w.-]{0,95}$")
ALLOWED_INPUTS = {"input_ids", "attention_mask", "token_type_ids"}
NEEDED = ("model.onnx", "tokenizer.json", "config.json")
SAMPLE = [
    "Revenue increased 14 percent compared with the prior year, driven by strong demand across all regions.",
    "Gross margin improved due to favorable product mix and lower component costs.",
    "We generated record operating cash flow and returned capital to shareholders.",
    "Net sales decreased primarily due to lower volumes and unfavorable foreign exchange.",
    "We recorded an impairment charge related to goodwill in our international segment.",
    "Demand weakened in the second half of the quarter, and we reduced our full-year outlook.",
    "Operating expenses were flat as a percentage of revenue.",
    "The Board of Directors declared a quarterly cash dividend.",
    "We continue to face supply constraints that may affect our ability to meet customer demand.",
    "Our liquidity remains strong, with cash and investments exceeding total debt.",
    "Competition intensified and pricing pressure reduced our average selling prices.",
    "We completed the acquisition, which is expected to be accretive to earnings next year.",
    "Interest expense increased due to higher borrowings and rising rates.",
    "Customer retention remained high and subscription revenue grew steadily.",
    "Litigation related to the product recall could result in material losses.",
    "Inventory levels returned to normal after elevated purchases last year.",
    "The restructuring program reduced headcount and is expected to lower costs.",
    "Bookings declined year over year, reflecting longer sales cycles.",
    "Free cash flow more than doubled, reflecting higher earnings and working capital improvements.",
    "We are uncertain whether the new regulations will affect our results.",
]

_jobs: dict[str, dict] = {}
_lock = threading.Lock()


class CustomModelError(models.ModelError):
    pass


# --------------------------------------------------------------------------- fetching
def _download(url: str, dest: Path, job: dict, label: str) -> None:
    with requests.get(url, stream=True, timeout=30, headers={"User-Agent": "EarningsPulse"}) as r:
        if r.status_code == 404:
            raise CustomModelError(f"Not found: {url}")
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        if total > MAX_DOWNLOAD:
            raise CustomModelError("That file is larger than 3 GB, too big for a sentence model.")
        done = 0
        with dest.open("wb") as fh:
            for chunk in r.iter_content(1 << 20):
                if job.get("cancel"):
                    raise CustomModelError("Cancelled.")
                done += len(chunk)
                if done > MAX_DOWNLOAD:
                    raise CustomModelError("That file is larger than 3 GB, too big for a sentence model.")
                fh.write(chunk)
                job.update(stage=f"Downloading {label}", done=done, total=total)


def _from_hf(repo: str, staging: Path, job: dict) -> str:
    repo = repo.strip().removeprefix("https://huggingface.co/").strip("/")
    if not REPO_RE.match(repo):
        raise CustomModelError("Enter a Hugging Face model name like owner/model-name.")
    job.update(stage="Looking up the model on Hugging Face")
    r = requests.get(HF_API.format(repo=repo), timeout=20)
    if r.status_code in (401, 403, 404):
        raise CustomModelError(f"Hugging Face has no public model called {repo}.")
    r.raise_for_status()
    files = [s["rfilename"] for s in r.json().get("siblings", [])]
    onnx = [f for f in files if f.endswith(".onnx") and not re.search(r"(quant|int8|uint8|q4|fp16|bnb)", f, re.I)]
    onnx.sort(key=lambda f: (f not in ("model.onnx", "onnx/model.onnx"), len(f)))
    if not onnx:
        raise CustomModelError(
            f"{repo} has no ONNX version (only PyTorch weights), and converting needs PyTorch, which the app "
            "doesn't include. Convert it with Hugging Face Optimum (optimum-cli export onnx --model "
            f"{repo} out/), then add the out/ folder here.")
    for need in ("tokenizer.json", "config.json"):
        if need not in files:
            raise CustomModelError(f"{repo} has no {need}, which the app needs to read text with it.")
    _download(HF_FILE.format(repo=repo, path="config.json"), staging / "config.json", job, "config")
    _download(HF_FILE.format(repo=repo, path="tokenizer.json"), staging / "tokenizer.json", job, "tokenizer")
    _download(HF_FILE.format(repo=repo, path=onnx[0]), staging / "model.onnx", job, "model")
    return repo


def _from_folder(path: str, staging: Path, job: dict) -> str:
    d = Path(path).expanduser()
    if not d.is_dir():
        raise CustomModelError("That folder doesn't exist.")
    job.update(stage="Copying the model files")
    found = {n: (d / n if (d / n).is_file() else d / "onnx" / n if (d / "onnx" / n).is_file() else None) for n in NEEDED}
    missing = [n for n, p in found.items() if p is None]
    if missing:
        raise CustomModelError(f"The folder needs {', '.join(NEEDED)}; missing: {', '.join(missing)}.")
    for n, p in found.items():
        if p.stat().st_size > MAX_DOWNLOAD:
            raise CustomModelError(f"{n} is larger than 3 GB.")
        shutil.copy2(p, staging / n)
    return d.name


def _from_url(url: str, staging: Path, job: dict) -> str:
    if not re.match(r"^https://", url.strip()):
        raise CustomModelError("Use an https:// link to a .zip file.")
    z = staging / "download.zip"
    _download(url.strip(), z, job, "archive")
    job.update(stage="Unpacking")
    try:
        with zipfile.ZipFile(z) as zf:
            by_name = {}
            for info in zf.infolist():
                base = Path(info.filename).name  # never trust paths inside the archive
                if base in NEEDED and not info.is_dir():
                    by_name.setdefault(base, info)
            missing = [n for n in NEEDED if n not in by_name]
            if missing:
                raise CustomModelError(f"The .zip needs {', '.join(NEEDED)}; missing: {', '.join(missing)}.")
            for n, info in by_name.items():
                if info.file_size > MAX_DOWNLOAD:
                    raise CustomModelError(f"{n} is larger than 3 GB.")
                with zf.open(info) as src, (staging / n).open("wb") as dst:
                    shutil.copyfileobj(src, dst)
    except zipfile.BadZipFile:
        raise CustomModelError("That link isn't a .zip file.")
    finally:
        z.unlink(missing_ok=True)
    return Path(url.split("?")[0]).stem or "model"


# --------------------------------------------------------------------------- checks
def map_labels(cfg: dict) -> list[str]:
    """['negative', 'neutral', 'positive'] in output order, from our config or a Hugging Face id2label."""
    if isinstance(cfg.get("labels"), list):
        raw = [str(x) for x in cfg["labels"]]
    else:
        id2 = cfg.get("id2label") or {}
        raw = [str(id2.get(i, id2.get(str(i), ""))) for i in range(len(id2))]
    out = []
    for r in raw:
        x = r.lower()
        if "pos" in x or "bull" in x:
            out.append("positive")
        elif "neg" in x or "bear" in x:
            out.append("negative")
        elif "neu" in x:
            out.append("neutral")
        else:
            raise CustomModelError(f"Its labels ({', '.join(raw) or 'none'}) aren't positive, negative and neutral, "
                                   "so it isn't a sentiment model EarningsPulse can use.")
    if sorted(out) != ["negative", "neutral", "positive"]:
        raise CustomModelError(f"It needs exactly three labels (positive, negative, neutral); it has: {', '.join(raw)}.")
    return out


def _pad_id(tok: dict) -> int:
    pad = (tok.get("padding") or {}).get("pad_id")
    if pad is not None:
        return int(pad)
    vocab = (tok.get("model") or {}).get("vocab") or {}
    if isinstance(vocab, dict):
        for t in ("[PAD]", "<pad>"):
            if t in vocab:
                return int(vocab[t])
    for t in tok.get("added_tokens") or []:
        if t.get("content") in ("[PAD]", "<pad>"):
            return int(t["id"])
    return 0


def _prepare(staging: Path) -> dict:
    import onnxruntime as ort

    try:
        cfg = json.loads((staging / "config.json").read_text(encoding="utf-8"))
        tok = json.loads((staging / "tokenizer.json").read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise CustomModelError("config.json or tokenizer.json isn't valid JSON.")
    labels = map_labels(cfg)
    try:
        sess = ort.InferenceSession(str(staging / "model.onnx"), providers=["CPUExecutionProvider"])
    except Exception as exc:  # noqa: BLE001
        raise CustomModelError(f"model.onnx couldn't be loaded ({type(exc).__name__}).")
    inputs = [i.name for i in sess.get_inputs()]
    if not set(inputs) <= ALLOWED_INPUTS or "input_ids" not in inputs:
        raise CustomModelError(f"The model expects inputs EarningsPulse can't provide: {', '.join(inputs)}.")
    if len(sess.get_outputs()) < 1:
        raise CustomModelError("The model has no output.")
    max_len = int(min(512, cfg.get("max_position_embeddings") or cfg.get("max_length") or 512))
    ours = {"labels": labels, "inputs": inputs, "max_length": max_len, "pad_id": _pad_id(tok)}
    (staging / "config.json").write_text(json.dumps(ours, indent=2), encoding="utf-8")
    return ours


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "model"
    return f"custom-{s}"


def _run(job: dict, source: str, value: str, name: str | None) -> None:
    staging = models.models_dir() / f"_staging-{job['id']}"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    target = None
    try:
        label = {"hf": _from_hf, "folder": _from_folder, "url": _from_url}[source](value, staging, job)
        job.update(stage="Checking the model")
        _prepare(staging)
        mid = _slug(name or label)
        n = 2
        while (models.models_dir() / mid).exists():
            mid = f"{_slug(name or label)}-{n}"
            n += 1
        target = models.models_dir() / mid
        (staging / "installed.json").write_text(json.dumps({"custom": True, "installed_at": time.time()}), encoding="utf-8")
        staging.replace(target)
        job.update(stage="Measuring speed")
        m = models.OnnxSentimentModel(mid)
        m.predict(SAMPLE[:2])  # warm-up
        t0 = time.time()
        mine = m.predict(SAMPLE)
        speed = len(SAMPLE) / max(1e-6, time.time() - t0)
        job.update(stage="Comparing with your active model")
        ref_id = models.active_model() or ("finbert" if models.is_installed("finbert") else None)
        agreement = None
        if ref_id and ref_id != mid:
            ref = models.load_model(ref_id).predict(SAMPLE)
            arg = lambda p: max(("positive", p.positive), ("negative", p.negative), ("neutral", p.neutral), key=lambda x: x[1])[0]  # noqa: E731
            agreement = sum(arg(a) == arg(b) for a, b in zip(mine, ref)) / len(SAMPLE)
        meta = {"name": name or label, "source": source, "value": value, "added_at": time.time(),
                "sentences_per_sec": round(speed, 1), "agreement": agreement,
                "reference": models.display_name(ref_id) if ref_id else None, "samples": len(SAMPLE)}
        (target / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        job.update(stage="Added", status="done", model_id=mid, result=meta)
    except Exception as exc:  # noqa: BLE001
        if target is not None:
            shutil.rmtree(target, ignore_errors=True)
        msg = str(exc) if isinstance(exc, models.ModelError) else f"{type(exc).__name__}: {exc}"
        job.update(status="error", error=msg, stage="Not added")
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def start(source: str, value: str, name: str | None = None) -> dict:
    if source not in ("hf", "folder", "url"):
        raise CustomModelError("Choose Hugging Face, a folder or a link.")
    if not (value or "").strip():
        raise CustomModelError("Enter where the model is.")
    job = {"id": uuid.uuid4().hex[:10], "status": "running", "stage": "Starting", "done": 0, "total": 0,
           "error": "", "model_id": None, "result": None}
    with _lock:
        _jobs[job["id"]] = job
    threading.Thread(target=_run, args=(job, source, value.strip(), (name or "").strip() or None), daemon=True).start()
    return status(job["id"])


def status(job_id: str) -> dict:
    job = _jobs.get(job_id)
    if not job:
        raise CustomModelError("Unknown job.")
    return {k: v for k, v in job.items() if k != "cancel"}


def cancel(job_id: str) -> None:
    if job_id in _jobs:
        _jobs[job_id]["cancel"] = True


def installed() -> list[dict]:
    out = []
    for d in sorted(models.models_dir().glob("custom-*")):
        if d.is_dir() and models.is_installed(d.name):
            try:
                meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {"name": d.name}
            out.append({"id": d.name, "custom": True, **meta})
    return out
