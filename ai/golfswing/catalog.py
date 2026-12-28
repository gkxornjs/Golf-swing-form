"""Rule catalog loader (contracts/rules/swing-metrics.catalog.json).

The catalog JSON is the machine-readable source of every rule value: metric list
per camera view, timing, phase, unit, ranges, confidence, evidence level, feedback
texts, verdict labels, phases and scoring constants. Nothing of that is hard-coded
in the pipeline; this module only reads it at run time.

Location (first match):
  1. explicit ``path`` argument (CLI ``--rules``)
  2. ``$GOLFSWING_RULES_CATALOG``
  3. ``<contracts>/rules/swing-metrics.catalog.json`` where ``<contracts>`` is
     ``$GOLFSWING_CONTRACTS_DIR`` or the repo's ``contracts/`` (schemas.contracts_dir).
The Lambda image copies ``contracts/rules/`` and ``contracts/messages/`` into the
image and sets ``GOLFSWING_CONTRACTS_DIR`` (or ``GOLFSWING_RULES_CATALOG``).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

CATALOG_ENV = "GOLFSWING_RULES_CATALOG"
CATALOG_FILE = "swing-metrics.catalog.json"
SCORED_VERDICTS = ("GOOD", "CAUTION", "NEEDS_WORK")
VERDICTS = ("GOOD", "CAUTION", "NEEDS_WORK", "INFO", "UNAVAILABLE")


class CatalogError(ValueError):
    """The catalog file is missing or violates its schema / invariants."""


def default_catalog_path() -> Path:
    env = os.environ.get(CATALOG_ENV)
    if env:
        return Path(env)
    from golfswing.schemas import contracts_dir

    return contracts_dir() / "rules" / CATALOG_FILE


@dataclass(frozen=True)
class Catalog:
    data: dict[str, Any]
    path: str

    # ------------------------------------------------------------------ accessors
    @property
    def version(self) -> str:
        return self.data["catalogVersion"]

    @property
    def scoring(self) -> dict[str, Any]:
        return self.data["scoring"]

    @property
    def phases(self) -> list[dict[str, Any]]:
        return self.data["phases"]

    @property
    def metrics(self) -> list[dict[str, Any]]:
        return self.data["metrics"]

    def verdict_label(self, verdict: str) -> str:
        return self.data["verdictLabels"][verdict]

    def metric(self, metric_id: str) -> dict[str, Any]:
        for m in self.metrics:
            if m["metricId"] == metric_id:
                return m
        raise KeyError(metric_id)

    def metrics_for_view(self, camera_view: str) -> list[dict[str, Any]]:
        """Catalog order, only metrics measured in this camera view."""
        return [m for m in self.metrics if camera_view in m["cameraViews"]]

    def club_basis(self, metric: dict[str, Any], club_type: str) -> str | None:
        """Which range key applies: club (after clubRangeFallback, WEDGE -> IRON) or ALL."""
        rng = metric.get("range")
        if rng is None:
            return None
        club = self.data.get("clubRangeFallback", {}).get(club_type, club_type)
        if club in rng:
            return club
        if "ALL" in rng:
            return "ALL"
        raise CatalogError(f"{metric['metricId']}: no range for {club_type} and no ALL range")

    def value_precision(self, unit: str) -> int:
        return int(self.scoring["valuePrecision"][unit])


def _check_invariants(data: dict[str, Any]) -> None:
    ids = [m["metricId"] for m in data["metrics"]]
    if len(ids) != len(set(ids)):
        raise CatalogError("duplicate metricId in catalog")
    phase_ids = [p["phaseId"] for p in data["phases"]]
    for m in data["metrics"]:
        if m["phaseId"] not in phase_ids:
            raise CatalogError(f"{m['metricId']}: unknown phaseId {m['phaseId']}")
        if m["unit"] not in data["scoring"]["valuePrecision"]:
            raise CatalogError(f"{m['metricId']}: no valuePrecision for unit {m['unit']}")
        if m.get("rangeUsage") == "VERDICT":
            for key, band in (m.get("range") or {}).items():
                g, c = band["good"], band["caution"]
                # swing-metrics.md 2.1: caution strictly wider on both sides (score formula
                # divides by the caution band width)
                if not (c["min"] < g["min"] <= g["max"] < c["max"]):
                    raise CatalogError(f"{m['metricId']}[{key}]: caution must strictly contain good")


def load_catalog(path: str | os.PathLike | None = None, *, validate: bool = True) -> Catalog:
    p = Path(path) if path else default_catalog_path()
    return _load_cached(str(p.resolve()), validate)


@lru_cache(maxsize=8)
def _load_cached(path: str, validate: bool) -> Catalog:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError as e:
        raise CatalogError(f"rule catalog not found: {path} (set {CATALOG_ENV})") from e
    except json.JSONDecodeError as e:
        raise CatalogError(f"rule catalog is not JSON: {path}: {e}") from e
    if validate:
        schema_ref = data.get("$schema")
        if schema_ref and not schema_ref.startswith("http"):
            schema_path = (Path(path).parent / schema_ref).resolve()
            if schema_path.is_file():
                with open(schema_path, encoding="utf-8") as f:
                    schema = json.load(f)
                errs = sorted(Draft202012Validator(schema).iter_errors(data), key=lambda e: list(e.path))
                if errs:
                    e0 = errs[0]
                    raise CatalogError(f"catalog schema violation at {'/'.join(map(str, e0.path))}: "
                                       f"{e0.message[:200]}")
        _check_invariants(data)
    return Catalog(data=data, path=path)
