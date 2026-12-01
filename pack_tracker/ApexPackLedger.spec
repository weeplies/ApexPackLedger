import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

project = Path(SPECPATH)
shared = project.parent / "client"
models = Path(os.environ.get("APEX_OCR_MODELS_DIR") or (project.parent / "models"))
assets = shared / "assets"
datas = [(str(project / "data" / "screens.json"), "pack_tracker/data"),
         (str(models / "PP-OCRv6_rec_small.onnx"), "pack_tracker/data")]
datas += [(str(assets / name), "assets") for name in ("app-icon.ico", "site-brand.png", "arena-banner.webp")]
datas += collect_data_files("rapidocr", includes=["config.yaml", "default_models.yaml"])

a = Analysis(
    [str(project / "desktop.py")],
    pathex=[str(project.parent), str(shared)],
    binaries=collect_dynamic_libs("onnxruntime"),
    datas=datas,
    hiddenimports=["rapidocr.inference_engine.onnxruntime"],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="ApexPackLedger",
    icon=str(assets / "app-icon.ico"),
    console=False,
    debug=False,
    upx=False,
)
