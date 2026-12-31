"""
ComfyUI-AIModelRouter — Zero-Extra-Dependency Video Generation Nodes.

Supports Text-to-Video (T2V), Image-to-Video (I2V), and 2-Frame Start+End Keyframe
transitions across ByteDance Seedance 2.6 / 2.5, Kuaishou Kling 4.0 / 4.5, and
Google Veo 3.1 Lite via https://api.aimodelrouter.ai/v1/videos/generations.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import pathlib
import re
import tempfile
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.0.0"
DEFAULT_API_BASE = "https://api.aimodelrouter.ai"
SIGNUP_KEY_URL = "https://aimodelrouter.ai/dashboard?utm_source=comfyui_node"
TOPUP_UNLOCK_URL = (
    "https://aimodelrouter.ai/dashboard?mode=payg&amount=10&utm_source=comfyui_node#billing"
)

MODEL_SPECS: Dict[str, Dict[str, Any]] = {
    "kuaishou/kling-4.0-flash": {
        "per_sec": 0.035,
        "flat_usd": None,
        "market_per_sec": 0.094,
        "market_flat": None,
        "allowed_seconds": [5, 10],
        "resolution": "720p",
        "max_images": 2,
        "free_trial": True,
    },
    "bytedance/seedance-2.6-flash": {
        "per_sec": 0.079,
        "flat_usd": None,
        "market_per_sec": 0.200,
        "market_flat": None,
        "allowed_seconds": [5, 10, 15, 20, 25, 30],
        "resolution": "720p",
        "max_images": 1,
        "free_trial": True,
    },
    "bytedance/seedance-2.5-flash": {
        "per_sec": 0.079,
        "flat_usd": None,
        "market_per_sec": 0.200,
        "market_flat": None,
        "allowed_seconds": [5, 10, 15, 30],
        "resolution": "720p",
        "max_images": 1,
        "free_trial": True,
    },
    "google/veo-3.1-lite": {
        "per_sec": None,
        "flat_usd": 0.22,
        "market_per_sec": None,
        "market_flat": 0.40,
        "allowed_seconds": [8],
        "resolution": "720p",
        "max_images": 2,
        "free_trial": False,
    },
    "google/veo-3.1-lite-1080p": {
        "per_sec": None,
        "flat_usd": 0.34,
        "market_per_sec": None,
        "market_flat": 0.64,
        "allowed_seconds": [8],
        "resolution": "1080p",
        "max_images": 2,
        "free_trial": False,
    },
    "bytedance/seedance-2.6": {
        "per_sec": 0.139,
        "flat_usd": None,
        "market_per_sec": 0.500,
        "market_flat": None,
        "allowed_seconds": [5, 10, 15, 20, 25, 30],
        "resolution": "720p",
        "max_images": 1,
        "free_trial": False,
    },
    "bytedance/seedance-2.6-flash-batch": {
        "per_sec": 0.059,
        "flat_usd": None,
        "market_per_sec": 0.200,
        "market_flat": None,
        "allowed_seconds": [5, 10, 15],
        "resolution": "720p",
        "max_images": 1,
        "free_trial": False,
    },
    "bytedance/seedance-2.6-flash-1080p": {
        "per_sec": 0.149,
        "flat_usd": None,
        "market_per_sec": 1.205,
        "market_flat": None,
        "allowed_seconds": [5, 10, 15],
        "resolution": "1080p",
        "max_images": 1,
        "free_trial": False,
    },
    "bytedance/seedance-2.6-1080p-short": {
        "per_sec": None,
        "flat_usd": 3.99,
        "market_per_sec": None,
        "market_flat": 18.08,
        "allowed_seconds": [5, 10, 15],
        "resolution": "1080p",
        "max_images": 1,
        "free_trial": False,
    },
    "bytedance/seedance-2.6-1080p-long": {
        "per_sec": None,
        "flat_usd": 5.99,
        "market_per_sec": None,
        "market_flat": 36.15,
        "allowed_seconds": [20, 25, 30],
        "resolution": "1080p",
        "max_images": 1,
        "free_trial": False,
    },
    "bytedance/seedance-2.5": {
        "per_sec": 0.119,
        "flat_usd": None,
        "market_per_sec": 0.470,
        "market_flat": None,
        "allowed_seconds": [5, 10, 15, 20, 25, 30],
        "resolution": "720p",
        "max_images": 1,
        "free_trial": False,
    },
    "kuaishou/kling-4.5-preview": {
        "per_sec": 0.039,
        "flat_usd": None,
        "market_per_sec": 0.066,
        "market_flat": None,
        "allowed_seconds": [5, 10],
        "resolution": "480p",
        "max_images": 2,
        "free_trial": False,
    },
    "kuaishou/kling-4.5-preview-1080p": {
        "per_sec": 0.179,
        "flat_usd": None,
        "market_per_sec": 0.246,
        "market_flat": None,
        "allowed_seconds": [5, 10, 15, 20, 30, 45],
        "resolution": "1080p",
        "max_images": 2,
        "free_trial": False,
    },
}

MODEL_CHOICES: List[str] = list(MODEL_SPECS.keys())
ASPECT_RATIO_CHOICES: List[str] = ["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]


def _check_comfy_interrupt() -> None:
    try:
        import comfy.model_management as mm  # type: ignore

        mm.throw_exception_if_processing_interrupted()
    except ImportError:
        return


def _make_progress_bar(total: int = 100) -> Any:
    try:
        import comfy.utils  # type: ignore

        return comfy.utils.ProgressBar(total)
    except ImportError:
        return None


def _resolve_output_dir(override_dir: Optional[str] = None) -> pathlib.Path:
    if override_dir:
        p = pathlib.Path(override_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p
    try:
        import folder_paths  # type: ignore

        out = pathlib.Path(folder_paths.get_output_directory())
        out.mkdir(parents=True, exist_ok=True)
        return out
    except ImportError:
        out = pathlib.Path(tempfile.gettempdir()) / "comfyui_aimodelrouter_out"
        out.mkdir(parents=True, exist_ok=True)
        return out


def _sanitize_prefix(prefix: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (prefix or "aimodelrouter").strip())
    return cleaned.strip("._-")[:64] or "aimodelrouter"


def _resolve_api_key(widget_key: str) -> str:
    # Prefer AIMODELROUTER_API_KEY env var so workflow JSON exports never leak secrets!
    raw = (widget_key or "").strip() or os.environ.get("AIMODELROUTER_API_KEY", "").strip()
    if not raw:
        raise RuntimeError(
            "Missing AI Model Router API key. Claim a free amr_live_... key with $1.00 "
            f"welcome credit (no card required) at {SIGNUP_KEY_URL} and set "
            "AIMODELROUTER_API_KEY in your environment (or paste into api_key)."
        )
    return raw


def _redact_secrets(msg: str, api_key: str) -> str:
    out = msg or ""
    if api_key and len(api_key) >= 6:
        out = out.replace(api_key, "amr_***REDACTED***")
    out = re.sub(r"amr_(?:live|test)_[A-Za-z0-9_-]+", "amr_***REDACTED***", out)
    return out


def _normalize_duration_for_model(model_id: str, requested_seconds: int) -> int:
    spec = MODEL_SPECS.get(model_id)
    if not spec:
        return max(4, min(45, int(requested_seconds)))
    allowed: List[int] = spec["allowed_seconds"]
    if requested_seconds in allowed:
        return requested_seconds
    return min(allowed, key=lambda s: abs(s - requested_seconds))


def _encode_rgb_rows_as_png_bytes(width: int, height: int, rgb_rows: List[bytes]) -> bytes:
    """100% pure-Python stdlib PNG encoder (zlib + struct) fallback when Pillow/numpy are absent."""
    import struct
    import zlib

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw_scanlines = b"".join(b"\x00" + row for row in rgb_rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw_scanlines, 6))
        + _chunk(b"IEND", b"")
    )


def _image_tensor_to_jpeg_data_uri(image_tensor: Any) -> str:
    """
    Convert a ComfyUI IMAGE tensor ([B, H, W, C] float32 in 0..1), numpy array, PIL Image,
    data-URI string, or pure-Python nested list into a compact JPEG/PNG data URI.
    """
    if isinstance(image_tensor, str) and image_tensor.startswith("data:image/"):
        return image_tensor

    try:
        from PIL import Image  # Standard inside ComfyUI
        import numpy as np  # Standard inside ComfyUI

        arr: Any = image_tensor
        if hasattr(arr, "detach"):
            arr = arr.detach().cpu().numpy()
        arr = np.asarray(arr)
        if arr.ndim == 4:
            arr = arr[0]
        if arr.ndim != 3:
            raise ValueError(f"Expected IMAGE tensor with shape [B,H,W,C] or [H,W,C], got {arr.shape}")
        if arr.shape[-1] == 4:
            arr = arr[..., :3]
        arr_u8 = np.clip(np.rint(arr * 255.0), 0, 255).astype(np.uint8)
        pil_img = Image.fromarray(arr_u8)
        if pil_img.mode != "RGB":
            pil_img = pil_img.convert("RGB")

        max_edge = max(pil_img.width, pil_img.height)
        if max_edge > 1920:
            scale = 1920.0 / float(max_edge)
            new_w = max(64, int(round((pil_img.width * scale) / 2.0) * 2))
            new_h = max(64, int(round((pil_img.height * scale) / 2.0) * 2))
            resample = getattr(Image, "Resampling", Image).LANCZOS
            pil_img = pil_img.resize((new_w, new_h), resample)

        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", quality=90, optimize=True)
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{encoded}"
    except ImportError:
        grid = image_tensor[0] if isinstance(image_tensor, list) and len(image_tensor) > 0 and isinstance(image_tensor[0], list) and len(image_tensor[0]) > 0 and isinstance(image_tensor[0][0], list) and len(image_tensor[0][0]) > 0 and isinstance(image_tensor[0][0][0], list) else image_tensor
        h = len(grid)
        w = len(grid[0]) if h > 0 else 0
        if h <= 0 or w <= 0:
            raise ValueError("Empty image grid")
        rows: List[bytes] = []
        for row in grid:
            b_row = bytearray()
            for px in row:
                for c_idx in range(3):
                    val = float(px[c_idx])
                    b_row.append(max(0, min(255, int(round(val * 255.0)))))
            rows.append(bytes(b_row))
        png_bytes = _encode_rgb_rows_as_png_bytes(w, h, rows)
        return f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"


def _decode_mp4_preview_frames(mp4_path: pathlib.Path, max_frames: int = 24) -> Any:
    """
    Best-effort decode up to `max_frames` evenly sampled RGB frames as a ComfyUI
    IMAGE tensor ([N, H, W, C] float32 in 0..1). Falls back cleanly if PyAV/cv2/numpy
    are unavailable.
    """
    try:
        import numpy as np
    except ImportError:
        return [[[[0.08, 0.08, 0.08] for _ in range(16)] for _ in range(9)]]

    frames_rgb: List[Any] = []
    try:
        import av  # type: ignore

        with av.open(str(mp4_path)) as container:
            stream = next((s for s in container.streams if s.type == "video"), None)
            if stream is not None:
                raw_frames = []
                for frame in container.decode(stream):
                    raw_frames.append(frame.to_ndarray(format="rgb24"))
                    if len(raw_frames) >= max_frames * 4:
                        break
                if raw_frames:
                    step = max(1, len(raw_frames) // max(1, max_frames))
                    frames_rgb = raw_frames[::step][:max_frames]
    except Exception:
        frames_rgb = []

    if not frames_rgb:
        try:
            import cv2  # type: ignore

            cap = cv2.VideoCapture(str(mp4_path))
            try:
                total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                step = max(1, total // max(1, max_frames)) if total > 0 else 1
                idx = 0
                while len(frames_rgb) < max_frames:
                    ok, bgr = cap.read()
                    if not ok:
                        break
                    if idx % step == 0:
                        frames_rgb.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                    idx += 1
            finally:
                cap.release()
        except Exception:
            frames_rgb = []

    if not frames_rgb:
        # Clean 1-frame dark slate fallback so headless/minimal Python never crashes
        arr_f32 = np.zeros((1, 360, 640, 3), dtype=np.float32) + 0.08
    else:
        arr_f32 = np.stack(frames_rgb, axis=0).astype(np.float32) / 255.0

    try:
        import torch  # type: ignore

        return torch.from_numpy(arr_f32)
    except ImportError:
        return arr_f32


def _format_http_error(status: int, raw_body: str, api_key: str) -> str:
    safe_body = _redact_secrets(raw_body, api_key)
    detail = ""
    try:
        parsed = json.loads(safe_body)
        err = parsed.get("error") if isinstance(parsed, dict) else None
        if isinstance(err, dict) and err.get("message"):
            detail = str(err["message"])
        elif isinstance(parsed, dict) and parsed.get("message"):
            detail = str(parsed["message"])
    except Exception:
        detail = safe_body[:260]

    if status == 401:
        return (
            f"AI Model Router HTTP 401 (Invalid or missing API key). "
            f"Claim your free amr_live_... key ($1.00 welcome credit, no card) at: {SIGNUP_KEY_URL}"
            + (f" | Gateway detail: {detail}" if detail else "")
        )
    if status == 402:
        return (
            f"AI Model Router HTTP 402 ($0.00 charged on this attempt). "
            f"Unlock all 13 watermark-free 720p & 1080p video models (save 60%-89% vs Fal.ai) "
            f"with $10 PAYG (valid 12 months, zero subscription) at: {TOPUP_UNLOCK_URL}"
            + (f" | Gateway detail: {detail}" if detail else "")
        )
    return f"AI Model Router HTTP {status}: {detail or safe_body[:260]}"


class AIModelRouterVideoGenerator:
    """
    Async T2V / I2V / 2-Keyframe Video Generator node for AI Model Router.
    """

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        return {
            "required": {
                "model": (MODEL_CHOICES, {"default": "kuaishou/kling-4.0-flash"}),
                "prompt": (
                    "STRING",
                    {
                        "multiline": True,
                        "default": "Cinematic neon Tokyo street market in light rain, sizzling wok fire and ambient rain Foley audio",
                    },
                ),
                "seconds": ("INT", {"default": 5, "min": 4, "max": 45, "step": 1}),
                "aspect_ratio": (ASPECT_RATIO_CHOICES, {"default": "16:9"}),
                "generate_audio": ("BOOLEAN", {"default": True}),
                "seed": ("INT", {"default": 1, "min": 0, "max": 2147483647}),
                "filename_prefix": ("STRING", {"default": "aimodelrouter_video"}),
            },
            "optional": {
                "start_image": ("IMAGE",),
                "end_image": ("IMAGE",),
                "api_key": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": False,
                        "placeholder": "Leave blank to use AIMODELROUTER_API_KEY env var",
                    },
                ),
                "custom_model_id": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": False,
                        "placeholder": "Optional model slug override",
                    },
                ),
                "max_preview_frames": ("INT", {"default": 16, "min": 1, "max": 64}),
            },
        }

    RETURN_TYPES = ("IMAGE", "STRING", "STRING", "STRING")
    RETURN_NAMES = ("preview_frames", "mp4_filepath", "video_url", "billing_receipt_json")
    FUNCTION = "generate_video"
    OUTPUT_NODE = True
    CATEGORY = "AI Model Router/Video"

    def __init__(
        self,
        urlopen_fn: Any = None,
        output_dir_override: Optional[str] = None,
        poll_interval_sec: float = 4.0,
    ) -> None:
        self._urlopen = urlopen_fn or urllib.request.urlopen
        self._output_dir_override = output_dir_override
        self._poll_interval_sec = poll_interval_sec

    def _json_request(
        self,
        method: str,
        url: str,
        api_key: str,
        payload: Optional[Dict[str, Any]] = None,
        extra_headers: Optional[Dict[str, str]] = None,
        timeout: int = 45,
    ) -> Dict[str, Any]:
        headers: Dict[str, str] = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": f"comfyui-aimodelrouter/{VERSION}",
            "X-Client": f"comfyui-aimodelrouter/{VERSION}",
        }
        if extra_headers:
            headers.update(extra_headers)
        data_bytes: Optional[bytes] = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data_bytes = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
        try:
            with self._urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as err:
            raw_err = ""
            try:
                raw_err = err.read().decode("utf-8", "replace")
            except Exception:
                raw_err = str(err)
            raise RuntimeError(_format_http_error(err.code, raw_err, api_key)) from None
        except Exception as exc:
            raise RuntimeError(
                f"AI Model Router network error: {_redact_secrets(str(exc), api_key)}"
            ) from None

    def _download_mp4_atomic(self, video_url: str, dest_path: pathlib.Path, api_key: str) -> None:
        if not video_url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            raise RuntimeError("Refusing to download video from non-HTTPS URL.")
        req = urllib.request.Request(
            video_url,
            headers={
                "User-Agent": f"comfyui-aimodelrouter/{VERSION}",
                "X-Client": f"comfyui-aimodelrouter/{VERSION}",
            },
            method="GET",
        )
        tmp_fd, tmp_name = tempfile.mkstemp(
            prefix=".tmp_amr_", suffix=".mp4", dir=str(dest_path.parent)
        )
        os.close(tmp_fd)
        tmp_path = pathlib.Path(tmp_name)
        try:
            with self._urlopen(req, timeout=120) as resp, open(tmp_path, "wb") as out_f:
                while True:
                    _check_comfy_interrupt()
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    out_f.write(chunk)
            os.replace(str(tmp_path), str(dest_path))
        except Exception as exc:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except Exception:
                pass
            raise RuntimeError(
                f"Failed to download rendered MP4: {_redact_secrets(str(exc), api_key)}"
            ) from None

    def generate_video(
        self,
        model: str,
        prompt: str,
        seconds: int = 5,
        aspect_ratio: str = "16:9",
        generate_audio: bool = True,
        seed: int = 1,
        filename_prefix: str = "aimodelrouter_video",
        start_image: Any = None,
        end_image: Any = None,
        api_key: str = "",
        custom_model_id: str = "",
        max_preview_frames: int = 16,
    ) -> Tuple[Any, str, str, str]:
        resolved_key = _resolve_api_key(api_key)
        target_model = (custom_model_id or "").strip() or model
        clean_prompt = (prompt or "").strip()
        if len(clean_prompt) < 2 and start_image is None:
            raise ValueError("Provide a scene prompt or connect a start_image tensor.")
        if end_image is not None and start_image is None:
            raise ValueError("Connect start_image when providing an end_image keyframe.")

        effective_seconds = _normalize_duration_for_model(target_model, int(seconds))
        base_url = os.environ.get("AIMODELROUTER_BASE_URL", DEFAULT_API_BASE).rstrip("/")
        if base_url.endswith("/v1"):
            base_url = base_url[:-3]

        payload: Dict[str, Any] = {
            "model": target_model,
            "prompt": clean_prompt or "Smooth cinematic motion with synchronized ambient audio.",
            "seconds": effective_seconds,
            "aspect_ratio": aspect_ratio,
        }
        if target_model.startswith("google/veo-3.1"):
            payload["generate_audio"] = bool(generate_audio)

        if start_image is not None:
            payload["image_url"] = _image_tensor_to_jpeg_data_uri(start_image)
        if end_image is not None:
            spec = MODEL_SPECS.get(target_model)
            if spec and int(spec.get("max_images", 1)) < 2:
                raise ValueError(
                    f"Model '{target_model}' supports 1 start_image only. "
                    "Switch to 'kuaishou/kling-4.0-flash', 'google/veo-3.1-lite', "
                    "'google/veo-3.1-lite-1080p', or 'kuaishou/kling-4.5-preview-1080p' "
                    "for 2-frame start+end keyframe transitions."
                )
            payload["end_image_url"] = _image_tensor_to_jpeg_data_uri(end_image)

        start_img_hash = (
            hashlib.sha256(str(payload.get("image_url", "")).encode("utf-8")).hexdigest()[:16]
            if "image_url" in payload
            else "none"
        )
        end_img_hash = (
            hashlib.sha256(str(payload.get("end_image_url", "")).encode("utf-8")).hexdigest()[:16]
            if "end_image_url" in payload
            else "none"
        )
        idem_seed = hashlib.sha256(
            f"{target_model}:{effective_seconds}:{aspect_ratio}:{generate_audio}:{seed}:{start_img_hash}:{end_img_hash}:{clean_prompt[:240]}:{int(time.time() // 30)}".encode(
                "utf-8"
            )
        ).hexdigest()[:28]

        pbar = _make_progress_bar(100)
        if pbar:
            pbar.update_absolute(5)

        submit_data = self._json_request(
            "POST",
            f"{base_url}/v1/videos/generations",
            resolved_key,
            payload=payload,
            extra_headers={"Idempotency-Key": f"comfyui-{idem_seed}"},
            timeout=45,
        )

        task_id = str(submit_data.get("task_id") or "")
        if not task_id:
            raise RuntimeError("Gateway did not return a task_id ($0.00 charged).")

        final_data = submit_data
        started = time.monotonic()
        while str(final_data.get("status", "")).lower() in ("queued", "processing", "submitting"):
            _check_comfy_interrupt()
            if time.monotonic() - started > 2700:
                raise RuntimeError(
                    f"Video task {task_id} exceeded 45-minute timeout (gateway auto-refunds 100%)."
                )
            time.sleep(self._poll_interval_sec)
            _check_comfy_interrupt()
            final_data = self._json_request(
                "GET",
                f"{base_url}/v1/videos/generations/{task_id}",
                resolved_key,
                timeout=30,
            )
            prog = int(final_data.get("progress") or 15)
            if pbar:
                pbar.update_absolute(max(8, min(95, prog)))

        status_lower = str(final_data.get("status", "")).lower()
        if status_lower != "succeeded" or not final_data.get("video_url"):
            err_obj = final_data.get("error") if isinstance(final_data.get("error"), dict) else {}
            err_msg = _redact_secrets(
                str(err_obj.get("message") or final_data.get("message") or "Render failed ($0.00 charged)."),
                resolved_key,
            )
            raise RuntimeError(f"AI Model Router task {task_id} {status_lower}: {err_msg}")

        video_url = str(final_data["video_url"])
        out_dir = _resolve_output_dir(self._output_dir_override)
        safe_prefix = _sanitize_prefix(filename_prefix)
        short_task = re.sub(r"[^A-Za-z0-9_-]", "", task_id)[-16:] or str(int(time.time()))
        mp4_path = out_dir / f"{safe_prefix}_{short_task}.mp4"
        self._download_mp4_atomic(video_url, mp4_path, resolved_key)

        if pbar:
            pbar.update_absolute(100)

        preview_tensor = _decode_mp4_preview_frames(mp4_path, max_frames=int(max_preview_frames))
        receipt = {
            "task_id": task_id,
            "model": final_data.get("model", target_model),
            "seconds": final_data.get("seconds", effective_seconds),
            "resolution": final_data.get("resolution"),
            "charged_usd": final_data.get("charged_usd", 0),
            "is_prebuilt_sample": bool(final_data.get("is_prebuilt_sample", False)),
            "saved_mp4": str(mp4_path),
        }
        return (preview_tensor, str(mp4_path), video_url, json.dumps(receipt, indent=2))


class AIModelRouterPriceEstimator:
    """
    $0 Offline Cost & Fal.ai Savings Estimator node so ComfyUI creators can preview
    exact per-clip and batch USD spend before queuing paid renders.
    """

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        return {
            "required": {
                "model": (MODEL_CHOICES, {"default": "kuaishou/kling-4.0-flash"}),
                "seconds": ("INT", {"default": 5, "min": 4, "max": 45, "step": 1}),
                "clip_count": ("INT", {"default": 10, "min": 1, "max": 10000, "step": 1}),
            }
        }

    RETURN_TYPES = ("FLOAT", "FLOAT", "STRING")
    RETURN_NAMES = ("our_total_usd", "saved_vs_fal_usd", "summary_text")
    FUNCTION = "estimate"
    CATEGORY = "AI Model Router/Video"

    def estimate(self, model: str, seconds: int = 5, clip_count: int = 10) -> Tuple[float, float, str]:
        spec = MODEL_SPECS.get(model, MODEL_SPECS["kuaishou/kling-4.0-flash"])
        eff_sec = _normalize_duration_for_model(model, int(seconds))
        count = max(1, int(clip_count))

        if spec["flat_usd"] is not None:
            our_clip = float(spec["flat_usd"])
            mkt_clip = float(spec["market_flat"] or our_clip)
        else:
            our_clip = float(spec["per_sec"]) * eff_sec
            mkt_clip = float(spec["market_per_sec"] or spec["per_sec"]) * eff_sec

        our_total = round(our_clip * count, 4)
        mkt_total = round(mkt_clip * count, 4)
        saved_usd = round(max(0.0, mkt_total - our_total), 4)
        pct = int(round((saved_usd / mkt_total) * 100)) if mkt_total > 0 else 0
        trial_tag = "Yes ($1.00 Free Welcome Credit)" if spec["free_trial"] and eff_sec == 5 else "Paid ($10+ PAYG)"
        summary = (
            f"{count}x {eff_sec}s {spec['resolution']} on {model}: "
            f"${our_total:.2f} USD on AI Model Router vs ${mkt_total:.2f} on Fal.ai "
            f"(Save ${saved_usd:.2f} / -{pct}%). 5s Free Trial Eligible: {trial_tag}."
        )
        return (our_total, saved_usd, summary)


NODE_CLASS_MAPPINGS = {
    "AIModelRouterVideoGenerator": AIModelRouterVideoGenerator,
    "AIModelRouterPriceEstimator": AIModelRouterPriceEstimator,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "AIModelRouterVideoGenerator": "AI Model Router · Video Generator (Seedance 2.6 / Kling 4.0 / Veo 3.1)",
    "AIModelRouterPriceEstimator": "AI Model Router · Video Cost & Savings Estimator ($0 Offline)",
}
