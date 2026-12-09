"""The three engines that can write AI summaries.

* Apple Intelligence: Apple's on-device model (Foundation Models framework, macOS 26 with Apple
  Intelligence on). A small Swift helper bundled with the app talks to it; the engine sends it JSON on
  stdin and reads JSON back. Free, private, offline. Its context window is small, so prompts are compact.
* Open model on this Mac: Microsoft's Phi-4-mini (MIT licence), 4-bit GGUF, run with llama.cpp on
  Apple-silicon Macs. Downloaded once (2.5 GB) from a pinned Hugging Face revision and checksummed.
* Claude by Anthropic: with the user's own API key. Best writing; billed per use by Anthropic; the
  facts and excerpts are sent to Anthropic.

Every engine gets the same request (instructions, prompt, JSON schema) and returns the JSON text.
"""

from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import requests

from . import config, secretstore

# ---------------------------------------------------------------------------------------------- Claude
CLAUDE_MODELS = {
    # id: (label, input $/MTok, output $/MTok); prices from Anthropic's model list
    "claude-opus-5-5": ("Claude Opus 5.5", 4.00, 20.00),
    "claude-sonnet-5-5": ("Claude Sonnet 5.5", 2.00, 10.00),
    "claude-haiku-5-5": ("Claude Haiku 5.5", 0.10, 0.50),
}
DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"


class AIError(RuntimeError):
    pass


def claude_key() -> str:
    return secretstore.load().get("anthropic_key", "")


def valid_claude_key(key: str) -> bool:
    return bool(re.fullmatch(r"sk-ant-[A-Za-z0-9_\-]{20,}", key or ""))


def claude_cost(model: str, usage: dict) -> float | None:
    m = CLAUDE_MODELS.get(model)
    if not m or not usage:
        return None
    return (usage.get("input_tokens", 0) * m[1] + usage.get("output_tokens", 0) * m[2]) / 1e6


