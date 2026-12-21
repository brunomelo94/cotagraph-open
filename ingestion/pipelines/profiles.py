"""Data profiles (ADR-019): which amendment types a deployment loads and, from Phase 3, which
graph pairs it writes and its graph budget. Defined in ingestion/profiles.yaml; selected by
the DATA_PROFILE environment variable (an explicit name overrides it), else the file's default.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import yaml

AMENDMENT_TYPES = ("finalidade_definida", "transferencia_especial", "bancada", "comissao", "relator")
PROFILES_PATH = Path(os.environ.get("PROFILES_PATH", Path(__file__).resolve().parent.parent / "profiles.yaml"))


class ProfileError(ValueError):
    """profiles.yaml is malformed or the requested profile does not exist."""


@dataclass(frozen=True)
class GraphRule:
    all_pairs: bool
    min_total_brl: Decimal | None
    always_types: frozenset[str]
    budget: int | None
    window_latest_years: int | None = None  # graph keeps the N most recent calendar years loaded (anchor rule: v2_graph_loader.select_window_years)


@dataclass(frozen=True)
class DataProfile:
    name: str
    description: str
    amendment_types: frozenset[str]
    graph: GraphRule
    enrich_partners: bool = True   # rfb_cnpj_loader: also load the QSA (supplier_partner), ADR-028

    def loads(self, amendment_type: str) -> bool:
        return amendment_type in self.amendment_types


def _types(value: object, where: str) -> frozenset[str]:
    if not isinstance(value, list) or not value:
        raise ProfileError(f"{where}: expected a non-empty list of amendment types")
    unknown = sorted(set(map(str, value)) - set(AMENDMENT_TYPES))
    if unknown:
        raise ProfileError(f"{where}: unknown amendment types {unknown}; valid: {list(AMENDMENT_TYPES)}")
    return frozenset(map(str, value))


def _window(raw: object, where: str) -> int | None:
    """graph.window: {latest_years: N} keeps the N most recent calendar years present in the data."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) != {"latest_years"}:
        raise ProfileError(f"{where}: graph.window must be a mapping with only 'latest_years'")
    years = raw["latest_years"]
    if not isinstance(years, int) or isinstance(years, bool) or years <= 0:
        raise ProfileError(f"{where}: graph.window.latest_years must be a positive integer")
    return years


def _graph(raw: object, where: str) -> GraphRule:
    if not isinstance(raw, dict):
        raise ProfileError(f"{where}: 'graph' must be a mapping")
    budget = raw.get("budget")
    if budget is not None and (not isinstance(budget, int) or isinstance(budget, bool) or budget <= 0):
        raise ProfileError(f"{where}: graph.budget must be a positive integer or null")
    window = _window(raw.get("window"), where)
    pairs = raw.get("amendment_pairs")
    if pairs == "all":
        return GraphRule(True, None, frozenset(), budget, window)
    if isinstance(pairs, dict) and "min_total_brl" in pairs:
        always = _types(pairs["always_types"], f"{where}.always_types") if pairs.get("always_types") else frozenset()
        return GraphRule(False, Decimal(str(pairs["min_total_brl"])), always, budget, window)
    raise ProfileError(f"{where}: graph.amendment_pairs must be 'all' or {{min_total_brl, always_types}}")


def _enrichment(raw: object, where: str) -> bool:
    """enrichment: {partners: bool}; omitted = partners are loaded."""
    if raw is None:
        return True
    if not isinstance(raw, dict) or set(raw) != {"partners"} or not isinstance(raw["partners"], bool):
        raise ProfileError(f"{where}: enrichment must be a mapping with only 'partners: true|false'")
    return raw["partners"]


def load_profiles(path: Path = PROFILES_PATH) -> tuple[str, dict[str, DataProfile]]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("profiles"), dict) or not raw["profiles"]:
        raise ProfileError(f"{path}: expected 'default' and a non-empty 'profiles' mapping")
    profiles = {}
    for name, body in raw["profiles"].items():
        if not isinstance(body, dict):
            raise ProfileError(f"profile {name}: expected a mapping")
        profiles[str(name)] = DataProfile(
            str(name), str(body.get("description", "")),
            _types(body.get("amendment_types"), f"profile {name}"), _graph(body.get("graph"), f"profile {name}"),
            _enrichment(body.get("enrichment"), f"profile {name}"))
    default = str(raw.get("default", ""))
    if default not in profiles:
        raise ProfileError(f"{path}: default profile {default!r} is not defined")
    return default, profiles


def get_profile(name: str | None = None, path: Path = PROFILES_PATH) -> DataProfile:
    """name, else $DATA_PROFILE, else the file's default."""
    default, profiles = load_profiles(path)
    chosen = name or os.environ.get("DATA_PROFILE") or default
    if chosen not in profiles:
        raise ProfileError(f"unknown data profile {chosen!r}; defined: {sorted(profiles)}")
    return profiles[chosen]
