"""Build the standalone analysis service with PyInstaller.

    python packaging/build_service.py [--models <dir with bengali.pth and craft_mlt_25k.pth>]
        [--tesseract <installed Tesseract folder> --tessdata <dir with ben/eng .traineddata>]

Output: dist/doc_analyzer_service/ (one folder, no Python needed). With --models the
EasyOCR model files are copied into dist/doc_analyzer_service/models so reading works offline.
With --tesseract the Tesseract program is copied to dist/doc_analyzer_service/tesseract, with
only the .traineddata files from --tessdata (the 'best' Bengali model) as its tessdata.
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
    ap.add_argument("--tesseract", type=Path, help="installed Tesseract folder (with tesseract.exe)")
    ap.add_argument("--tessdata", type=Path, help="folder with ben.traineddata (tessdata_best) to bundle")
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
        "--hidden-import", "pytesseract",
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
    if args.tesseract:
        if not args.tessdata or not (args.tessdata / "ben.traineddata").exists():
            sys.exit("--tesseract needs --tessdata with ben.traineddata")
        dest = out / "tesseract"
        shutil.copytree(args.tesseract, dest, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("tessdata", "doc", "unins*", "*.html"))
        (dest / "tessdata").mkdir(exist_ok=True)
        for p in args.tessdata.glob("*.traineddata"):
            shutil.copy2(p, dest / "tessdata" / p.name)
        print("bundled Tesseract with", ", ".join(sorted(p.name for p in (dest / "tessdata").iterdir())))
    print("built", out)


if __name__ == "__main__":
    main()
