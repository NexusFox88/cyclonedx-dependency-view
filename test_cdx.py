import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from cdx_view import parse, placement, render


def project(*pairs):
    return {
        "bomFormat": "CycloneDX",
        "components": [
            {"name": "Lib", "version": name, "bom-ref": name}
            for name in ("1", "2", "3")
        ],
        "dependencies": [{"ref": name, "dependsOn": deps} for name, deps in pairs],
    }


class Cases(unittest.TestCase):
    def test_multihop_same_name(self):
        nodes, edges = parse(project(("1", ["2", "2"]), ("2", ["3"])))
        self.assertEqual(edges, [("1", "2"), ("2", "3")])
        self.assertEqual(len({n["id"] for n in nodes.values()}), 3)
        render(nodes, edges)

    def test_cycle(self):
        nodes, edges = parse(project(("1", ["2"]), ("2", ["3"]), ("3", ["1"])))
        xml = ET.fromstring(render(nodes, edges))
        self.assertEqual(len(xml.findall(".//*[@data-from]")), 3)

    def test_missing_record_is_not_a_link(self):
        nodes, edges = parse(project(("1", ["2"])))
        self.assertEqual(placement(nodes, edges)[1], ["3"])
        self.assertEqual(edges, [("1", "2")])

    def test_unknown_id(self):
        with self.assertRaisesRegex(ValueError, "unresolved|Unresolved"):
            parse(project(("1", ["4"])))

    def test_duplicate_id(self):
        bom = project()
        bom["components"].append(bom["components"][0])
        with self.assertRaisesRegex(ValueError, "unique"):
            parse(bom)

    def test_escaped_labels(self):
        bom = project()
        bom["components"][0]["name"] = "</text><script>alert(1)</script>"
        xml = render(*parse(bom))
        self.assertNotIn("<script>", xml)

    def test_unsupported_input(self):
        for bad in [
            project(("1", "2")),
            project(("1", ["1"])),
            project(("1", [False])),
            {},
            None,
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(bad)

    def test_file_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            path = folder / "input.json"
            doc = project(("1", ["2"]))
            doc["components"][0]["name"] = "DIAGRAM_SVG </script><img src=x>"
            path.write_text(json.dumps(doc))
            dest = folder / "result"
            cmd = [sys.executable, "cdx_view.py", str(path), str(dest)]
            subprocess.run(cmd, check=True, capture_output=True)
            html = (dest / "index.html").read_text()
            self.assertNotIn("<img src=x>", html)
            self.assertEqual(html.count("<svg "), 1)
            self.assertEqual(html.count("DIAGRAM_SVG"), 3)
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(html, (dest / "index.html").read_text())
            self.assertEqual(doc, json.loads(path.read_bytes()))

    def test_realistic_multihop(self):
        import_doc = json.loads(Path("multihop.json").read_bytes())
        nodes, edges = parse(import_doc)
        self.assertEqual(len(nodes), 6)
        self.assertEqual(len(edges), 6)
        self.assertEqual({a for a, b in edges if b == "currency"}, {"tax-v1", "tax-v2"})
        render(nodes, edges)

    @unittest.skipUnless(Path("fixtures").exists(), "Optional ORT checkout unavailable")
    def test_fixtures(self):
        files = list(Path("fixtures").glob("ort-*.json"))
        self.assertEqual(len(files), 2)
        for file in files:
            expected = (
                "826b40e7cd547f5d421acdd455be3573734a952bfad9a12aadcc7f8437d5a8f9"
                if "different-projects" in file.name
                else "fd0c679a38b8320c11a0a2164b6480cd66bd0cf3c32d02dfcdeca71f620d26d6"
            )
            self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(), expected)
            doc = json.loads(file.read_bytes())
            nodes, edges = parse(doc)
            root = doc["metadata"]["component"]["bom-ref"]
            n = 11 if "different-projects" in file.name else 10
            self.assertEqual(len(nodes), n)
            self.assertEqual(len(edges), 7)
            self.assertTrue(all(a == root for a, b in edges))
            self.assertEqual(len(placement(nodes, edges)[1]), n - 8)
            render(nodes, edges)
