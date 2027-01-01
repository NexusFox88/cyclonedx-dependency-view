"""Build a standalone Python zip application, without fetching any packages."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

root = Path(__file__).resolve().parent
out = root / "build"
out.mkdir(exist_ok=True)
with ZipFile(out / "cdx-view.pyz", "w") as app:
    for source, target in [
        ("cdx_view.py", "__main__.py"),
        ("viewer.html", "viewer.html"),
        ("ort_scope.py", "ort_scope.py"),
        ("LICENSE", "LICENSE"),
    ]:
        app.writestr(
            ZipInfo(target), (root / source).read_bytes(), compress_type=ZIP_DEFLATED
        )
