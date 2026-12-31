import io
import json
import os
import pathlib
import tempfile
import unittest
import urllib.error

try:
    import numpy as _np  # type: ignore
except ImportError:
    _np = None

from nodes import (
    AIModelRouterPriceEstimator,
    AIModelRouterVideoGenerator,
    NODE_CLASS_MAPPINGS,
    SIGNUP_KEY_URL,
    TOPUP_UNLOCK_URL,
)


class _FakeHTTPResponse:
    def __init__(self, body_bytes: bytes, status: int = 200) -> None:
        self._buf = io.BytesIO(body_bytes)
        self.status = status

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class ComfyUIAIModelRouterTests(unittest.TestCase):
    def test_node_mappings_and_example_workflows_valid_json(self) -> None:
        self.assertIn("AIModelRouterVideoGenerator", NODE_CLASS_MAPPINGS)
        self.assertIn("AIModelRouterPriceEstimator", NODE_CLASS_MAPPINGS)

        wf_dir = pathlib.Path(__file__).resolve().parent.parent / "example_workflows"
        wf_files = sorted(wf_dir.glob("*.json"))
        self.assertEqual(len(wf_files), 3)
        for wf in wf_files:
            raw = wf.read_text(encoding="utf-8")
            self.assertNotIn("amr_live_", raw, f"{wf.name} must contain zero API keys")
            data = json.loads(raw)
            self.assertTrue(isinstance(data.get("nodes"), list) and len(data["nodes"]) >= 3)

    def test_offline_price_estimator(self) -> None:
        est = AIModelRouterPriceEstimator()
        total_usd, saved_usd, summary = est.estimate("kuaishou/kling-4.0-flash", 5, 10)
        self.assertAlmostEqual(total_usd, 1.75, places=3)
        self.assertAlmostEqual(saved_usd, 2.95, places=3)
        self.assertIn("Save $2.95", summary)

    def test_t2v_and_2frame_i2v_veo_autosnap_and_atomic_mp4_save(self) -> None:
        captured_requests = []

        def fake_urlopen(req, timeout=45):
            url = req.full_url
            headers = {k.lower(): v for k, v in req.header_items()}
            self.assertEqual(headers.get("user-agent"), "comfyui-aimodelrouter/1.0.0")
            self.assertEqual(headers.get("x-client"), "comfyui-aimodelrouter/1.0.0")
            captured_requests.append((req.get_method(), url, req.data))

            if req.get_method() == "POST" and url.endswith("/v1/videos/generations"):
                body = json.loads(req.data.decode("utf-8"))
                self.assertEqual(body["model"], "google/veo-3.1-lite")
                self.assertEqual(body["seconds"], 8, "Veo 3.1 auto-snaps 5s -> 8s")
                self.assertTrue(
                    str(body.get("image_url", "")).startswith(("data:image/jpeg;base64,", "data:image/png;base64,"))
                )
                self.assertTrue(
                    str(body.get("end_image_url", "")).startswith(("data:image/jpeg;base64,", "data:image/png;base64,"))
                )
                return _FakeHTTPResponse(
                    json.dumps({"task_id": "vid_amr_test123456", "status": "queued", "progress": 10}).encode()
                )
            if req.get_method() == "GET" and "/v1/videos/generations/vid_amr_test123456" in url:
                return _FakeHTTPResponse(
                    json.dumps(
                        {
                            "task_id": "vid_amr_test123456",
                            "status": "succeeded",
                            "progress": 100,
                            "charged_usd": 0.22,
                            "resolution": "720p",
                            "seconds": 8,
                            "video_url": "https://cdn.aimodelrouter.ai/v1/videos/files/vid_amr_test123456.mp4",
                        }
                    ).encode()
                )
            if req.get_method() == "GET" and url.endswith(".mp4"):
                return _FakeHTTPResponse(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")
            raise AssertionError(f"Unexpected URL: {url}")

        with tempfile.TemporaryDirectory() as tmpdir:
            node = AIModelRouterVideoGenerator(
                urlopen_fn=fake_urlopen,
                output_dir_override=tmpdir,
                poll_interval_sec=0.01,
            )
            if _np is not None:
                fake_img_start = _np.ones((1, 64, 96, 3), dtype=_np.float32) * 0.4
                fake_img_end = _np.ones((1, 64, 96, 3), dtype=_np.float32) * 0.8
            else:
                fake_img_start = [[[[0.4, 0.4, 0.4] for _ in range(96)] for _ in range(64)]]
                fake_img_end = [[[[0.8, 0.8, 0.8] for _ in range(96)] for _ in range(64)]]
            frames, mp4_path, video_url, receipt_json = node.generate_video(
                model="google/veo-3.1-lite",
                prompt="Transition from dawn to golden hour",
                seconds=5,
                aspect_ratio="16:9",
                generate_audio=True,
                seed=7,
                filename_prefix="veo_test",
                start_image=fake_img_start,
                end_image=fake_img_end,
                api_key="amr_test_secret_abc123456",
            )
            self.assertTrue(os.path.isfile(mp4_path))
            self.assertTrue(video_url.endswith(".mp4"))
            receipt = json.loads(receipt_json)
            self.assertEqual(receipt["charged_usd"], 0.22)
            self.assertEqual(len(captured_requests), 3)
            if hasattr(frames, "shape"):
                self.assertEqual(frames.shape[-1], 3)
            else:
                self.assertEqual(len(frames[0][0][0]), 3)

    def test_401_and_402_errors_emit_comfyui_utm_links_and_redact_key(self) -> None:
        secret_key = "amr_live_supersecret999888777"

        def fail_401(req, timeout=45):
            raise urllib.error.HTTPError(
                req.full_url,
                401,
                "Unauthorized",
                hdrs=None,
                fp=io.BytesIO(f'{{"error":{{"message":"Bad token {secret_key}"}}}}'.encode()),
            )

        node_401 = AIModelRouterVideoGenerator(urlopen_fn=fail_401, poll_interval_sec=0.01)
        with self.assertRaises(RuntimeError) as ctx401:
            node_401.generate_video(
                model="kuaishou/kling-4.0-flash",
                prompt="Test 401",
                api_key=secret_key,
            )
        msg401 = str(ctx401.exception)
        self.assertIn(SIGNUP_KEY_URL, msg401)
        self.assertNotIn(secret_key, msg401, "Secret key must be redacted from error messages")

        def fail_402(req, timeout=45):
            raise urllib.error.HTTPError(
                req.full_url,
                402,
                "Payment Required",
                hdrs=None,
                fp=io.BytesIO(b'{"error":{"message":"Free preview limit reached"}}'),
            )

        node_402 = AIModelRouterVideoGenerator(urlopen_fn=fail_402, poll_interval_sec=0.01)
        with self.assertRaises(RuntimeError) as ctx402:
            node_402.generate_video(
                model="bytedance/seedance-2.6",
                prompt="Test 402",
                api_key=secret_key,
            )
        msg402 = str(ctx402.exception)
        self.assertIn(TOPUP_UNLOCK_URL, msg402)
        self.assertNotIn(secret_key, msg402)


if __name__ == "__main__":
    unittest.main()
