"""Build the standalone analysis service with PyInstaller.

    python packaging/build_service.py [--models <dir with bengali.pth and craft_mlt_25k.pth>]

Output: dist/doc_analyzer_service/ (one folder, no Python needed). With --models the
EasyOCR model files are copied into dist/doc_analyzer_service/models so reading works offline.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "doc_analyzer_service"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", type=Path, help="folder with downloaded EasyOCR .pth files")
    ap.add_argument("--console", action="store_true", help="keep a console window (debugging)")
    args = ap.parse_args()

    import PyInstaller.__main__

    opts = [
        str(ROOT / "packaging" / "service_entry.py"),
        "--name", NAME,
        "--onedir",
        "--noconfirm",
        "--clean",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build" / "pyinstaller"),
        "--specpath", str(ROOT / "build" / "pyinstaller"),
        "--paths", str(ROOT),
        "--collect-submodules", "uvicorn",
        "--collect-submodules", "ocr_service",
        "--collect-all", "easyocr",
        "--hidden-import", "easyocr",
        "--collect-all", "torchvision",  # its compiled ops (_C) are loaded at runtime
        "--hidden-import", "multipart",
        "--hidden-import", "openpyxl",
        "--hidden-import", "python_multipart",
        "--exclude-module", "tkinter",
        "--exclude-module", "matplotlib",
        "--exclude-module", "pytest",
        "--exclude-module", "triton",  # GPU-only; the Windows build uses CPU torch
    ]
    if not args.console:
        opts.append("--windowed" if sys.platform == "win32" else "--console")
    PyInstaller.__main__.run(opts)

    out = ROOT / "dist" / NAME
    if args.models:
        dest = out / "models"
        dest.mkdir(exist_ok=True)
        copied = [p.name for p in args.models.glob("*.pth")]
        for p in args.models.glob("*.pth"):
            shutil.copy2(p, dest / p.name)
        if not copied:
            sys.exit(f"no .pth model files in {args.models}")
        print("bundled models:", ", ".join(sorted(copied)))
    print("built", out)


if __name__ == "__main__":
    main()
