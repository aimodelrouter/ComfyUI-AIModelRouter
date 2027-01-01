import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
import urllib.error

try:
    import numpy as _np  # type: ignore
except ImportError:
    _np = None
try:
    from PIL import Image as _PILImage  # type: ignore
except ImportError:
    _PILImage = None

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nodes import (
    AIModelRouterImageGenerator,
    AIModelRouterPriceEstimator,
    AIModelRouterVideoGenerator,
    IMAGE_MODEL_SPECS,
    MODEL_SPECS,
    NODE_CLASS_MAPPINGS,
    SIGNUP_KEY_URL,
    TOPUP_UNLOCK_URL,
    VERSION,
)

CLAIM_TEXT = (
    "Claim $1.00 free starter credit (no card) at "
    "https://aimodelrouter.ai/?utm_source=comfyui_node_402"
)
PRODUCTION_WORKFLOWS = [
    "01-ai-short-drama-seedance-2-6-native-audio-multi-shot.json",
    "02-ecommerce-nano-banana-3-4k-rgba-to-veo-3-1-product-ad.json",
    "03-faceless-shorts-kling-4-0-flash-batch-9x16.json",
]
# Built into ComfyUI; everything else must come from NODE_CLASS_MAPPINGS
CORE_NODE_OUTPUTS = {"LoadImage": ["IMAGE", "MASK"], "PreviewImage": [], "Note": []}
CORE_NODE_INPUTS = {"PreviewImage": {"images": "IMAGE"}}
WIDGET_TYPES = {"INT": int, "FLOAT": (int, float), "STRING": str, "BOOLEAN": bool}


def _widget_specs(cls):
    """Widgets in the order ComfyUI saves them, including the extra control it adds after a seed."""
    out = []
    for group in cls.INPUT_TYPES().values():
        for name, spec in group.items():
            kind, opts = spec[0], (spec[1] if len(spec) > 1 else {})
            if isinstance(kind, list) or kind in WIDGET_TYPES:
                out.append((name, kind, opts))
                if name in ("seed", "noise_seed"):
                    out.append(("control_after_generate", ["fixed", "increment", "decrement", "randomize"], {}))
    return out


