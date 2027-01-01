# CycloneDX dependency view

Why does this build include a particular package? Select the package to trace a shortest path from the root. Step through equally short paths, or follow individual links to explore longer routes. The SVG and interactive report work offline.

![A bookshop has two dependency paths to currency, via different versions of tax.](example.svg)

In this synthetic example, select **currency**. Choose **Next shortest path** to switch between the two versions of **tax** that use it. Select **tax @ 1.2** to find **checkout**. The other version leads to **catalog**. The two packages have the same display name and distinct `bom-ref` values.

## Try it

Install Python 3.10+ and put [iso-topology](https://github.com/NexusFox88/iso-topology) v0.36.0 on PATH. With Go installed you can run

```sh
go install github.com/NexusFox88/iso-topology/cmd/isotopo@v0.36.0
export PATH="$(go env GOPATH)/bin:$PATH"
```

Download `cdx-view.pyz` and `multihop.json` from [Releases](https://github.com/NexusFox88/cyclonedx-dependency-view/releases). Use a new directory for each report.

```sh
python3 cdx-view.pyz multihop.json bookshop
python3 cdx-view.pyz your-bom.json review
```

Open `bookshop/index.html` in your browser. Tab to a node, press Enter or Space to select, and Escape to clear. At small scales the map keeps short IDs and fits as much of the name as possible. The component list gives the full names and versions. Use the zoom controls for details. For a static vector drawing use `bookshop/dependencies.svg`.

The command reads the input locally and refuses an existing output directory. Generated files include component names, references and versions. Review them before sharing. To uninstall, delete the downloaded zip application and any generated reports.

## Is Hamcrest a test dependency?

The combined CycloneDX report may omit the originating project or scope. For that question, start from the **original ORT analyzer result**. In [ORT’s semver4j fixture](https://github.com/oss-review-toolkit/ort/blob/afd4705a6b1605305193b7268fc863fad00206e6/model/src/test/resources/analyzer-result-with-dependency-graph.yml), the `test` scope includes `junit` and `mockito-all`. Select `hamcrest-core`. The path goes through `junit`.

Download `semver.html` from the [release](https://github.com/NexusFox88/cyclonedx-dependency-view/releases) for a ready-to-open example. To reproduce it, save the linked fixture as `semver.yml` and run the following commands in a Python environment. Only YAML needs PyYAML. ORT JSON uses the standard library.

```sh
python3 -m pip install PyYAML==6.0.3
python3 cdx-view.pyz --list-scopes semver.yml
python3 cdx-view.pyz semver.yml test-report \
  --ort-project Maven:com.vdurmont:semver4j:3.1.0 --scope test
```

Use the exact project ID and scope printed by `--list-scopes`. The viewer reads `analyzer.result` directly. It does not join unrelated files or apply repository exclusions, so a path in this raw scope cannot prove what ships in production.

- In ORT’s [shared dependency graph](https://github.com/oss-review-toolkit/ort/blob/afd4705a6b1605305193b7268fc863fad00206e6/model/src/main/kotlin/DependencyGraph.kt#L48-L68), a scope root identifies a package **and a fragment**. Edges refer to positions in the node array. Two occurrences of the same package can have different dependencies.
- For older project trees, only the chosen `scopes` entry is traversed. Ambiguous scopes, invalid indices and conflicting subtrees stop the export. YAML aliases and custom tags are unsupported. Only package identities and links from the selected scope appear in the graph.
- A path follows recorded arrows. If the root cannot reach a component, inspect its recorded neighbors separately. With no root, the viewer offers neighbor navigation only.

## Reading an incomplete BOM

Each arrow represents a distinct explicit pair from `dependencies[].ref` to a member of `dependsOn`. Component membership alone never creates a line. Unlinked components stay visible. Missing records cannot establish that a package has no dependencies.

The viewer covers small CycloneDX JSON component graphs, including the optional root in `metadata.component` and nested components. It does not validate the entire CycloneDX schema, infer project scopes or resolve services. Duplicate IDs, unknown endpoints, self-links and missing component IDs are rejected. Limits are 8 MiB of input, 100 nodes including the root and 250 unique edges. Large graphs and cycles can still be hard to read. Use the immediate neighbor list to inspect relationships.

## Reproduce the checks

```sh
python3 -m unittest -v
python3 build.py
python3 build/cdx-view.pyz multihop.json example-report
```

The [CI workflow](.github/workflows/check.yml) additionally checks two [ORT reporter fixtures](https://github.com/oss-review-toolkit/ort/tree/afd4705a6b1605305193b7268fc863fad00206e6/plugins/reporters/cyclonedx/src/funTest/resources) pinned by commit and digest. They are fetched for tests only. In these specific files the seven arrows all start at the root. The default sample has two unlinked components and the multi-project sample has three. The same workflow checks two differently indexed copies of the semver4j graph and a multi-project Gradle tree. Browser tests exercise the packaged app in offline Chromium using Playwright.

Standalone project maintained by the iso-topology author. No ORT installation or upstream changes are required. Apache-2.0.
