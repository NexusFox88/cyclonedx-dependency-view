# CycloneDX dependency view

Pick a component to see who requires it and which packages it requires. Follow a link in either direction, or zoom the SVG for a closer look. The report works offline.

![A bookshop has two dependency paths to currency, via different versions of tax.](example.svg)

In this synthetic example, select **currency**. Both versions of **tax** use it. Select **tax @ 1.2** to find **checkout**. The other version leads to **catalog**. The two packages have the same display name and distinct `bom-ref` values.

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

Open `bookshop/index.html` in your browser. Tab to a node, press Enter or Space to select, and Escape to clear. At small scales the map uses short IDs. The component list gives the full names and versions. Use the zoom controls for details. For a static vector drawing use `bookshop/dependencies.svg`.

The command reads the input locally and refuses an existing output directory. Generated files include component names, references and versions. Review them before sharing. To uninstall, delete the downloaded zip application and any generated reports.

## Reading an incomplete BOM

Each arrow represents a distinct explicit pair from `dependencies[].ref` to a member of `dependsOn`. Component membership alone never creates a line. Unlinked components stay visible. Missing records cannot establish that a package has no dependencies.

The viewer covers small CycloneDX JSON component graphs, including the optional root in `metadata.component` and nested components. It does not validate the entire CycloneDX schema, infer project scopes or resolve services. Duplicate IDs, unknown endpoints, self-links and missing component IDs are rejected. Limits are 8 MiB of JSON, 100 nodes including the root and 250 unique edges. Large graphs and cycles can still be hard to read. Use the immediate neighbor list to inspect relationships.

## Reproduce the checks

```sh
python3 -m unittest -v
python3 build.py
python3 build/cdx-view.pyz multihop.json example-report
```

The [CI workflow](.github/workflows/check.yml) additionally checks two [ORT reporter fixtures](https://github.com/oss-review-toolkit/ort/tree/afd4705a6b1605305193b7268fc863fad00206e6/plugins/reporters/cyclonedx/src/funTest/resources) pinned by commit and digest. They are fetched for tests only. In these specific files the seven arrows all start at the root. The default sample has two unlinked components and the multi-project sample has three. Browser tests exercise the packaged app in offline Chromium using Playwright.

Standalone project maintained by the iso-topology author. No ORT installation or upstream changes are required. Apache-2.0.