def claude_generate(system: str, prompt: str, schema: dict, max_tokens: int, model: str,
                    key: str | None = None, client=None) -> tuple[str, dict]:
    """(JSON text, {model, input_tokens, output_tokens, cost}) from Claude, structured to `schema`."""
    import anthropic

    key = key or claude_key()
    if not key and client is None:
        raise AIError("Add your Anthropic API key in Settings → AI summaries.")
    client = client or anthropic.Anthropic(api_key=key, timeout=120.0, max_retries=2)
    params = dict(
        model=model, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
    )
    try:
        if model == "claude-haiku-5-5":  # Haiku has no server-side refusal fallback
            resp = client.messages.create(**params)
        else:  # if the model declines on safety grounds, Anthropic re-runs it on a suitable fallback model
            resp = client.beta.messages.create(**params, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    except anthropic.AuthenticationError:
        raise AIError("Anthropic didn't accept this API key. Check it at console.anthropic.com and paste it again.") from None
    except anthropic.PermissionDeniedError:
        raise AIError("This Anthropic key can't use that model. Pick another model in Settings → AI summaries.") from None
    except anthropic.RateLimitError:
        raise AIError("Anthropic is busy or this key's limit is reached. Try again in a minute.") from None
    except anthropic.BadRequestError as exc:
        raise AIError(f"Anthropic couldn't process the request ({_brief(exc)}).") from None
    except anthropic.APIStatusError as exc:
        raise AIError(f"Anthropic had a problem ({exc.status_code}). Try again later.") from None
    except anthropic.APIConnectionError:
        raise AIError("Couldn't reach Anthropic. Check the internet connection.") from None
    if resp.stop_reason == "refusal":
        raise AIError("Claude declined to write this summary.")
    if resp.stop_reason == "max_tokens":
        raise AIError("The summary was cut off. Try again.")
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
    u = getattr(resp, "usage", None)
    usage = {"input_tokens": getattr(u, "input_tokens", 0) or 0, "output_tokens": getattr(u, "output_tokens", 0) or 0}
    served = getattr(resp, "model", model) or model
    return text, {"model": served, **usage, "cost": claude_cost(model, usage)}


def _brief(exc: Exception) -> str:
    return re.sub(r"\s+", " ", str(getattr(exc, "message", exc)))[:160]


# -------------------------------------------------------------------------------------- Apple Intelligence
HELPER_NAME = "ep-apple-ai"
_apple_cache: dict = {"at": 0.0, "value": None}


def apple_helper() -> Path | None:
    """The bundled Swift helper: next to the frozen engine, or EP_APPLE_AI for development."""
    import os

    env = os.environ.get("EP_APPLE_AI")
    if env and Path(env).exists():
        return Path(env)
    p = Path(sys.executable).resolve().parent / HELPER_NAME
    return p if getattr(sys, "frozen", False) and p.exists() else None


def macos_major() -> int:
    v = platform.mac_ver()[0]
    try:
        return int(v.split(".")[0]) if v else 0
    except ValueError:
        return 0


def apple_status(force: bool = False) -> dict:
    """{available, reason} for Apple's on-device model (cached for 10 minutes)."""
    if not force and _apple_cache["value"] and time.time() - _apple_cache["at"] < 600:
        return _apple_cache["value"]
    if sys.platform != "darwin":
        st = {"available": False, "reason": "Only on a Mac."}
    elif macos_major() < 26:
        st = {"available": False, "reason": "Needs macOS 26 or later."}
    elif platform.machine() != "arm64":
        st = {"available": False, "reason": "Needs a Mac with Apple silicon."}
    elif not apple_helper():
        st = {"available": False, "reason": "Not included in this build of the app."}
    else:
        try:
            r = subprocess.run([str(apple_helper()), "--check"], capture_output=True, text=True, timeout=20)
            d = json.loads(r.stdout or "{}")
            st = {"available": bool(d.get("available")), "reason": _apple_reason(d.get("reason"))}
        except (OSError, ValueError, subprocess.TimeoutExpired):
            st = {"available": False, "reason": "Couldn't check Apple Intelligence."}
    _apple_cache.update(at=time.time(), value=st)
    return st


def _apple_reason(r: str | None) -> str | None:
    if not r:
        return None
    s = r.lower()
    if "notenabled" in s.replace(" ", "") or "not enabled" in s:
        return "Turn on Apple Intelligence in System Settings → Apple Intelligence & Siri."
    if "noteligible" in s.replace(" ", "") or "eligible" in s:
        return "This Mac can't run Apple Intelligence."
    if "notready" in s.replace(" ", ""):
        return "Apple Intelligence is still getting ready (downloading its model). Try again later."
    return f"Apple Intelligence isn't available ({r})."


_apple_lock = threading.Lock()  # Apple's model handles one request at a time; queue ours instead of colliding
APPLE_BUSY = ("ratelimited", "concurrentrequests", "assetsunavailable", "decodingfailure")


def _apple_once(req: str) -> tuple[str, str]:
    """(text, error) from one helper run."""
    try:
        r = subprocess.run([str(apple_helper())], input=req, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return "", "timeout"
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        d = {}
    if d.get("error") or r.returncode != 0:
        return "", str(d.get("error") or r.stderr or "unknown error")
    return str(d.get("text", "")), ""


def apple_generate(system: str, prompt: str, max_tokens: int, schema: dict | None = None,
                   waits: tuple[float, ...] = (2.0, 6.0)) -> str:
    st = apple_status()
    if not st["available"]:
        raise AIError(st["reason"] or "Apple Intelligence isn't available on this Mac.")
    req = json.dumps({"instructions": system, "prompt": prompt, "maxTokens": max_tokens, "schema": schema})
    with _apple_lock:
        text, err = _apple_once(req)
        for wait in waits:  # busy or briefly unavailable: wait and try again before bothering the user
            if not err or not any(k in err.lower().replace(" ", "") for k in APPLE_BUSY):
                break
            time.sleep(wait)
            text, err = _apple_once(req)
    if not err:
        return text
    low = err.lower().replace(" ", "")
    if "exceededcontextwindow" in low or "contextsizeexceeded" in low:
        raise AIError("This is too long for Apple Intelligence's short memory. Try the open model or Claude.")
    if "guardrail" in low or "refusal" in low:
        raise AIError("Apple Intelligence declined to write this summary.")
    if err == "timeout":
        raise AIError("Apple Intelligence took too long. Try again.")
    if any(k in low for k in APPLE_BUSY):
        raise AIError("Apple Intelligence is busy right now. Try again in a minute.")
    raise AIError(f"Apple Intelligence couldn't write the summary ({err[:160]}).")


# ------------------------------------------------------------------------------------ open model (local)
LOCAL = {
    "id": "phi-4-mini", "name": "Phi-4-mini", "maker": "Microsoft", "license": "MIT",
    "file": "Phi-4-mini-instruct-Q4_K_M.gguf", "size": 2491874272,
    "sha256": "88c00229914083cd112853aab84ed51b87bdf6b9ce42f532d8c85c7c63b1730a",
    "url": "https://huggingface.co/unsloth/Phi-4-mini-instruct-GGUF/resolve/"
           "78eb92a46fc37e6b524df991ed9aca9bc6aa7b80/Phi-4-mini-instruct-Q4_K_M.gguf",
    "page": "https://huggingface.co/microsoft/Phi-4-mini-instruct",
}
_dl: dict = {"status": None, "done": 0, "total": LOCAL["size"], "error": "", "rate": 0.0, "cancel": False}
_llm: dict = {"model": None}
_llm_lock = threading.Lock()


def local_path() -> Path:
    return config.DATA_DIR / "models" / "llm" / LOCAL["file"]


def local_supported() -> tuple[bool, str | None]:
    import os

    # EP_LOCAL_AI_ANY=1 lets developers run the open model on other machines (CPU only) for testing
    if (sys.platform != "darwin" or platform.machine() != "arm64") and os.environ.get("EP_LOCAL_AI_ANY") != "1":
        return False, "Needs a Mac with Apple silicon (M1 or later)."
    try:
        import llama_cpp  # noqa: F401
    except Exception:  # noqa: BLE001
        return False, "Not included in this build of the app."
    return True, None


def local_status() -> dict:
    ok, why = local_supported()
    return {"supported": ok, "reason": why, "installed": local_path().exists(), "size": LOCAL["size"],
            "download": dict(_dl) if _dl["status"] else None, "name": LOCAL["name"], "license": LOCAL["license"],
            "page": LOCAL["page"]}


def local_download() -> None:
    if _dl["status"] in ("downloading", "verifying"):
        return
    _dl.update(status="downloading", done=0, error="", rate=0.0, cancel=False)
    threading.Thread(target=_download, daemon=True, name="llm-download").start()


def local_cancel() -> None:
    _dl["cancel"] = True


def local_delete() -> None:
    with _llm_lock:
        _llm["model"] = None
    local_path().unlink(missing_ok=True)


def _download(fetch=None) -> None:
    dest = local_path()
    part = dest.with_suffix(".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        free = shutil.disk_usage(dest.parent).free
        if free < LOCAL["size"] * 1.1:
            raise AIError(f"Not enough free space: {LOCAL['size'] / 1e9:.1f} GB needed.")
        h = hashlib.sha256()
        start = time.time()
        with (fetch or requests.get)(LOCAL["url"], stream=True, timeout=60, headers={"User-Agent": "EarningsPulse"}) as r:
            r.raise_for_status()
            _dl["total"] = int(r.headers.get("content-length") or LOCAL["size"])
            with open(part, "wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    if _dl["cancel"]:
                        raise AIError("Cancelled.")
                    f.write(chunk)
                    h.update(chunk)
                    _dl["done"] += len(chunk)
                    _dl["rate"] = _dl["done"] / max(0.1, time.time() - start)
        _dl["status"] = "verifying"
        if h.hexdigest() != LOCAL["sha256"]:
            raise AIError("The download didn't match its checksum. Please try again.")
        part.replace(dest)
        _dl["status"] = "done"
    except Exception as exc:  # noqa: BLE001
        part.unlink(missing_ok=True)
        _dl.update(status="cancelled" if _dl["cancel"] else "error", error=str(exc) if isinstance(exc, AIError) else
                   f"Download failed ({type(exc).__name__}). Check the connection and try again.")


def local_generate(system: str, prompt: str, schema: dict, max_tokens: int) -> str:
    ok, why = local_supported()
    if not ok:
        raise AIError(why)
    if not local_path().exists():
        raise AIError("Download the open model first (Settings → AI summaries).")
    from llama_cpp import Llama

    with _llm_lock:
        if _llm["model"] is None:
            _llm["model"] = Llama(model_path=str(local_path()), n_ctx=8192, n_gpu_layers=-1, verbose=False)
        out = _llm["model"].create_chat_completion(
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            max_tokens=max_tokens, temperature=0.2,
            response_format={"type": "json_object", "schema": schema})
    return out["choices"][0]["message"]["content"] or ""


# ---------------------------------------------------------------------------------------------- choose
ENGINES = ("apple", "local", "claude")
ENGINE_LABEL = {"apple": "Apple Intelligence", "local": "Phi-4-mini on this Mac", "claude": "Claude by Anthropic"}


def generate(engine: str, system: str, prompt: str, schema: dict, max_tokens: int = 1200,
             claude_model: str = DEFAULT_CLAUDE_MODEL) -> tuple[str, dict]:
    """(JSON text, metadata) from the chosen engine."""
    t0 = time.time()
    if engine == "claude":
        # thinking is always on with these models and counts towards max_tokens, so leave it room
        text, meta = claude_generate(system, prompt, schema, max(8000, max_tokens), claude_model)
        meta["label"] = CLAUDE_MODELS.get(claude_model, (claude_model,))[0]
    elif engine == "apple":
        text, meta = apple_generate(system, prompt, max_tokens, schema), {"label": ENGINE_LABEL["apple"]}
    elif engine == "local":
        text, meta = local_generate(system, prompt, schema, max_tokens), {"label": ENGINE_LABEL["local"]}
    else:
        raise AIError("Choose who writes AI summaries in Settings → AI summaries.")
    meta |= {"engine": engine, "seconds": round(time.time() - t0, 1)}
    return text, meta
