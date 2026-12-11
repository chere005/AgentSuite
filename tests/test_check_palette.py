import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_palette", ROOT / "tools/check-palette.py")
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)

TEMPLATE = json.loads((ROOT / "templates/palette.json").read_text(encoding="utf-8"))


def failures(mutate):
    data = copy.deepcopy(TEMPLATE)
    mutate(data)
    return cp.validate(data)


class PaletteCheckTests(unittest.TestCase):
    def assertFails(self, mutate, rule, *words):
        found = failures(mutate)
        self.assertTrue(any(r == rule and all(w in m for w in words) for r, m in found), found)

    def test_template_passes(self):
        self.assertEqual(cp.validate(TEMPLATE), [])
        printed = subprocess.run([sys.executable, "-B", str(ROOT / "tools/check-palette.py"), "--template"],
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(printed), TEMPLATE)

    def test_ink_is_optional_but_needs_black(self):
        self.assertEqual(failures(lambda d: d.pop("ink")), [])
        self.assertFails(lambda d: d["ink"].pop("black"), "missing", "ink.black")

    def test_format_and_version(self):
        self.assertFails(lambda d: d.update(format="other"), "format", "agentsuite-palette")
        self.assertFails(lambda d: d.update(version=2), "format", "version")

    def test_required_keys(self):
        self.assertFails(lambda d: d["roles"].pop("link"), "missing", "roles.link")
        self.assertFails(lambda d: d["colors"].pop("purple"), "missing", "colors.purple")
        self.assertFails(lambda d: d.pop("colors"), "missing", "colors")

    def test_hex_and_variants(self):
        self.assertFails(lambda d: d["roles"]["text"].update(light="#fff"), "hex", "roles.text.light")
        self.assertFails(lambda d: d["ink"]["red"].update(dark="red"), "hex", "ink.red.dark")
        self.assertFails(lambda d: d["colors"]["red"].pop("dark"), "variant", "colors.red", "dark")

    def test_hex_case_is_ignored(self):
        def upper(d):
            for body in (d["roles"], d["colors"], d["ink"]):
                for entry in body.values():
                    for mode in entry:
                        entry[mode] = "#" + entry[mode][1:].upper()
        self.assertEqual(failures(upper), [])

    def test_text_contrast_names_role_and_ratio(self):
        self.assertFails(lambda d: d["roles"]["text-muted"].update(dark="#3a3b40"), "contrast", "roles.text-muted", "dark", ":1")
        self.assertFails(lambda d: d["roles"]["heading-2"].update(light="#fafafa"), "contrast", "roles.heading-2", "light")

    def test_text_contrast_against_surface(self):
        self.assertFails(lambda d: d["roles"]["surface"].update(light="#777777"), "contrast", "on surface")

    def test_colors_contrast(self):
        self.assertFails(lambda d: d["colors"]["amber"].update(light="#f5c542"), "contrast", "colors.amber", "light")

    def test_code_and_highlight_pairs(self):
        self.assertFails(lambda d: d["roles"]["code-background"].update(light="#1c1c1e"), "contrast", "code-text", "code-background")
        self.assertFails(lambda d: d["roles"]["highlight-background"].update(dark="#e8e8ea"), "contrast", "highlight-background")
        self.assertFails(lambda d: d["roles"]["selection-background"].update(dark="#e0e0e0"), "contrast", "selection-background")
        self.assertFails(lambda d: d["roles"]["highlight-background"].update(dark="#5a4a0a"), "contrast", "colors.gray", "highlight-background")
        self.assertFails(lambda d: d["roles"]["selection-background"].update(light="#cfe0f7"), "contrast", "colors.green", "selection-background")

    def test_accent_needs_three(self):
        self.assertFails(lambda d: d["roles"]["accent"].update(light="#cfe0f7"), "contrast", "roles.accent")

    def test_ink_dark_variant_needs_three_on_dark_background(self):
        self.assertFails(lambda d: d["ink"]["blue"].update(dark="#101040"), "contrast", "ink.blue")
        # light ink variants are authored pen colours: no minimum
        self.assertEqual(failures(lambda d: d["ink"]["amber"].update(light="#ffffff")), [])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Path(directory)
            run = lambda *extra: subprocess.run([sys.executable, "-B", str(ROOT / "tools/check-palette.py"), str(app), *extra],
                capture_output=True, text=True)
            missing = run()
            self.assertEqual(missing.returncode, 1)
            self.assertIn("not found", missing.stderr)
            (app / "palette").mkdir()
            bad = copy.deepcopy(TEMPLATE)
            bad["roles"]["text"]["dark"] = "#2a2b2f"
            (app / "palette/palette.json").write_text(json.dumps(bad), encoding="utf-8")
            failed = run()
            self.assertEqual(failed.returncode, 1)
            self.assertIn("roles.text", failed.stderr)
            self.assertFalse(json.loads(run("--json").stdout)["ok"])
            shutil.copy(ROOT / "templates/palette.json", app / "palette/palette.json")
            ok = run()
            self.assertEqual(ok.returncode, 0)
            self.assertTrue(ok.stdout.startswith("OK"))
            (app / "palette/palette.json").write_text("{", encoding="utf-8")
            self.assertEqual(run().returncode, 1)


class PaletteVectorTests(unittest.TestCase):
    def test_reference_matches_shared_vectors(self):
        node = os.environ.get("NODE_EXE") or shutil.which("node")
        if not node:
            self.skipTest("Node.js not found (set NODE_EXE): palette vectors were not checked")
        result = subprocess.run([node, str(ROOT / "tools/palette-vectors.test.mjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("palette vectors match", result.stdout)

    def test_vectors_cover_enough_cases(self):
        data = json.loads((ROOT / "tools/palette-vectors.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(data["adapt"]) + len(data["remix"]), 30)
        self.assertEqual(cp.validate(data["palette"]), [])


if __name__ == "__main__":
    unittest.main()
