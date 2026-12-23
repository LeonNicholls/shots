"""Golden benchmark schema and deterministic evaluation runner."""

from .manifest_schema import GoldenEntry, GoldenManifest
from .runner import run_golden_eval

__all__ = ["GoldenEntry", "GoldenManifest", "run_golden_eval"]
