"""Trace CycloneDX dependencies or one project scope in an ORT analyzer result."""

import argparse
import json
import re
import subprocess
import tempfile
import unicodedata
from collections import deque
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)


def clipped(label, units):
    width = 0
    for i, char in enumerate(label):
        width += (
            2
            if unicodedata.east_asian_width(char) in ("W", "F")
            else 1.7
            if char in "MW@%#"
            else 1.25
            if char.isupper()
            else 1
        )
        if width > units:
            return label[:i] + "…"
    return label


def array(doc, key):
    values = doc.get(key, [])
    if not isinstance(values, list):
        raise ValueError(f"Expected an array for {key}")
    return values


def parse(doc):
    if not isinstance(doc, dict) or doc.get("bomFormat") != "CycloneDX":
        raise ValueError("Expected a CycloneDX JSON document")
    return graph(
        doc.get("metadata", {}).get("component"),
        array(doc, "components"),
        array(doc, "dependencies"),
    )


def graph(root, components, dependencies):
    nodes = {}

    def add(c, root=False):
        if not isinstance(c, dict):
            raise ValueError("Expected a component object")
        ref = c.get("bom-ref")
        if not isinstance(ref, str) or not ref or ref in nodes:
            raise ValueError("Every component needs a unique bom-ref")
        label = c.get("name") or ref
        version = c.get("version") or ""
        if not isinstance(label, str) or not isinstance(version, str):
            raise ValueError("Expected string name and version")
        if len(nodes) >= 100:
            raise ValueError("At most 100 components are supported")
        if any(ord(ch) < 32 for ch in ref + label + version):
            raise ValueError("Unexpected control character in component")
        nodes[ref] = dict(
            name=label, version=version, root=root, ref=ref, id=f"c{len(nodes)}"
        )
        for child in array(c, "components"):
            add(child)

    if root:
        add(root, True)
    for c in components:
        add(c)
    if not nodes:
        raise ValueError("No components")
    edges = set()
    missing = set()
    for row in dependencies:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("ref"), str)
            or not row["ref"]
        ):
            raise ValueError("Expected a dependency ref")
        a = row["ref"]
        if a not in nodes:
            missing.add(a)
        for b in array(row, "dependsOn"):
            if not isinstance(b, str) or not b:
                raise ValueError("Expected a string in dependsOn")
            if a == b:
                raise ValueError("Self-dependencies cannot be drawn")
            if b not in nodes:
                missing.add(b)
            edges.add((a, b))
    if missing:
        raise ValueError("Unresolved bom-ref: " + json.dumps(sorted(missing)))
    if len(nodes) > 100 or len(edges) > 250:
        raise ValueError("Choose a smaller BOM (100 components, 250 edges maximum)")
    return nodes, sorted(edges)


