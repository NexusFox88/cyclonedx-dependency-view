"""Read one explicitly selected project scope from an ORT dependency graph."""

import json
from collections import defaultdict, deque


def unique(items):
    result = {}
    for key, value in items:
        if not isinstance(key, str) or key in result:
            raise ValueError("Expected unique string keys")
        result[key] = value
    return result


def load_result(path):
    raw = path.read_bytes()
    if path.suffix.lower() not in (".yml", ".yaml"):
        return json.loads(raw, object_pairs_hook=unique)
    try:
        import yaml
    except ImportError:
        raise ValueError(
            "Reading ORT YAML needs PyYAML. You can also use ORT JSON."
        ) from None

    class Reader(yaml.SafeLoader):
        def compose_node(self, parent, index):
            if self.check_event(yaml.AliasEvent):
                raise ValueError("YAML aliases are unsupported")
            return super().compose_node(parent, index)

        def construct_mapping(self, node, deep=False):
            return unique(self.construct_pairs(node, deep=deep))

    try:
        return yaml.load(raw, Loader=Reader)
    except yaml.YAMLError:
        raise ValueError("Cannot read ORT YAML") from None


def coordinates(value):
    parts = value.split(":")
    if len(parts) != 4 or not parts[0] or not parts[2]:
        raise ValueError("Expected ORT coordinates (type:namespace:name:version)")
    return parts


def number(row, key, size=None):
    # ORT can omit zero-valued integer fields in its serialized graph.
    if key in ("from", "to", "root") and key not in row:
        raise ValueError(f"Missing {key} in ORT graph")
    value = row.get(key, 0)
    if type(value) is not int or value < 0 or (size is not None and value >= size):
        raise ValueError(f"Invalid {key} index in ORT graph")
    return value


def declared(project):
    names = project.get("scope_names")
    scopes = project.get("scopes")
    if names is not None and scopes is not None:
        raise ValueError("Mixed ORT graph and tree formats are unsupported")
    if scopes is not None:
        if not isinstance(scopes, list):
            raise ValueError("Expected an ORT scope list")
        names = [s["name"] for s in scopes]
    if (
        not isinstance(names, list)
        or not all(isinstance(s, str) and s for s in names)
        or len(set(names)) != len(names)
    ):
        raise ValueError("Expected distinct ORT scope names")
    return names


def list_scopes(doc):
    return unique((p["id"], declared(p)) for p in doc["analyzer"]["result"]["projects"])


def tree_scope(root, selected):
    # Older results store nested trees. Never merge incompatible branches
    # just because the dependency coordinates happen to be identical.
    children = {}

    def visit(entry, ident):
        coordinates(ident)
        deps = entry.get("dependencies", [])
        if not isinstance(deps, list):
            raise TypeError("Expected a dependency list")
        targets = sorted({dep["id"] for dep in deps})
        if children.setdefault(ident, targets) != targets:
            raise ValueError("Conflicting dependency branches for the same ORT ID")
        if len(children) > 100:
            raise ValueError("Choose a smaller scope (100 nodes maximum)")
        for dep in deps:
            visit(dep, dep["id"])

    visit(selected, root["bom-ref"])
    parts, links = [], []
    for ident, targets in sorted(children.items()):
        if ident != root["bom-ref"]:
            _, _, name, version = coordinates(ident)
            parts.append({"name": name, "version": version, "bom-ref": ident})
        links.append({"ref": ident, "dependsOn": targets})
    return root, parts, links


def scope_graph(doc, project, scope):
    """Return component records and links for the selected scope, plus context.

    A root points to (package index, fragment). An edge points to two *node*
    indices. The order of the package and node arrays need not agree.
    """
    _, namespace, name, version = coordinates(project)
    result = doc["analyzer"]["result"]
    qualified = f"{namespace}:{name}:{version}:{scope}"
    projects = [p for p in result["projects"] if p["id"] == project]
    if len(projects) != 1:
        raise ValueError("Expected one matching project ID")
    names = declared(projects[0])
    if scope not in names:
        raise ValueError("Scope not declared by this project")
    root_component = {"name": name, "version": version, "bom-ref": project}
    if projects[0].get("scopes") is not None:
        return tree_scope(root_component, projects[0]["scopes"][names.index(scope)])
    # The qualified key omits the package manager. Reject collisions.
    for other in result["projects"]:
        if (
            other["id"] != project
            and other["id"].partition(":")[2] == project.partition(":")[2]
            and scope in (other.get("scope_names") or [])
        ):
            raise ValueError("Multiple projects declare this qualified scope")
    matches = [
        graph
        for graph in result["dependency_graphs"].values()
        if qualified in graph.get("scopes", {})
    ]
    if len(matches) != 1:
        raise ValueError("Expected one dependency graph for this project and scope")
    graph = matches[0]
    packages = graph.get("packages", [])
    nodes = graph.get("nodes", [])
    roots = graph["scopes"][qualified]
    edges = graph.get("edges", [])
    if not all(isinstance(items, list) for items in (packages, nodes, roots, edges)):
        raise ValueError("Expected lists in the ORT graph")
    if len(set(packages)) != len(packages):
        raise ValueError("Duplicate ORT package ID")

    lookup = {}
    for i, node in enumerate(nodes):
        pair = (number(node, "pkg", len(packages)), number(node, "fragment"))
        if pair in lookup:
            raise ValueError("Ambiguous ORT package fragment")
        lookup[pair] = i
    children = defaultdict(set)
    for edge in edges:
        a, b = (number(edge, key, len(nodes)) for key in ("from", "to"))
        children[a].add(b)
    for root in roots:
        pair = (number(root, "root", len(packages)), number(root, "fragment"))
        if pair not in lookup:
            raise ValueError("Missing ORT root fragment")
        children[None].add(lookup[pair])

    # Preserve separate occurrences even for two fragments of one package.
    def ref(i):
        if i is None:
            return project
        node = nodes[i]
        package = packages[number(node, "pkg")]
        return f"{package} [fragment {number(node, 'fragment')}]"

    parts, links = [], []
    todo, seen = deque([None]), {None}
    while todo:
        i = todo.popleft()
        if i is not None:
            node = nodes[i]
            ident = packages[number(node, "pkg")]
            _, _, label, v = coordinates(ident)
            parts.append({"name": label, "version": v, "bom-ref": ref(i)})
        targets = sorted(children[i], key=ref)
        links.append({"ref": ref(i), "dependsOn": [ref(j) for j in targets]})
        for j in targets:
            if j not in seen:
                seen.add(j)
                todo.append(j)
        if len(seen) > 100:
            raise ValueError("Choose a smaller scope (100 nodes maximum)")
    return root_component, parts, links
