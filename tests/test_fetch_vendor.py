import io
import os
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
GEN = "GenInterfaceJP-0.1.1.zip"
PRET = "Pretendard-1.3.9.zip"
TREES = ("gen-interface-jp", "pretendard")


def archive(**files):
    data = io.BytesIO()
    with ZipFile(data, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return data.getvalue()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(self.path)
        status, body = self.server.responses[Path(self.path).name]
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class FetchVendorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT, suffix="__del-tmp")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.vendor = root / "vendor"
        for tree in TREES:
            path = self.vendor / tree
            path.mkdir(parents=True)
            (path / "old").write_text(tree)

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(self.server.server_close)
        self.server.requests = []
        self.server.responses = {
            GEN: (200, archive(font="gen")),
            PRET: (200, archive(font="pret")),
        }
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

        self.script = root / "scripts" / "fetch_vendor.sh"
        self.script.parent.mkdir()
        source = (ROOT / "scripts" / self.script.name).read_text()
        local = f"http://127.0.0.1:{self.server.server_port}"
        self.script.write_text(source.replace("https://github.com", local))

    def fetch(self, *, success):
        result = subprocess.run(
            ["sh", str(self.script)], capture_output=True, text=True, timeout=10,
            env={"PATH": os.environ["PATH"], "HOME": str(self.script.parent),
                 "ALL_PROXY": "http://127.0.0.1:1", "NO_PROXY": "127.0.0.1"},
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def snapshot(self):
        return {p.relative_to(self.vendor): p.read_bytes() if p.is_file() else None
                for p in self.vendor.rglob("*")}

    def check_failure(self, status, body):
        self.server.responses[PRET] = status, body
        before = self.snapshot()
        self.fetch(success=False)
        self.assertEqual(self.snapshot(), before)

    def test_404_preserves_existing_install(self):
        self.check_failure(404, b"Not Found")

    def test_failed_refresh_leaves_cache_and_trees_intact(self):
        (self.vendor / GEN).write_bytes(self.server.responses[GEN][1])
        (self.vendor / PRET).write_bytes(b"damaged")
        self.check_failure(404, b"Not Found")
        self.assertEqual([Path(p).name for p in self.server.requests], [PRET])

    def test_500_rejected_even_with_valid_zip(self):
        self.check_failure(500, archive(font="error"))

    def test_truncated_zip_preserves_existing_install(self):
        self.check_failure(200, archive(font="pret")[:-20])

    def test_extraction_failure_preserves_existing_install(self):
        self.check_failure(200, archive(**{"file": "a", "file/child": "b"}))

    def test_publish_failure_rolls_back_earlier_swaps(self):
        target = self.vendor / "pretendard"
        target.rename(self.vendor / "unrelated")
        target.write_text("unexpected file")
        (self.vendor / GEN).write_bytes(b"damaged")
        self.check_failure(200, archive(font="pret"))

    def test_repairs_corrupt_cache_and_reuses_valid_cache(self):
        (self.vendor / GEN).write_bytes(self.server.responses[GEN][1])
        (self.vendor / PRET).write_bytes(b"truncated")
        self.fetch(success=True)
        self.assertEqual([Path(p).name for p in self.server.requests], [PRET])
        self.assertEqual((self.vendor / PRET).read_bytes(), self.server.responses[PRET][1])

    def test_success_replaces_both_and_runs_offline_from_cache(self):
        self.fetch(success=True)
        self.assertEqual(set(self.vendor.iterdir()),
                         {self.vendor / name for name in (*TREES, GEN, PRET)})
        for tree, text in zip(TREES, ("gen", "pret")):
            self.assertEqual((self.vendor / tree / "font").read_text(), text)
            self.assertFalse((self.vendor / tree / "old").exists())
        self.server.requests.clear()
        self.fetch(success=True)
        self.assertEqual(self.server.requests, [])
