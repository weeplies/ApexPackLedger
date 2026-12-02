import hashlib
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

project = Path(SPECPATH)
shared = project.parent / "client"
models = Path(os.environ.get("APEX_OCR_MODELS_DIR") or (project.parent / "models"))
assets = shared / "assets"
datas = [(str(project / "data" / "screens.json"), "pack_tracker/data"),
         (str(models / "PP-OCRv6_rec_small.onnx"), "pack_tracker/data")]
datas += [(str(assets / name), "assets") for name in ("app-icon.ico", "site-brand.png")]
datas += collect_data_files("rapidocr", includes=["config.yaml", "default_models.yaml"])

a = Analysis(
    [str(project / "desktop.py")],
    pathex=[str(project.parent), str(shared)],
    binaries=collect_dynamic_libs("onnxruntime"),
    datas=datas,
    hiddenimports=["rapidocr.inference_engine.onnxruntime"],
    excludes=[
        "pack_receipts", "app_update", "archive",
        "client.pack_receipts", "client.app_update", "client.archive",
        "setuptools", "distutils", "unittest", "pydoc", "doctest", "PIL.AvifImagePlugin", "PIL._avif",
        # TextRecognizer imports requests, urllib3 and tqdm through its download utility.
        "rapidocr.main", "rapidocr.ch_ppocr_det", "rapidocr.ch_ppocr_cls", "shapely", "pyclipper",
    ],
    noarchive=False,
)


def deduplicate_binaries(binaries):
    # Keep the vendor-directory DLLs used by the wheel's loader. PyInstaller's
    # dependency scan can also add byte-for-byte aliases at the bundle root.
    paths_by_name = {}
    for dest, src, kind in binaries:
        path = Path(dest)
        name = path.name.casefold()
        if path.parent.name.casefold().endswith(".libs") and name.startswith(("libscipy_openblas", "geos-", "geos_c-")):
            paths_by_name.setdefault(name, set()).add(Path(src))

    def digest(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").digest()

    seen = set()
    for dest, src, kind in binaries:
        path = Path(dest)
        name = path.name.casefold()
        key = (str(path).casefold(), Path(src), kind)
        if key in seen:
            continue
        seen.add(key)
        if path.parent == Path(".") and any(
            Path(src) == candidate or digest(Path(src)) == digest(candidate)
            for candidate in paths_by_name.get(name, ())
        ):
            continue
        yield dest, src, kind


a.binaries = list(deduplicate_binaries(a.binaries))
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="ApexPackLedger",
    icon=str(assets / "app-icon.ico"),
    version=str(project / "version_info.txt"),
    console=False,
    debug=False,
    upx=False,
)
