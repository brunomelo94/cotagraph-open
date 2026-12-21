"""Data profiles (ADR-019, spec 'Data profiles'): profiles.yaml parsing and selection (pure)."""
from decimal import Decimal

import pytest

GOOD = """
default: full
profiles:
  full:
    amendment_types: [finalidade_definida, transferencia_especial, bancada, comissao, relator]
    graph: {amendment_pairs: all, budget: null}
  pix:
    amendment_types: [transferencia_especial]
    graph: {amendment_pairs: all, budget: 190000}
"""


def _write(tmp_path, text):
    path = tmp_path / "profiles.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_committed_profiles_match_the_spec_table():
    from pipelines.profiles import AMENDMENT_TYPES, load_profiles
    default, profiles = load_profiles()
    assert default == "full" and set(profiles) == {"full", "pix", "free_tier"}
    full, pix, free = profiles["full"], profiles["pix"], profiles["free_tier"]
    assert full.amendment_types == frozenset(AMENDMENT_TYPES) and full.graph.all_pairs and full.graph.budget is None
    assert pix.amendment_types == {"transferencia_especial"} and pix.graph.all_pairs and pix.graph.budget == 190000
    assert free.amendment_types == frozenset(AMENDMENT_TYPES) and not free.graph.all_pairs
    assert free.graph.min_total_brl == Decimal("1000000") and free.graph.always_types == {"transferencia_especial"}
    assert free.graph.budget == 190000


def test_selection_order_name_then_env_then_default(tmp_path, monkeypatch):
    from pipelines.profiles import get_profile
    path = _write(tmp_path, GOOD)
    monkeypatch.delenv("DATA_PROFILE", raising=False)
    assert get_profile(path=path).name == "full"
    monkeypatch.setenv("DATA_PROFILE", "pix")
    assert get_profile(path=path).name == "pix"
    assert get_profile("full", path=path).name == "full"
    assert get_profile(path=path).loads("transferencia_especial") and not get_profile(path=path).loads("bancada")


def test_unknown_profile_or_type_or_budget_fails(tmp_path, monkeypatch):
    from pipelines.profiles import ProfileError, get_profile, load_profiles
    monkeypatch.delenv("DATA_PROFILE", raising=False)
    with pytest.raises(ProfileError, match="unknown data profile"):
        get_profile("tiny", path=_write(tmp_path, GOOD))
    with pytest.raises(ProfileError, match="unknown amendment types"):
        load_profiles(_write(tmp_path, GOOD.replace("[transferencia_especial]", "[pix_only]")))
    with pytest.raises(ProfileError, match="budget"):
        load_profiles(_write(tmp_path, GOOD.replace("budget: 190000", "budget: -5")))
    with pytest.raises(ProfileError, match="default profile"):
        load_profiles(_write(tmp_path, GOOD.replace("default: full", "default: nope")))


def test_committed_graph_windows_free_tier_one_year_others_none():
    from pipelines.profiles import load_profiles
    _, profiles = load_profiles()
    assert profiles["free_tier"].graph.window_latest_years == 1
    assert profiles["full"].graph.window_latest_years is None
    assert profiles["pix"].graph.window_latest_years is None


def test_graph_window_is_parsed_and_validated(tmp_path):
    from pipelines.profiles import ProfileError, load_profiles
    windowed = GOOD.replace(
        "graph: {amendment_pairs: all, budget: 190000}",
        "graph: {amendment_pairs: all, budget: 190000, window: {latest_years: 2}}",
    )
    _, profiles = load_profiles(_write(tmp_path, windowed))
    assert profiles["pix"].graph.window_latest_years == 2
    assert profiles["full"].graph.window_latest_years is None
    for bad in ("0", "-1", "'one'", "true", "null"):
        broken = GOOD.replace(
            "graph: {amendment_pairs: all, budget: 190000}",
            f"graph: {{amendment_pairs: all, budget: 190000, window: {{latest_years: {bad}}}}}",
        )
        with pytest.raises(ProfileError, match="latest_years"):
            load_profiles(_write(tmp_path, broken))
    unknown = GOOD.replace(
        "graph: {amendment_pairs: all, budget: 190000}",
        "graph: {amendment_pairs: all, budget: 190000, window: {since: 2020}}",
    )
    with pytest.raises(ProfileError, match="window"):
        load_profiles(_write(tmp_path, unknown))


def test_enrichment_partners_default_true_and_committed_profiles_load_the_qsa(tmp_path):
    from pipelines.profiles import ProfileError, load_profiles
    _, profiles = load_profiles()
    assert all(p.enrich_partners for p in profiles.values())      # the knob exists; nobody has switched it off yet
    assert load_profiles(_write(tmp_path, GOOD))[1]["full"].enrich_partners is True
    off = GOOD.replace("graph: {amendment_pairs: all, budget: null}",
                       "graph: {amendment_pairs: all, budget: null}\n    enrichment: {partners: false}")
    assert load_profiles(_write(tmp_path, off))[1]["full"].enrich_partners is False
    for bad in ("{partners: 'no'}", "{partner: true}", "{partners: true, other: 1}", "[partners]"):
        with pytest.raises(ProfileError, match="enrichment"):
            load_profiles(_write(tmp_path, off.replace("{partners: false}", bad)))
