# ComfyUI-AIModelRouter — Seedance 2.6, Kling 4.0 ($0.035/s) & Google Veo 3.1 ($0.22) Nodes

[![Website](https://img.shields.io/badge/Website-aimodelrouter.ai-0071e3)](https://aimodelrouter.ai/?utm_source=comfyui_node)
[![Free Trial](https://img.shields.io/badge/Free%20Trial-1%20Web%20%2B%205%20API%20Calls%20(No%20Card)-059669)](https://aimodelrouter.ai/dashboard?utm_source=comfyui_node)
[![Pricing](https://img.shields.io/badge/Save%20vs%20Public%20List-Up%20to%2089%25%20OFF-10b981)](https://aimodelrouter.ai/pricing?utm_source=comfyui_node)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)

Zero-dependency **ComfyUI** custom nodes for generating synchronized native-audio AI videos and 4K `32-bit RGBA` / C2PA images across **31 live production SKUs** (`22` video + `9` image, including **Seedance 2.6**, **Kling 4.0/4.5**, **Google Veo 3.1 Lite**, **MiniMax Hailuo H3**, **xAI Grok Imagine**, **Meta Muse 2.0**, **Alibaba HappyWan**, **Nano Banana 3**, **Seedream 5.5**, and **BFL FLUX**) through **[AI Model Router](https://aimodelrouter.ai/?utm_source=comfyui_node)** — saving **up to 89%** below official & Fal.ai public list rates (`verified 2027-01-02`) while charging **$0.00** on failed or timed-out jobs.

- **Zero Extra `pip` Dependencies**: Uses Python's standard `urllib.request` + ComfyUI's built-in `torch` / `numpy` / `Pillow` runtime. Drops cleanly into any ComfyUI Desktop, Portable (Windows), Linux, or macOS setup without breaking existing environments.
- **Text-to-Video (T2V), Image-to-Video (I2V), & 2-Frame Start+End Keyframes**: Pipe any ComfyUI `IMAGE` output (`LoadImage`, `KSampler`, `Flux`, `SDXL`) directly into `start_image` (and optional `end_image` on Kling 4.0/4.5 & Google Veo 3.1 Lite at `$0` surcharge).
- **Safe API-Key Handling**: Reads `AIMODELROUTER_API_KEY` from your environment when the `api_key` widget is left blank so exported ComfyUI workflow `.json` / `.png` files never leak your key.
- **Start Free (1 Web Preview + 5 Free External API Test Calls · No Card Required)**: Claim an `amr_live_...` key at **[aimodelrouter.ai/dashboard](https://aimodelrouter.ai/dashboard?utm_source=comfyui_node)** — ComfyUI node requests automatically draw from your **5 free external API test calls** (`1K` image = `1` call, `5s` clip on `Kling 4.0 Flash`, `Seedance 2.5 Flash`, or `Hailuo H3 480p` = `2` calls).

---

## Live Video Pricing Comparison (PAYG 1:1 & Monthly Plans)

| Model Slug | Resolution & Audio | Fal.ai Market Rate | AI Model Router PAYG | Scale Plan | You Save |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `kuaishou/kling-4.0-flash` | 720p + Stereo Audio (1–2 Keyframes) | `$0.094/s` | **`$0.035/s`** (`$0.175`/5s) | `$0.0241/s` | **63%–74%** |
| `bytedance/seedance-2.6-flash` | 720p Fast + Stereo Audio | `$0.200/s` | **`$0.079/s`** (`$0.395`/5s) | `$0.054/s` | **61%–73%** |
| `bytedance/seedance-2.6-flash-batch` | 720p Async Batch + Audio | `$0.200/s` | **`$0.059/s`** | `$0.041/s` | **71%–80%** |
| `bytedance/seedance-2.6` | 720p Cinema + Lip-Sync Audio | `$0.500/s` | **`$0.139/s`** | `$0.096/s` | **72%–81%** |
| `bytedance/seedance-2.6-1080p-short` | True 1920×1080 (5–15s Flat) | `$18.08`/clip | **`$3.99`/clip** | `$2.75`/clip | **78%–85%** |
| `bytedance/seedance-2.6-1080p-long` | True 1920×1080 (20–30s Flat) | `$36.15`/clip | **`$5.99`/clip** | `$4.13`/clip | **83%–89%** |
| `google/veo-3.1-lite` | 720p 8s + 1–2 Keyframes (Audio/Silent) | `$0.40`/8s | **`$0.22`/8s** | `$0.152`/8s | **45%–62%** |
| `google/veo-3.1-lite-1080p` | True 1080p 8s + 1–2 Keyframes | `$0.64`/8s | **`$0.34`/8s** | `$0.234`/8s | **47%–63%** |
| `kuaishou/kling-4.5-preview-1080p` | True 1080p (4–45s Long-Take) | `$0.246/s` | **`$0.179/s`** | `$0.123/s` | **27%–50%** |

Full interactive calculator & live rate table: **[aimodelrouter.ai/pricing](https://aimodelrouter.ai/pricing?utm_source=comfyui_node)**

---

## Installation

### Option A: ComfyUI-Manager (Git URL)
1. Open **ComfyUI-Manager** → **Install via Git URL**.
2. Paste:
   ```text
   https://github.com/aimodelrouter/ComfyUI-AIModelRouter.git
   ```
3. Restart ComfyUI.

### Option B: Manual Clone (Zero `pip install` Needed)
```bash
cd ComfyUI/custom_nodes
git clone https://github.com/aimodelrouter/ComfyUI-AIModelRouter.git
```
Restart ComfyUI — no additional packages are required.

---

## Quickstart & Authentication

1. Get your `amr_live_...` API key (includes **1 free Web Studio preview + 5 free external API test calls, no card required**) at **[aimodelrouter.ai/dashboard](https://aimodelrouter.ai/dashboard?utm_source=comfyui_node)**.
2. Set the environment variable before starting ComfyUI (recommended so exported workflows stay secret-free):
   ```bash
   export AIMODELROUTER_API_KEY="amr_live_YOUR_KEY"
   ```
   *(Windows PowerShell: `$env:AIMODELROUTER_API_KEY="amr_live_YOUR_KEY"` — or paste directly into the optional `api_key` widget.)*

---

## Production Workflows

Three complete pipelines in [`workflows/`](./workflows/). Each opens with a note that shows the cost and what the free credit covers. List rates are Fal.ai prices.

| Workflow | What it makes | Cost | List rate |
| :--- | :--- | :---: | :---: |
| **[`01-ai-short-drama-seedance-2-6-native-audio-multi-shot.json`](./workflows/01-ai-short-drama-seedance-2-6-native-audio-multi-shot.json)** | One 30s 1080p episode: a Nano Banana 3 character still, then three Seedance 2.6 shots with spoken dialogue | **`$6.02`** | `$36.30` |
| **[`02-ecommerce-nano-banana-3-4k-rgba-to-veo-3-1-product-ad.json`](./workflows/02-ecommerce-nano-banana-3-4k-rgba-to-veo-3-1-product-ad.json)** | A 4K transparent product cutout, then an 8s Veo 3.1 Lite ad | **`$0.259`** | `$0.70` |
| **[`03-faceless-shorts-kling-4-0-flash-batch-9x16.json`](./workflows/03-faceless-shorts-kling-4-0-flash-batch-9x16.json)** | Three 5s vertical Kling 4.0 Flash clips with stereo sound | **`$0.525`** | `$1.41` |

Your **5 free external API test calls** cover up to five `1K` images (`Nano Banana 3`, `GPT-Image 2.6`, or `Seedream 5.5`), or one `5s` clip (`Kling 4.0 Flash`, `Seedance 2.5 Flash`, or `Hailuo H3 480p`) plus three `1K` images. Unlock full production limits (`120 RPM`, `2K/4K` & `1080p`) with a one-time `$5.00` developer unlock after your first API `200 OK`, or `$9` Card / `$5` USDC PAYG.

## Single-Node Examples

Drag any JSON file from [`example_workflows/`](./example_workflows/) straight onto the ComfyUI canvas:

1. **[`seedance_2_6_native_audio_t2v.json`](./example_workflows/seedance_2_6_native_audio_t2v.json)** — ByteDance Seedance 2.6 Flash Text-to-Video with synchronized stereo Foley & dialogue (`$0.395` for 5s) + `$0` offline Cost Estimator node.
2. **[`kling_4_0_flash_i2v_keyframe.json`](./example_workflows/kling_4_0_flash_i2v_keyframe.json)** — Kuaishou Kling 4.0 Flash Image-to-Video (`LoadImage` → `AIModelRouterVideoGenerator` at `$0.035/s` = `$0.175` per 5s clip).
3. **[`veo_3_1_lite_first_last_keyframe.json`](./example_workflows/veo_3_1_lite_first_last_keyframe.json)** — Google Veo 3.1 Lite 8-second Start+End 2-Keyframe camera transition (`$0.22` flat 720p / `$0.34` True 1080p, `$0` extra for 2 keyframes).

### Node Outputs (`AIModelRouterVideoGenerator`)
- `preview_frames` (`IMAGE`): Decoded RGB frame batch `[N, H, W, C]` ready for `PreviewImage` / `SaveAnimatedWEBP` / downstream ControlNet nodes.
- `mp4_filepath` (`STRING`): Local path to the full-bitrate H.264/HEVC + stereo AAC `.mp4` saved in ComfyUI's `output/` folder.
- `video_url` (`STRING`): Signed 1-hour HTTPS MP4 stream URL.
- `billing_receipt_json` (`STRING`): Auditable JSON receipt (`task_id`, `model`, `seconds`, `charged_usd`).

### Image Node (`AIModelRouterImageGenerator`)

| Model | Resolutions (price per image) | Transparent background |
| :--- | :--- | :---: |
| `google/nano-banana-3` | 1K `$0.019` · 2K `$0.025` · 4K `$0.039` | Yes |
| `openai/gpt-image-2.6` | 1K `$0.009` · 2K `$0.027` | Yes |
| `bytedance/seedream-5.5` | 1K `$0.020` · 2K `$0.035` · 3K `$0.045` | No |
| `meta/muse-image-2.0` | 1K `$0.0074` · 2K `$0.0079` | No |

- Connect `reference_image` to edit a picture; leave it empty for text-to-image. Seedream adds `$0.008` for the reference image.
- `image` (`IMAGE`): RGB, with transparent areas on white. Connect it to `start_image` on the video node to use it as the first frame.
- `mask` (`MASK`): 1 where the picture is transparent, the same convention as `LoadImage`.
- `billing_receipt_json` (`STRING`): `charged_usd`, size and the path of the saved file. That file is the original download, so its transparency and any C2PA manifest are kept.

---

## Support & Documentation

- **API Quickstart & OpenAPI 3.1**: [https://aimodelrouter.ai/docs](https://aimodelrouter.ai/docs?utm_source=comfyui_node)
- **MP4 C2PA & Bitrate Authenticity Inspector**: [https://aimodelrouter.ai/tools/ai-video-c2pa-provenance-and-cost-auditor](https://aimodelrouter.ai/tools/ai-video-c2pa-provenance-and-cost-auditor?utm_source=comfyui_node)
- **Support**: `support@aimodelrouter.ai`
