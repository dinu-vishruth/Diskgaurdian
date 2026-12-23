import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backend.main import main

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if sys.stderr:
            raise
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            None,
            f"Could not start DiskGuardian AI ({type(exc).__name__}). Use the console launcher for diagnostics.",
            "DiskGuardian AI",
            16,
        )
