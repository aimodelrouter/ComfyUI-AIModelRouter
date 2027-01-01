"""
ComfyUI-AIModelRouter — Zero-Extra-Dependency Video & Image Generation Nodes.

Supports Text-to-Video (T2V), Image-to-Video (I2V), and 2-Frame Start+End Keyframe
transitions across ByteDance Seedance 2.6 / 2.5, Kuaishou Kling 4.0 / 4.5, and
Google Veo 3.1 Lite via https://api.aimodelrouter.ai/v1/videos/generations, plus
Nano Banana 3, GPT-Image 2.6, Seedream 5.5 and Muse Image 2.0 stills via /v1/images/*.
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

VERSION = "1.1.0"
DEFAULT_API_BASE = "https://api.aimodelrouter.ai"
SIGNUP_KEY_URL = "https://aimodelrouter.ai/?utm_source=comfyui_node_402"
CLAIM_HINT = f"Claim $1.00 free starter credit (no card) at {SIGNUP_KEY_URL}"
TOPUP_UNLOCK_URL = (
    "https://aimodelrouter.ai/dashboard?mode=payg&amount=9&utm_source=comfyui_node_402#billing"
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

IMAGE_MODEL_SPECS: Dict[str, Dict[str, Any]] = {
    "google/nano-banana-3": {
        "tiers": {"1K": 0.019, "2K": 0.025, "4K": 0.039},
        "ratios": ["1:1", "16:9", "9:16", "4:3", "3:4"],
        "transparent": True,
    },
    "openai/gpt-image-2.6": {
        "tiers": {"1K": 0.009, "2K": 0.027},
        "ratios": ["1:1", "3:2", "2:3"],
        "transparent": True,
    },
    "bytedance/seedream-5.5": {
        "tiers": {"1K": 0.020, "2K": 0.035, "3K": 0.045},
        "ratios": ["1:1", "16:9", "9:16", "4:3", "3:4"],
        "transparent": False,
    },
    "meta/muse-image-2.0": {
        "tiers": {"1K": 0.0074, "2K": 0.0079},
        "ratios": ["1:1", "16:9", "9:16", "4:3", "3:4"],
        "transparent": False,
    },
}
IMAGE_MODEL_CHOICES: List[str] = list(IMAGE_MODEL_SPECS.keys())
IMAGE_RESOLUTION_CHOICES: List[str] = ["1K", "2K", "3K", "4K"]
IMAGE_ASPECT_RATIO_CHOICES: List[str] = ["1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3"]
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
            f"Missing AI Model Router API key. {CLAIM_HINT} then set "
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


def _image_tensor_to_jpeg_data_uri(image_tensor: Any, max_edge_px: int = 1920) -> str:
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
        if max_edge > max_edge_px:
            scale = float(max_edge_px) / float(max_edge)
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
            f"{CLAIM_HINT}"
            + (f" | Gateway detail: {detail}" if detail else "")
        )
    if status == 402:
        return (
            f"AI Model Router HTTP 402 ($0.00 charged on this attempt). "
            f"{CLAIM_HINT} | Starter credit already used? Top up from $9 "
            f"(valid 12 months, zero subscription) at {TOPUP_UNLOCK_URL}"
            + (f" | Gateway detail: {detail}" if detail else "")
        )
    return f"AI Model Router HTTP {status}: {detail or safe_body[:260]}"


def _resolve_base_url() -> str:
    base_url = os.environ.get("AIMODELROUTER_BASE_URL", DEFAULT_API_BASE).rstrip("/")
    return base_url[:-3] if base_url.endswith("/v1") else base_url


class _GatewayClient:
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
        body: Optional[bytes] = None,
        content_type: str = "application/json",
    ) -> Dict[str, Any]:
        headers: Dict[str, str] = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": f"comfyui-aimodelrouter/{VERSION}",
            "X-Client": f"comfyui-aimodelrouter/{VERSION}",
        }
        if extra_headers:
            headers.update(extra_headers)
        data_bytes: Optional[bytes] = body
        if payload is not None:
            data_bytes = json.dumps(payload).encode("utf-8")
        if data_bytes is not None:
            headers["Content-Type"] = content_type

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

    def _download_atomic(self, media_url: str, dest_path: pathlib.Path, api_key: str) -> None:
        if not media_url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            raise RuntimeError("Refusing to download media from a non-HTTPS URL.")
        req = urllib.request.Request(
            media_url,
            headers={
                "User-Agent": f"comfyui-aimodelrouter/{VERSION}",
                "X-Client": f"comfyui-aimodelrouter/{VERSION}",
            },
            method="GET",
        )
        tmp_fd, tmp_name = tempfile.mkstemp(
            prefix=".tmp_amr_", suffix=dest_path.suffix, dir=str(dest_path.parent)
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
                f"Failed to download rendered media: {_redact_secrets(str(exc), api_key)}"
            ) from None


class AIModelRouterVideoGenerator(_GatewayClient):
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
        base_url = _resolve_base_url()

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
        self._download_atomic(video_url, mp4_path, resolved_key)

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


def _encode_multipart(fields: Dict[str, str], file_field: str, data_uri: str) -> Tuple[bytes, str]:
    """Encode text fields plus one data-URI image as multipart/form-data."""
    header, encoded = data_uri.split(",", 1)
    mime = header[len("data:"):].split(";", 1)[0]
    boundary = f"----amr{os.urandom(16).hex()}"
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        for name, value in fields.items()
    ]
    filename = "reference.png" if mime == "image/png" else "reference.jpg"
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
        f"Content-Type: {mime}\r\n\r\n".encode("utf-8")
        + base64.b64decode(encoded)
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("ascii"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _decode_image_and_mask(path: pathlib.Path) -> Tuple[Any, Any]:
    """
    Decode an image file into ComfyUI IMAGE [1,H,W,3] and MASK [1,H,W] floats in 0..1.

    Transparent pixels are placed on white in IMAGE, so it can feed a video node directly.
    MASK follows ComfyUI's LoadImage convention: 1.0 is transparent, 0.0 is opaque.
    """
    try:
        from PIL import Image  # Standard inside ComfyUI
        import numpy as np  # Standard inside ComfyUI
    except ImportError:
        raise RuntimeError(
            f"Image saved to {path}, but Pillow and numpy are needed to show it in ComfyUI."
        ) from None

    with Image.open(path) as img:
        rgba = np.asarray(img.convert("RGBA")).astype(np.float32) / 255.0
    alpha = rgba[..., 3:4]
    image = (rgba[..., :3] * alpha + (1.0 - alpha))[None, ...]
    mask = (1.0 - alpha[..., 0])[None, ...]
    try:
        import torch  # type: ignore

        return torch.from_numpy(image), torch.from_numpy(mask)
    except ImportError:
        return image, mask


class AIModelRouterImageGenerator(_GatewayClient):
    """
    Text-to-image and reference-image editing. Connect `image` straight into
    AIModelRouterVideoGenerator's `start_image` (first frame).
    """

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        return {
            "required": {
                "model": (IMAGE_MODEL_CHOICES, {"default": "google/nano-banana-3"}),
                "prompt": (
                    "STRING",
                    {
                        "multiline": True,
                        "default": "Studio product photo of a matte black ceramic mug, softbox lighting, crisp edges",
                    },
                ),
                "resolution": (IMAGE_RESOLUTION_CHOICES, {"default": "1K"}),
                "aspect_ratio": (IMAGE_ASPECT_RATIO_CHOICES, {"default": "16:9"}),
                "background": (["opaque", "transparent"], {"default": "opaque"}),
                "seed": ("INT", {"default": 1, "min": 0, "max": 2147483647}),
                "filename_prefix": ("STRING", {"default": "aimodelrouter_image"}),
            },
            "optional": {
                "reference_image": ("IMAGE",),
                "api_key": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": False,
                        "placeholder": "Leave blank to use AIMODELROUTER_API_KEY env var",
                    },
                ),
            },
        }

    RETURN_TYPES = ("IMAGE", "MASK", "STRING")
    RETURN_NAMES = ("image", "mask", "billing_receipt_json")
    FUNCTION = "generate_image"
    OUTPUT_NODE = True
    CATEGORY = "AI Model Router/Image"

    def generate_image(
        self,
        model: str,
        prompt: str,
        resolution: str = "1K",
        aspect_ratio: str = "16:9",
        background: str = "opaque",
        seed: int = 1,
        filename_prefix: str = "aimodelrouter_image",
        reference_image: Any = None,
        api_key: str = "",
    ) -> Tuple[Any, Any, str]:
        resolved_key = _resolve_api_key(api_key)
        spec = IMAGE_MODEL_SPECS.get(model)
        if spec is None:
            raise ValueError(f"Unknown image model '{model}'. Choose one of: {', '.join(IMAGE_MODEL_CHOICES)}.")
        # Refuse unsupported settings here instead of quietly rendering (and billing) something else
        if resolution not in spec["tiers"]:
            raise ValueError(f"'{model}' supports {', '.join(spec['tiers'])}, not {resolution}.")
        if aspect_ratio not in spec["ratios"]:
            raise ValueError(f"'{model}' supports aspect ratios {', '.join(spec['ratios'])}, not {aspect_ratio}.")
        if background == "transparent" and not spec["transparent"]:
            raise ValueError(
                f"'{model}' renders opaque images only. Use 'google/nano-banana-3' or "
                "'openai/gpt-image-2.6' for a transparent background."
            )
        clean_prompt = (prompt or "").strip()
        if not clean_prompt:
            raise ValueError("Provide an image prompt.")

        # Always asynchronous: a 4K render can outlast an HTTP proxy's response limit
        fields: Dict[str, Any] = {
            "model": model,
            "prompt": clean_prompt,
            "resolution": resolution,
            "aspect_ratio": aspect_ratio,
            "background": background,
            "async": True,
        }
        reference_uri = (
            _image_tensor_to_jpeg_data_uri(reference_image, max_edge_px=3072)
            if reference_image is not None
            else ""
        )
        idem = hashlib.sha256(
            json.dumps([fields, seed, reference_uri, int(time.time() // 30)]).encode("utf-8")
        ).hexdigest()[:28]
        headers = {"Idempotency-Key": f"comfyui-img-{idem}"}
        base_url = _resolve_base_url()

        pbar = _make_progress_bar(100)
        if pbar:
            pbar.update_absolute(5)

        if reference_uri:
            body, content_type = _encode_multipart(
                {k: "true" if v is True else str(v) for k, v in fields.items()}, "image", reference_uri
            )
            data = self._json_request(
                "POST",
                f"{base_url}/v1/images/edits",
                resolved_key,
                extra_headers=headers,
                timeout=120,
                body=body,
                content_type=content_type,
            )
        else:
            data = self._json_request(
                "POST",
                f"{base_url}/v1/images/generations",
                resolved_key,
                payload=fields,
                extra_headers=headers,
                timeout=120,
            )

        task_id = str(data.get("task_id") or "")
        if not task_id:
            raise RuntimeError("Gateway did not return a task_id ($0.00 charged).")

        started = time.monotonic()
        while str(data.get("status", "")).lower() in ("queued", "processing", "submitting"):
            elapsed = time.monotonic() - started
            if elapsed > 600:
                raise RuntimeError(
                    f"Image task {task_id} did not finish within 10 minutes. A failed render is refunded in full."
                )
            _check_comfy_interrupt()
            time.sleep(self._poll_interval_sec)
            _check_comfy_interrupt()
            data = self._json_request(
                "GET", f"{base_url}/v1/images/generations/{task_id}", resolved_key, timeout=30
            )
            if pbar:
                pbar.update_absolute(min(95, 10 + int(elapsed)))

        items = data.get("data") or []
        image_url = str(data.get("image_url") or (items[0].get("url") if items else "") or "")
        status = str(data.get("status", "")).lower()
        if status != "succeeded" or not image_url:
            err = data.get("error") if isinstance(data.get("error"), dict) else {}
            raise RuntimeError(
                f"AI Model Router task {task_id} {status}: "
                + _redact_secrets(str(err.get("message") or "Render failed ($0.00 charged)."), resolved_key)
            )

        mime = str(items[0].get("mime_type", "")) if items else ""
        ext = {"image/jpeg": ".jpg", "image/webp": ".webp"}.get(mime, ".png")
        short_task = re.sub(r"[^A-Za-z0-9_-]", "", task_id)[-16:]
        # The delivered file is kept byte for byte, so its alpha channel and any C2PA manifest survive
        saved = _resolve_output_dir(self._output_dir_override) / (
            f"{_sanitize_prefix(filename_prefix)}_{short_task}{ext}"
        )
        self._download_atomic(image_url, saved, resolved_key)
        if pbar:
            pbar.update_absolute(100)

        image, mask = _decode_image_and_mask(saved)
        receipt = {
            "task_id": task_id,
            "model": data.get("model", model),
            "resolution": data.get("resolution", resolution),
            "width": data.get("width"),
            "height": data.get("height"),
            "has_native_alpha": bool(data.get("has_native_alpha", False)),
            "charged_usd": data.get("charged_usd", 0),
            "saved_image": str(saved),
        }
        return (image, mask, json.dumps(receipt, indent=2))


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
        trial_tag = "Yes ($1.00 Free Welcome Credit)" if spec["free_trial"] and eff_sec == 5 else "Paid ($9+ PAYG)"
        summary = (
            f"{count}x {eff_sec}s {spec['resolution']} on {model}: "
            f"${our_total:.2f} USD on AI Model Router vs ${mkt_total:.2f} on Fal.ai "
            f"(Save ${saved_usd:.2f} / -{pct}%). 5s Free Trial Eligible: {trial_tag}."
        )
        return (our_total, saved_usd, summary)


NODE_CLASS_MAPPINGS = {
    "AIModelRouterImageGenerator": AIModelRouterImageGenerator,
    "AIModelRouterVideoGenerator": AIModelRouterVideoGenerator,
    "AIModelRouterPriceEstimator": AIModelRouterPriceEstimator,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "AIModelRouterImageGenerator": "AI Model Router · Image Generator (Nano Banana 3 / GPT-Image 2.6 / Seedream 5.5)",
    "AIModelRouterVideoGenerator": "AI Model Router · Video Generator (Seedance 2.6 / Kling 4.0 / Veo 3.1)",
    "AIModelRouterPriceEstimator": "AI Model Router · Video Cost & Savings Estimator ($0 Offline)",
}
