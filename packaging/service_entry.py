"""PyInstaller entry point for the analysis service (see packaging/build_service.py)."""
from ocr_service.server_main import main

if __name__ == "__main__":
    main()
