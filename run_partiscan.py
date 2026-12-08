"""Launcher (also used by PyInstaller)."""
import sys

from partiscan.__main__ import main

if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()  # parallel page reading in the executable
    sys.exit(main())
