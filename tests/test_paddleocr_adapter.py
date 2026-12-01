import tempfile
import unittest
from pathlib import Path

from neel_core.paddleocr_adapter import PaddleOCRAdapter, PaddleOCRAdapterError


class FakeOCR:
    def __init__(self, results=None):
        self.results = results if results is not None else [
            {"rec_texts": ["NEEL", "Civil Engineering"], "rec_scores": [0.99, 0.95]}
        ]
        self.seen = None

    def predict(self, *, input):
        self.seen = input
        return self.results


class PaddleOCRAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "plan.png").write_bytes(b"image-bytes")
        self.engine = FakeOCR()
        self.adapter = PaddleOCRAdapter(self.engine, self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_normalizes_recognition_results(self):
        result = self.adapter.recognize("plan.png")
        self.assertEqual(result["line_count"], 2)
        self.assertEqual(result["pages"][0]["lines"][0]["text"], "NEEL")
        self.assertEqual(result["pages"][0]["lines"][0]["confidence"], 0.99)
        self.assertEqual(self.engine.seen, str((self.root / "plan.png").resolve()))

    def test_rejects_path_outside_workspace(self):
        with self.assertRaises(PaddleOCRAdapterError):
            self.adapter.recognize("../outside.png")

    def test_rejects_unsupported_extension(self):
        (self.root / "payload.exe").write_bytes(b"x")
        with self.assertRaises(PaddleOCRAdapterError):
            self.adapter.recognize("payload.exe")

    def test_rejects_oversized_input(self):
        (self.root / "large.png").write_bytes(b"x" * 20)
        adapter = PaddleOCRAdapter(self.engine, self.root, max_input_bytes=10)
        with self.assertRaises(PaddleOCRAdapterError):
            adapter.recognize("large.png")

    def test_requires_injected_engine(self):
        with self.assertRaises(ValueError):
            PaddleOCRAdapter(None, self.root)

    def test_handles_json_result_wrapper(self):
        class Result:
            json = '{"res":{"rec_texts":["Plan"],"rec_scores":[0.8]}}'
        engine = FakeOCR([Result()])
        result = PaddleOCRAdapter(engine, self.root).recognize("plan.png")
        self.assertEqual(result["pages"][0]["lines"][0]["text"], "Plan")

    def test_limits_result_count(self):
        engine = FakeOCR([{"rec_texts": ["a", "b"], "rec_scores": []}])
        adapter = PaddleOCRAdapter(engine, self.root, max_results=1)
        with self.assertRaises(PaddleOCRAdapterError):
            adapter.recognize("plan.png")


if __name__ == "__main__":
    unittest.main()
