"""Gemini Helium (`gemini-helium`) Multimodal REST + Files API Client for dev/sync_engine.

Supports:
- Standard `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) and optional `GEMINI_API_BASE_URL` relay endpoint.
- Default model: `gemini-helium` (override via `GEMINI_MODEL`).
- Multimodal image + text structured JSON calls (narration planning, complex figure/flowchart module grounding).
- Direct final `.mp4` video + audio + subtitle audit via Gemini Files API (or inline video bytes for small clips).
- Connectivity probe (`check_gemini_connectivity`) reporting exact network reachability & credential state.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image

DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = "gemini-helium"


def get_gemini_config(
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
) -> dict[str, str]:
    key = (api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    url = (base_url or os.environ.get("GEMINI_API_BASE_URL") or DEFAULT_GEMINI_BASE_URL).strip().rstrip("/")
    mdl = (model or os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
    return {"api_key": key, "base_url": url, "model": mdl}


def check_gemini_connectivity(
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    timeout_s: float = 12.0,
) -> dict[str, Any]:
    """Verify both network reachability and API key authentication for `gemini-helium`."""
    cfg = get_gemini_config(api_key=api_key, base_url=base_url, model=model)
    if not cfg["api_key"]:
        # Still probe base endpoint reachability without auth
        reachable = False
        probe_status = 0
        try:
            req = urllib.request.Request(f"{cfg['base_url']}/models", method="GET")
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                probe_status = int(resp.status)
                reachable = True
        except urllib.error.HTTPError as e:
            probe_status = int(e.code)
            reachable = e.code in (400, 401, 403, 404)
        except Exception as exc:
            return {
                "ok": False,
                "network_reachable": False,
                "has_api_key": False,
                "model": cfg["model"],
                "base_url": cfg["base_url"],
                "error": f"network_unreachable:{exc}",
            }
        return {
            "ok": False,
            "network_reachable": reachable,
            "http_probe_status": probe_status,
            "has_api_key": False,
            "model": cfg["model"],
            "base_url": cfg["base_url"],
            "error": "missing_GEMINI_API_KEY",
        }

    url = f"{cfg['base_url']}/models/{cfg['model']}:generateContent?key={cfg['api_key']}"
    payload = {
        "contents": [{"role": "user", "parts": [{"text": 'Reply with JSON {"ok": true}'}]}],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 64, "responseMimeType": "application/json"},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return {
            "ok": True,
            "network_reachable": True,
            "has_api_key": True,
            "model": cfg["model"],
            "base_url": cfg["base_url"],
            "sample_response": str(body.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", ""))[:120],
        }
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="ignore")[:300]
        except Exception:
            pass
        return {
            "ok": False,
            "network_reachable": True,
            "has_api_key": True,
            "model": cfg["model"],
            "base_url": cfg["base_url"],
            "http_status": int(e.code),
            "error": err_body or f"HTTP {e.code}",
        }
    except Exception as exc:
        return {
            "ok": False,
            "network_reachable": False,
            "has_api_key": True,
            "model": cfg["model"],
            "base_url": cfg["base_url"],
            "error": str(exc),
        }


def _extract_json_from_text(text: str) -> Any:
    s = str(text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", s, flags=re.DOTALL)
    if m:
        s = m.group(1).strip()
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        i = s.find(open_ch)
        j = s.rfind(close_ch)
        if i != -1 and j > i:
            try:
                return json.loads(s[i : j + 1])
            except json.JSONDecodeError:
                pass
    return json.loads(s)


def _image_to_inline_part(img_path: Path | str, max_side: int = 1280) -> dict[str, Any]:
    im = Image.open(img_path).convert("RGB")
    w, h = im.size
    scale = min(1.0, max_side / float(max(w, h)))
    if scale < 0.99:
        im = im.resize((max(2, int(round(w * scale))), max(2, int(round(h * scale)))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return {
        "inlineData": {
            "mimeType": "image/jpeg",
            "data": base64.b64encode(buf.getvalue()).decode("ascii"),
        }
    }


def _upload_video_file_api(
    mp4_path: Path,
    *,
    api_key: str,
    base_url: str,
    timeout_s: float = 180.0,
) -> tuple[str, str]:
    """Upload MP4 via Gemini Files API resumable upload and wait until ACTIVE."""
    upload_root = base_url.replace("/v1beta", "/upload/v1beta")
    raw_bytes = mp4_path.read_bytes()
    init_req = urllib.request.Request(
        f"{upload_root}/files?key={api_key}",
        data=json.dumps({"file": {"display_name": mp4_path.name}}).encode("utf-8"),
        headers={
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(len(raw_bytes)),
            "X-Goog-Upload-Header-Content-Type": "video/mp4",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(init_req, timeout=timeout_s) as resp:
        upload_url = resp.headers.get("X-Goog-Upload-URL") or resp.headers.get("x-goog-upload-url")
    if not upload_url:
        raise RuntimeError("Gemini Files API did not return X-Goog-Upload-URL")

    put_req = urllib.request.Request(
        upload_url,
        data=raw_bytes,
        headers={
            "Content-Length": str(len(raw_bytes)),
            "X-Goog-Upload-Offset": "0",
            "X-Goog-Upload-Command": "upload, finalize",
        },
        method="POST",
    )
    with urllib.request.urlopen(put_req, timeout=timeout_s) as resp:
        info = json.loads(resp.read().decode("utf-8"))
    fobj = info.get("file", info)
    file_uri = str(fobj["uri"])
    file_name = str(fobj["name"])

    # Wait for video processing to become ACTIVE
    t0 = time.time()
    while time.time() - t0 < 120.0:
        state = str(fobj.get("state", "ACTIVE"))
        if state == "ACTIVE":
            return file_uri, file_name
        if state == "FAILED":
            raise RuntimeError(f"Gemini video processing failed for {mp4_path.name}")
        time.sleep(2.0)
        st_req = urllib.request.Request(f"{base_url}/{file_name}?key={api_key}", method="GET")
        with urllib.request.urlopen(st_req, timeout=30.0) as resp:
            fobj = json.loads(resp.read().decode("utf-8"))
    raise TimeoutError(f"Timed out waiting for Gemini Files API video processing: {mp4_path.name}")


def call_gemini_json(
    *,
    prompt: str,
    image_paths: list[Path | str] | None = None,
    video_path: Path | str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    temperature: float = 0.15,
    max_output_tokens: int = 2400,
    timeout_s: float = 180.0,
) -> Any:
    """Invoke `gemini-helium` with images and/or MP4 video+audio and parse JSON output."""
    cfg = get_gemini_config(api_key=api_key, base_url=base_url, model=model)
    if not cfg["api_key"]:
        raise RuntimeError("GEMINI_API_KEY is not configured; set GEMINI_API_KEY or run via Antigravity Helium agent.")

    parts: list[dict[str, Any]] = []
    for ip in (image_paths or []):
        if ip and Path(ip).is_file():
            parts.append(_image_to_inline_part(ip))

    uploaded_name = ""
    if video_path is not None and Path(video_path).is_file():
        vp = Path(video_path)
        size_b = vp.stat().st_size
        if size_b <= 14 * 1024 * 1024:
            parts.append(
                {
                    "inlineData": {
                        "mimeType": "video/mp4",
                        "data": base64.b64encode(vp.read_bytes()).decode("ascii"),
                    }
                }
            )
        else:
            f_uri, uploaded_name = _upload_video_file_api(vp, api_key=cfg["api_key"], base_url=cfg["base_url"], timeout_s=timeout_s)
            parts.append({"fileData": {"mimeType": "video/mp4", "fileUri": f_uri}})

    parts.append({"text": prompt})
    url = f"{cfg['base_url']}/models/{cfg['model']}:generateContent?key={cfg['api_key']}"
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    finally:
        if uploaded_name:
            try:
                del_req = urllib.request.Request(f"{cfg['base_url']}/{uploaded_name}?key={cfg['api_key']}", method="DELETE")
                urllib.request.urlopen(del_req, timeout=15.0).close()
            except Exception:
                pass

    text_out = ""
    for cand in body.get("candidates", []):
        for p in cand.get("content", {}).get("parts", []):
            if "text" in p:
                text_out += str(p["text"])
    return _extract_json_from_text(text_out)
