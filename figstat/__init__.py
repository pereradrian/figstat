"""FigStat: tables, analyses and graphs that stay linked, with .pzfx import/export, served to the browser."""

__version__ = "0.13.0"
SOURCE_URL = "https://github.com/pereradrian/figstat"

# loaded here so that the analysis modules always initialise in the same order (stats registers stats_extra)
from . import stats  # noqa: E402,F401