def placement(nodes, edges):
    neighbors = {k: [] for k in nodes}
    used = set()
    targets = set()
    for a, b in edges:
        used.update((a, b))
        neighbors[a].append(b)
        targets.add(b)
    levels = {}
    queue = deque(
        (k, 0) for k in nodes if k in used and (nodes[k]["root"] or k not in targets)
    )
    while len(levels) < len(used):
        if not queue:
            queue.append((next(k for k in nodes if k in used and k not in levels), 0))
        key, level = queue.popleft()
        if key in levels:
            continue
        levels[key] = level
        queue.extend((x, level + 1) for x in neighbors[key])
    columns = {}
    for k in levels:
        columns.setdefault(levels[k], []).append(k)
    coords = {}
    # Long narrow dependency chains fit better as rows. Keep wide fan-outs horizontal.
    down = len(columns) >= 3 and len(columns) > max(
        map(len, columns.values()), default=0
    )
    mid = (max(map(len, columns.values()), default=1) - 1) * 248
    for i, keys in columns.items():
        for j, k in enumerate(keys):
            pos = 2 * j - len(keys) + 1
            coords[k] = (mid + pos * 248, i * 200) if down else (i * 590, pos * 57)
    orphans = [k for k in nodes if k not in levels]
    bottom = max((v[1] for v in coords.values()), default=-210) + 210
    for i, k in enumerate(orphans):
        coords[k] = (590 * (i % 2), bottom + 114 * (i // 2))
    return coords, orphans


def scene(nodes, edges, coords, orphans):
    items = []
    for key, n in nodes.items():
        top = "#153E4A" if n["root"] else "#F3F4F5" if key in orphans else "#ECF8F4"
        color = "#103743" if n["root"] else "#98A2AC" if key in orphans else "#4C9380"
        x, y = coords[key]
        items.append(
            dict(
                id=n["id"],
                shape="rectangle",
                label=n["id"],
                geom=dict(w=422, d=80, h=8),
                offset=dict(wx=x, wy=y, wz=0),
                style=dict(
                    text=dict(color="#FFFFFF" if n["root"] else "#142F36"),
                    palette=dict(top=top, left=top, right=top),
                    stroke=dict(width=1.5, color=color),
                ),
            )
        )
    links = []
    for a, b in edges:
        if a == b:
            raise ValueError("Self-reference cannot be drawn on this sheet")
        if coords[a][0] == coords[b][0] or abs(coords[b][1] - coords[a][1]) == 200:
            start, end = (
                ("front", "back") if coords[a][1] < coords[b][1] else ("back", "front")
            )
        else:
            start, end = (
                ("right", "left") if coords[a][0] < coords[b][0] else ("left", "right")
            )
        links.append(
            {
                "from": nodes[a]["id"] + ".port-" + start,
                "to": nodes[b]["id"] + ".port-" + end,
                "stroke": {"width": 2.7, "color": "#2A766B"},
                "routing": "orthogonal2",
                "arrow": "triangle",
            }
        )
        x, y = coords[a]
        tx, ty = coords[b]
        if ty - y == 200:
            if tx == x:
                links[-1]["routing"] = "straight"
            else:
                links[-1]["planWaypoints"] = [
                    dict(wx=xx + 211, wy=y + 140) for xx in (x, tx)
                ]
        elif (
            tx - x == 590
            and sum(coords[k][0] == x for k in coords if k not in orphans) == 1
        ):
            if y == ty:
                links[-1]["routing"] = "straight"
            else:
                links[-1]["planWaypoints"] = [
                    dict(wx=x + 506, wy=yy + 40) for yy in (y, ty)
                ]
    return dict(
        canvas=dict(
            projection="top",
            iconMode="face",
            aspectRatio=-1,
            padding=26,
            background="#FFFFFF",
        ),
        nodes=dict(bom=dict(shape="composite", parts=items, connectors=links)),
    )


def render(nodes, edges, scope=None):
    coords, orphans = placement(nodes, edges)
    with tempfile.TemporaryDirectory() as temp:
        out = Path(temp) / "out"
        src = Path(temp) / "model.yaml"
        src.write_text(json.dumps(scene(nodes, edges, coords, orphans)))
        subprocess.run(
            ["isotopo", "render", "--no-repair", src, out],
            check=True,
            capture_output=True,
            timeout=45,
        )
        root = ET.parse(out / "topology.svg").getroot()
    groups = root.findall(".//*[@data-part-id]")
    byid = {v["id"]: v for v in nodes.values()}
    seen = [
        (e.get("data-from"), e.get("data-to")) for e in root.findall(".//*[@data-from]")
    ]
    expected = [(nodes[a]["id"], nodes[b]["id"]) for a, b in edges]
    if sorted(g.get("data-part-id") for g in groups) != sorted(byid) or sorted(
        seen
    ) != sorted(expected):
        raise ValueError("SVG dependency mismatch")

    def label(parent, x, y, text, size, ink, weight="500"):
        if any(ord(c) < 32 for c in text):
            raise ValueError("Invalid label")
        e = ET.SubElement(
            parent,
            "{" + SVG + "}text",
            {
                "x": str(x),
                "y": str(y),
                "font-size": str(size),
                "fill": ink,
                "font-weight": weight,
            },
        )
        e.text = text

    isolated = []
    for g in groups:
        n = byid[g.get("data-part-id")]
        rect = g.find("{" + SVG + "}rect")
        x = float(rect.get("x"))
        y = float(rect.get("y"))
        for e in g.findall("{" + SVG + "}text"):
            g.remove(e)
        if n["ref"] in orphans:
            isolated.append(y)
        title = ET.SubElement(g, "{" + SVG + "}title")
        title.text = " · ".join(filter(None, (n["name"], n["version"], n["ref"])))
        name = n["name"]
        if name.startswith(("https://", "http://")):
            name = name.split("://", 1)[1]
        name = clipped(name, 37)
        tag = (
            ((f"{scope}  /  " if scope else "Root  /  ") if n["root"] else "")
            + n["id"].upper()
            + "    "
            + n["version"]
        )
        tag = clipped(tag, 39)
        label(g, x + 16, y + 29, tag, 16, "#ACDED6" if n["root"] else "#476067")
        label(g, x + 16, y + 57, name, 18, "#FFFFFF" if n["root"] else "#142F36", "600")
    if isolated and edges:
        label(
            root,
            26,
            min(isolated) - 28,
            "No recorded dependency links",
            19,
            "#515D66",
            "600",
        )
    xml = ET.tostring(root, encoding="unicode")
    ET.fromstring(xml)
    return xml


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bom", type=Path)
    parser.add_argument("dest", type=Path, nargs="?")
    parser.add_argument(
        "--list-scopes",
        action="store_true",
        help="List ORT project IDs and scopes as JSON without rendering",
    )
    parser.add_argument("--ort-project", help="ORT project ID in an analyzer result")
    parser.add_argument("--scope", help="Exact ORT scope name, e.g. test")
    args = parser.parse_args()
    if (args.ort_project is None) != (args.scope is None):
        parser.error("Use --ort-project and --scope together")
    if args.list_scopes and (args.dest or args.ort_project is not None):
        parser.error("--list-scopes takes only an ORT input file")
    if not args.list_scopes and not args.dest:
        parser.error("Choose a new output directory")
    if args.dest and args.dest.exists():
        parser.error("Choose a new output directory")
    try:
        write_report(args)
    except subprocess.CalledProcessError as e:
        parser.error("Render failed: " + e.stderr.decode(errors="replace")[:480])
    except (
        ValueError,
        OSError,
        ET.ParseError,
        RecursionError,
        AttributeError,
        KeyError,
        TypeError,
        subprocess.TimeoutExpired,
    ) as e:
        parser.error(str(e))


def write_report(args):
    if args.bom.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("Input exceeds 8 MiB")
    if args.list_scopes:
        from ort_scope import list_scopes, load_result

        print(json.dumps(list_scopes(load_result(args.bom)), indent=2))
        return
    if args.ort_project is None:
        nodes, edges = parse(json.loads(args.bom.read_bytes()))
    else:
        from ort_scope import load_result, scope_graph

        if any(ord(ch) < 32 for ch in args.scope):
            raise ValueError("Invalid scope name")
        nodes, edges = graph(
            *scope_graph(load_result(args.bom), args.ort_project, args.scope)
        )
    svg = render(nodes, edges, args.scope)
    if getattr(__loader__, "archive", None):
        with ZipFile(__loader__.archive) as app:
            template = app.read("viewer.html").decode("utf-8")
    else:
        template = Path(__file__).with_name("viewer.html").read_text(encoding="utf-8")
    data = json.dumps(
        {"nodes": list(nodes.values()), "edges": edges, "scope": args.scope}
    ).replace("<", r"\u003c")
    report = re.sub(
        r"BOM_JSON|DIAGRAM_SVG",
        lambda m: data if m.group() == "BOM_JSON" else svg,
        template,
    )
    args.dest.mkdir(parents=True, exist_ok=False)
    try:
        (args.dest / "dependencies.svg").write_text(svg, encoding="utf-8")
        (args.dest / "index.html").write_text(report, encoding="utf-8")
    except OSError:
        for filename in ("dependencies.svg", "index.html"):
            (args.dest / filename).unlink(missing_ok=True)
        args.dest.rmdir()
        raise
    print(len(nodes), "nodes,", len(edges), "directed edges")


if __name__ == "__main__":
    main()