def _check_workflow(test, data):
    nodes = {n["id"]: n for n in data["nodes"]}
    test.assertEqual(len(nodes), len(data["nodes"]), "node ids are unique")
    test.assertEqual(data["last_node_id"], max(nodes))
    links = {link[0]: link for link in data["links"]}
    for node in nodes.values():
        kind = node["type"]
        if kind in CORE_NODE_OUTPUTS:
            out_types, in_types = CORE_NODE_OUTPUTS[kind], CORE_NODE_INPUTS.get(kind, {})
        else:
            test.assertIn(kind, NODE_CLASS_MAPPINGS)
            cls = NODE_CLASS_MAPPINGS[kind]
            out_types = list(cls.RETURN_TYPES)
            in_types = {
                name: spec[0]
                for group in cls.INPUT_TYPES().values()
                for name, spec in group.items()
                if spec[0] == "IMAGE"
            }
            specs, values = _widget_specs(cls), node["widgets_values"]
            test.assertEqual(len(values), len(specs), f"{kind} #{node['id']} widget count")
            for value, (name, wtype, opts) in zip(values, specs):
                where = f"{kind} #{node['id']} {name}={value!r}"
                if isinstance(wtype, list):
                    test.assertIn(value, wtype, where)
                    continue
                test.assertIsInstance(value, WIDGET_TYPES[wtype], where)
                test.assertEqual(isinstance(value, bool), wtype == "BOOLEAN", where)
                if wtype == "INT":
                    test.assertTrue(opts["min"] <= value <= opts["max"], where)
            widgets = dict(zip([w[0] for w in specs], values))
            test.assertEqual(widgets.get("api_key", ""), "")
            if kind == "AIModelRouterImageGenerator":
                spec = IMAGE_MODEL_SPECS[widgets["model"]]
                test.assertIn(widgets["resolution"], spec["tiers"])
                test.assertIn(widgets["aspect_ratio"], spec["ratios"])
                test.assertTrue(spec["transparent"] or widgets["background"] == "opaque")
            else:
                test.assertIn(widgets["seconds"], MODEL_SPECS[widgets["model"]]["allowed_seconds"])
        test.assertEqual([o["type"] for o in node.get("outputs", [])], out_types, kind)
        test.assertEqual({i["name"]: i["type"] for i in node.get("inputs", [])}, in_types, kind)
    for link_id, src, src_slot, dst, dst_slot, kind in links.values():
        out, inp = nodes[src]["outputs"][src_slot], nodes[dst]["inputs"][dst_slot]
        test.assertIn(link_id, out["links"])
        test.assertEqual(inp["link"], link_id)
        test.assertEqual((out["type"], inp["type"]), (kind, kind))
    for node in nodes.values():
        used = [i["link"] for i in node.get("inputs", [])] + [
            x for o in node.get("outputs", []) for x in (o["links"] or [])
        ]
        for link_id in used:
            test.assertTrue(link_id is None or link_id in links, f"dangling link {link_id}")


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
            with self.subTest(wf.name):
                _check_workflow(self, data)
        self.assertIn(f'version = "{VERSION}"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    def test_production_workflows_load_and_state_the_real_cost(self) -> None:
        files = sorted(p.name for p in (ROOT / "workflows").glob("*.json"))
        self.assertEqual(files, PRODUCTION_WORKFLOWS)
        must_say = [["~$6 vs ~$35"], ["$0.039 + $0.22"], ["$0.175"]]
        for name, phrases in zip(files, must_say):
            with self.subTest(name):
                raw = (ROOT / "workflows" / name).read_text(encoding="utf-8")
                self.assertNotRegex(raw, r"amr_(?:live|test)_")
                data = json.loads(raw)
                _check_workflow(self, data)
                notes = [n["widgets_values"][0] for n in data["nodes"] if n["type"] == "Note"]
                self.assertEqual(len(notes), 1)
                for phrase in phrases + [CLAIM_TEXT]:
                    self.assertIn(phrase, notes[0])

                ours = 0.0
                for node in data["nodes"]:
                    w = node.get("widgets_values")
                    if node["type"] == "AIModelRouterImageGenerator":
                        ours += IMAGE_MODEL_SPECS[w[0]]["tiers"][w[2]]
                    elif node["type"] == "AIModelRouterVideoGenerator":
                        ours += AIModelRouterPriceEstimator().estimate(w[0], w[2], 1)[0]
                shown = f"${ours:.3f}" if ours < 1 else f"${ours + 1e-9:.2f}"
                self.assertIn(shown, notes[0], "the note total equals what the graph costs")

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
            self.assertEqual(headers.get("user-agent"), f"comfyui-aimodelrouter/{VERSION}")
            self.assertEqual(headers.get("x-client"), f"comfyui-aimodelrouter/{VERSION}")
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
        self.assertIn(CLAIM_TEXT, msg401)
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
        self.assertIn("amount=9&", TOPUP_UNLOCK_URL)
        self.assertIn(CLAIM_TEXT, msg402)
        self.assertNotIn(secret_key, msg402)

    def test_missing_key_message_on_both_nodes(self) -> None:
        saved = os.environ.pop("AIMODELROUTER_API_KEY", None)
        try:
            for call in (
                lambda: AIModelRouterVideoGenerator().generate_video("kuaishou/kling-4.0-flash", "x scene"),
                lambda: AIModelRouterImageGenerator().generate_image("google/nano-banana-3", "x scene"),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    call()
                self.assertIn(CLAIM_TEXT, str(ctx.exception))
        finally:
            if saved is not None:
                os.environ["AIMODELROUTER_API_KEY"] = saved

    def test_image_node_refuses_unsupported_settings_before_any_request(self) -> None:
        def no_network(req, timeout=0):
            raise AssertionError("no request expected")

        node = AIModelRouterImageGenerator(urlopen_fn=no_network)
        for kwargs in (
            {"model": "openai/gpt-image-2.6", "resolution": "4K", "aspect_ratio": "1:1"},
            {"model": "openai/gpt-image-2.6", "aspect_ratio": "16:9"},
            {"model": "bytedance/seedream-5.5", "background": "transparent"},
            {"model": "meta/muse-image-2.0", "resolution": "3K"},
            {"model": "unknown/model"},
        ):
            with self.subTest(kwargs), self.assertRaises(ValueError):
                node.generate_image(prompt="a mug", api_key="amr_test_abc", **kwargs)

    def _run_image(self, png: bytes, tmpdir: str, final=None, **kwargs):
        calls = []

        def fake_urlopen(req, timeout=0):
            url, method = req.full_url, req.get_method()
            calls.append(req)
            if method == "POST":
                return _FakeHTTPResponse(json.dumps({"task_id": "img_amr_0123456789abcdef", "status": "queued"}).encode())
            if "/v1/images/generations/img_amr_" in url:
                polls = sum("/generations/img_amr_" in r.full_url for r in calls)
                if polls == 1:
                    return _FakeHTTPResponse(json.dumps({"status": "processing"}).encode())
                return _FakeHTTPResponse(json.dumps(final or {
                    "task_id": "img_amr_0123456789abcdef",
                    "status": "succeeded",
                    "image_url": "https://cdn.aimodelrouter.ai/img/x.png?sig=1",
                    "data": [{"url": "https://cdn.aimodelrouter.ai/img/x.png?sig=1", "mime_type": "image/png"}],
                    "charged_usd": 0.039,
                    "has_native_alpha": True,
                }).encode())
            self.assertNotIn("authorization", {k.lower() for k, _ in req.header_items()}, "key stays off the CDN")
            return _FakeHTTPResponse(png)

        node = AIModelRouterImageGenerator(
            urlopen_fn=fake_urlopen, output_dir_override=tmpdir, poll_interval_sec=0.01
        )
        return calls, node.generate_image(prompt="a mug", api_key="amr_test_abc123", **kwargs)

    @unittest.skipUnless(_np is not None and _PILImage is not None, "needs numpy and Pillow, as in ComfyUI")
    def test_image_node_4k_rgba_edit_and_first_frame_handoff(self) -> None:
        src = _PILImage.new("RGBA", (4, 2), (255, 0, 0, 255))
        src.putpixel((0, 0), (0, 0, 0, 0))
        buf = io.BytesIO()
        src.save(buf, format="PNG")
        png = buf.getvalue()
        with tempfile.TemporaryDirectory() as tmpdir:
            calls, (image, mask, receipt_json) = self._run_image(
                png,
                tmpdir,
                model="google/nano-banana-3",
                resolution="4K",
                background="transparent",
                reference_image=_np.ones((1, 32, 48, 3), dtype=_np.float32) * 0.5,
            )
            post = calls[0]
            self.assertTrue(post.full_url.endswith("/v1/images/edits"))
            self.assertTrue(post.get_header("Content-type").startswith("multipart/form-data; boundary="))
            for part in (b'name="model"\r\n\r\ngoogle/nano-banana-3', b'name="resolution"\r\n\r\n4K',
                         b'name="background"\r\n\r\ntransparent', b'name="async"\r\n\r\ntrue',
                         b'name="image"; filename="reference.jpg"', b"\xff\xd8\xff"):
                self.assertIn(part, post.data)

            self.assertEqual(tuple(image.shape), (1, 2, 4, 3))
            self.assertEqual(tuple(mask.shape), (1, 2, 4))
            self.assertEqual([float(v) for v in image[0, 0, 0]], [1.0, 1.0, 1.0], "transparent is white, not black")
            self.assertEqual([float(v) for v in image[0, 0, 1]], [1.0, 0.0, 0.0])
            self.assertEqual((float(mask[0, 0, 0]), float(mask[0, 0, 1])), (1.0, 0.0))
            receipt = json.loads(receipt_json)
            self.assertEqual(receipt["charged_usd"], 0.039)
            self.assertEqual(pathlib.Path(receipt["saved_image"]).read_bytes(), png, "original bytes are kept")

            bodies = []

            def stop_after_submit(req, timeout=0):
                bodies.append(json.loads(req.data.decode("utf-8")))
                return _FakeHTTPResponse(b"{}")

            with self.assertRaises(RuntimeError):
                AIModelRouterVideoGenerator(urlopen_fn=stop_after_submit).generate_video(
                    model="google/veo-3.1-lite", prompt="push in", start_image=image, api_key="amr_test_abc123"
                )
            self.assertTrue(bodies[0]["image_url"].startswith("data:image/jpeg;base64,"))

    def test_image_node_text_to_image_reports_a_failed_render(self) -> None:
        failed = {"status": "failed", "error": {"message": "Blocked. amr_test_abc123 Charged $0.00."}}
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(RuntimeError) as ctx:
                self._run_image(b"", tmpdir, final=failed, model="google/nano-banana-3")
            self.assertEqual(os.listdir(tmpdir), [])
        self.assertIn("Charged $0.00", str(ctx.exception))
        self.assertNotIn("amr_test_abc123", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
