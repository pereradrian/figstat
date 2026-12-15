"""Entry point of the packaged program: no arguments means "open FigStat on this computer"."""
import multiprocessing
import sys

from figstat.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
