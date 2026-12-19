"""Startpunkt (auch für PyInstaller)."""
import multiprocessing

from myna.app import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
