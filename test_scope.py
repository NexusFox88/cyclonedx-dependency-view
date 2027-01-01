import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from cdx_view import graph
from ort_scope import list_scopes, load_result, scope_graph

PROJECT = "Maven:org:app:1"
LIB = "Maven:org:lib:1"
A = "Maven:org:one:5"
B = "Maven:org:two:4"


def sample():
    model = {
        "packages": [A, LIB, B],
        "nodes": [{"pkg": 1, "fragment": 2}, {"pkg": 2}, {}, {"pkg": 1}],
        "edges": [{"from": 0, "to": 1}, {"from": 3, "to": 2}],
        "scopes": {
            "org:app:1:test": [{"root": 1, "fragment": 2}],
            "org:app:1:run:local": [{"root": 1}],
            "org:app:1:empty": [],
        },
    }
    return {
        "analyzer": {
            "result": {
                "projects": [
                    {"id": PROJECT, "scope_names": ["test", "run:local", "empty"]}
                ],
                "dependency_graphs": {"Maven": model},
            }
        }
    }


def read(doc, scope="test"):
    return graph(*scope_graph(doc, PROJECT, scope))


class ScopeTests(unittest.TestCase):
    def test_distinguish_node_package_fragment_and_scope(self):
        self.assertEqual(
            read(sample())[1],
            [
                (PROJECT, LIB + " [fragment 2]"),
                (LIB + " [fragment 2]", B + " [fragment 0]"),
            ],
        )
        self.assertEqual(
            read(sample(), "run:local")[1],
            [
                (PROJECT, LIB + " [fragment 0]"),
                (LIB + " [fragment 0]", A + " [fragment 0]"),
            ],
        )
        nodes, links = read(sample(), "empty")
        self.assertEqual((list(nodes), links), ([PROJECT], []))

    def test_cycle_does_not_add_paths(self):
        doc = sample()
        doc["analyzer"]["result"]["dependency_graphs"]["Maven"]["edges"].append(
            {"from": 1, "to": 0}
        )
        self.assertEqual(len(read(doc)[1]), 3)

    def test_ambiguity_and_invalid_graph(self):
        for change in (
            lambda g: g.update(nodes=[{}, {}]),
            lambda g: g.update(edges=[{"to": 0}]),
            lambda g: g.update(edges=[{"from": 0, "to": -1}]),
            lambda g: g.update(edges=[{"from": True, "to": 0}]),
            lambda g: g.update(nodes=[{"pkg": 999}]),
            lambda g: g.update(scopes={"org:app:1:test": [{"root": 1, "fragment": 5}]}),
            lambda g: g.update(scopes={}),
        ):
            doc = sample()
            change(doc["analyzer"]["result"]["dependency_graphs"]["Maven"])
            with self.assertRaises(ValueError):
                read(doc)
        doc = sample()
        graphs = doc["analyzer"]["result"]["dependency_graphs"]
        graphs["Other"] = graphs["Maven"]
        with self.assertRaisesRegex(ValueError, "one dependency graph"):
            read(doc)
        doc = sample()
        doc["analyzer"]["result"]["projects"].append(
            {"id": "Gradle:org:app:1", "scope_names": ["test"]}
        )
        with self.assertRaisesRegex(ValueError, "Multiple projects"):
            read(doc)

    def test_private_fields_and_unrelated_scopes_stay_out(self):
        doc = sample()
        doc["analyzer"]["environment"] = {"user": "PRIVATE_HOME"}
        with tempfile.TemporaryDirectory() as d:
            src, dest = Path(d) / "ort.json", Path(d) / "report"
            src.write_text(json.dumps(doc))
            args = [sys.executable, "cdx_view.py", src, dest, "--ort-project", PROJECT]
            for extra in ([], ["--scope", "runtime"]):
                self.assertNotEqual(
                    subprocess.run(
                        args + extra, capture_output=True, check=False
                    ).returncode,
                    0,
                )
                self.assertFalse(dest.exists())
            subprocess.run(args + ["--scope", "test"], check=True, capture_output=True)
            for f in dest.iterdir():
                self.assertNotIn("PRIVATE_HOME", f.read_text())
                self.assertNotIn(A, f.read_text())
            self.assertEqual(json.loads(src.read_bytes()), doc)

    def test_inconsistent_trees_are_not_merged(self):
        doc = sample()
        p = doc["analyzer"]["result"]["projects"][0]
        p["scopes"] = [
            {
                "name": "test",
                "dependencies": [{"id": LIB}, {"id": LIB, "dependencies": [{"id": A}]}],
            }
        ]
        with self.assertRaisesRegex(ValueError, "Mixed"):
            read(doc)
        del p["scope_names"]
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            read(doc)

    @unittest.skipUnless(
        Path("fixtures/gradle.yml").is_file(), "Optional ORT checkout unavailable"
    )
    def test_gradle_project_boundaries(self):
        src = Path("fixtures/gradle.yml")
        self.assertEqual(
            hashlib.sha256(src.read_bytes()).hexdigest(),
            "07340b2efcb738f1abbe658f7561f2a66570480e44467d140bebce583946b60e",
        )
        doc = load_result(src)
        projects = list_scopes(doc)
        self.assertEqual(len(projects), 4)
        for name, scope, size, junit in [
            ("app", "compile", 5, False),
            ("lib", "compile", 4, False),
            ("lib", "testCompile", 6, True),
            ("lib", "compileOnly", 1, False),
        ]:
            project = f"Gradle:org.ossreviewtoolkit.gradle.example:{name}:1.0.0"
            self.assertIn(scope, projects[project])
            nodes, edges = graph(*scope_graph(doc, project, scope))
            self.assertEqual((len(nodes), len(edges)), (size, size - 1))
            self.assertEqual("junit" in {n["name"] for n in nodes.values()}, junit)

    def test_duplicate_json_and_unsafe_yaml(self):
        with tempfile.TemporaryDirectory() as d:
            for ext, s in (
                ("json", '{"x": 1, "x": 2}'),
                ("yml", "a: 1\na: 2"),
                ("yml", "a: &x hello\nb: *x"),
                ("yml", "!!python/object:unknown {}"),
            ):
                p = Path(d) / ("in." + ext)
                p.write_text(s)
                with self.assertRaises(ValueError):
                    load_result(p)

    @unittest.skipUnless(
        Path("fixtures/semver.yml").is_file(), "Optional ORT checkout unavailable"
    )
    def test_original_ort_project(self):
        src = Path("fixtures/semver.yml")
        self.assertEqual(
            hashlib.sha256(src.read_bytes()).hexdigest(),
            "5cb6a5b91fddf5a46691cca38de3d52f975aa36ba1fad86e80cf1ceed0ba5003",
        )
        project = "Maven:com.vdurmont:semver4j:3.1.0"
        nodes, edges = graph(*scope_graph(load_result(src), project, "test"))
        reordered = Path("fixtures/reordered.yml")
        self.assertEqual(
            hashlib.sha256(reordered.read_bytes()).hexdigest(),
            "44cae7d0da5b02565385369e5198a7facb9c5bd9f70d31eab9543609b5148438",
        )
        self.assertEqual(
            (nodes, edges), graph(*scope_graph(load_result(reordered), project, "test"))
        )
        self.assertEqual(len(nodes), 4)
        self.assertEqual(
            {(nodes[a]["name"], nodes[b]["name"]) for a, b in edges},
            {
                ("semver4j", "junit"),
                ("semver4j", "mockito-all"),
                ("junit", "hamcrest-core"),
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "report"
            subprocess.run(
                [
                    sys.executable,
                    "cdx_view.py",
                    src,
                    folder,
                    "--ort-project",
                    project,
                    "--scope",
                    "test",
                ],
                check=True,
                capture_output=True,
            )
            svg = ET.parse(folder / "dependencies.svg")
            self.assertEqual(
                {
                    (p.get("data-from"), p.get("data-to"))
                    for p in svg.findall(".//*[@data-from]")
                },
                {("c0", "c1"), ("c0", "c2"), ("c1", "c3")},
            )
            self.assertNotIn("JAVA_HOME", (folder / "index.html").read_text())
