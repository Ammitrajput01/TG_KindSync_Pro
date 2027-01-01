"""
Thin compatibility re-export of root `polyglot_accelerator`.
Eliminates diverged duplicate singletons (DuckDBVectorScanner, PredictiveFloodPacer, ConfigHotReloader).
"""

from polyglot_accelerator import *  # noqa: F401, F403
