import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts import build_gentendard as build


class BuildToolsTest(unittest.TestCase):
    def test_otf_export_requires_fontforge(self):
        with patch.dict(os.environ, PATH=""):
            with self.assertRaisesRegex(RuntimeError, "fontforge binary not found"):
                build.ttf_to_otf(Path("input.ttf"), Path("output.otf"))

    def test_otf_export_uses_resolved_binary(self):
        with patch.object(shutil, "which", return_value="/bin/fontforge") as which, \
                patch.object(subprocess, "run") as run:
            build.ttf_to_otf(Path("input.ttf"), Path("output.otf"))
        which.assert_called_once_with("fontforge")
        run.assert_called_once_with([
            "/bin/fontforge", "-lang=py", "-c",
            "import fontforge; f=fontforge.open('input.ttf'); f.generate('output.otf')",
        ], check=True)

    def test_package_from_clean_build(self):
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=repo, suffix="__del-tmp") as temp:
            root = Path(temp)
            (root / "scripts").mkdir()
            script = root / "scripts/package_release.sh"
            shutil.copyfile(repo / "scripts" / script.name, script)
            shutil.copyfile(repo / "OFL.txt", root / "OFL.txt")
            files = ["ttf/a.ttf", "otf/a.otf", "webfont/a.woff2"]
            for name in files:
                path = root / "dist" / name
                path.parent.mkdir(parents=True)
                path.write_text(name)
            subprocess.run(["sh", str(script)], check=True, capture_output=True,
                           env={**os.environ, "GENTENDARD_RELEASE_VERSION": "test"})
            with ZipFile(root / "build-release/gentendard-test.zip") as z:
                self.assertEqual({p.filename for p in z.infolist() if not p.is_dir()},
                                 {f"gentendard-test/{f}" for f in [*files, "OFL.txt"]})
                self.assertIsNone(z.testzip())
