"""Rule evaluation and scoring (pipeline.md 6.1-6.2, swing-metrics.md 2) driven by the catalog JSON."""

import copy
import json

import numpy as np
import pytest

from conftest import build
from golfswing import catalog as K
from golfswing import rules as R
from golfswing.report import analyse_swing
from golfswing.synthetic import make_swing

# user's real FACE_ON iron swing (swing-metrics.md appendix A / contract example, overall 89)
EXAMPLE_VALUES = {"TEMPO_RATIO": 3.1, "SHOULDER_TILT_ADDRESS": 5.5, "HEAD_SWAY_TOP": -0.113,
                  "HEAD_LIFT_TOP": 0.059, "PELVIS_SWAY_TOP": -0.073, "PELVIS_SHIFT_IMPACT": 0.19,
                  "SPINE_TILT_IMPACT": 2.6, "FINISH_BALANCE": 0.87, "LEAD_ARM_TOP": 127.6}


@pytest.fixture(scope="module")
def cat():
    return K.load_catalog()


def checks_for(cat, values, view="FACE_ON", club="IRON", conf=None):
    out = []
    for m in cat.metrics_for_view(view):
        out.append(R.make_check(m, values.get(m["metricId"]), 0, club, cat, (conf or {}).get(m["metricId"])))
    return out


def by_id(checks):
    return {c["metricId"]: c for c in checks}


# --------------------------------------------------------------------------- catalog

def test_catalog_loads_and_every_metric_is_measurable(cat):
    assert cat.version == "0.2.0"
    assert len(cat.phases) == 7
    for m in cat.metrics:
        assert R.can_measure(m), m["metricId"]


def test_catalog_path_from_env_and_missing(tmp_path, monkeypatch, cat):
    p = tmp_path / "cat.json"
    p.write_text(json.dumps(cat.data), encoding="utf-8")
    monkeypatch.setenv(K.CATALOG_ENV, str(p))
    assert K.load_catalog().path == str(p.resolve())
    monkeypatch.setenv(K.CATALOG_ENV, str(tmp_path / "missing.json"))
    with pytest.raises(K.CatalogError):
        K.load_catalog()


def test_catalog_invariant_caution_wider_than_good(tmp_path, cat):
    data = copy.deepcopy(cat.data)
    m = next(x for x in data["metrics"] if x["metricId"] == "HEAD_LIFT_TOP")
    m["range"]["ALL"]["caution"]["min"] = m["range"]["ALL"]["good"]["min"]
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(K.CatalogError):
        K.load_catalog(p, validate=True)


# --------------------------------------------------------------------------- rule score

def test_rule_score_formula_and_clamps(cat):
    sc = cat.scoring
    assert R.rule_score(0, "A", sc, "GOOD") == 100
    assert R.rule_score(0.005, "A", sc, "CAUTION") == 99      # 99.8 -> 100 -> clamped to 99
    assert R.rule_score(0.5, "A", sc, "CAUTION") == 80
    assert R.rule_score(1.0, "A", sc, "CAUTION") == 60
    assert R.rule_score(1.004, "A", sc, "NEEDS_WORK") == 59   # 59.76 -> 60 -> clamped to 59
    assert R.rule_score(1.5, "A", sc, "NEEDS_WORK") == 30
    assert R.rule_score(2.0, "A", sc, "NEEDS_WORK") == 0
    assert R.rule_score(3.0, "A", sc, "NEEDS_WORK") == 0
    assert R.rule_score(1.75, "C", sc, "CAUTION") == 60       # evidence C floor


def test_round_half_up():
    assert R.round_half_up(94.5) == 95
    assert R.round_half_up(69.5) == 70
    assert R.round_half_up(-0.0735, 3) == -0.073
    assert R.round_half_up(0.0595, 3) == 0.06


@pytest.mark.parametrize("value,verdict,score", [
    (8.0, "GOOD", 100), (20.0, "GOOD", 100),           # good bounds inclusive
    (7.9, "CAUTION", 99), (6.0, "CAUTION", 80), (4.0, "CAUTION", 60),        # caution bound inclusive (d = 1)
    (25.0, "CAUTION", 60), (20.1, "CAUTION", 99),
    (3.9, "NEEDS_WORK", 59), (2.6, "NEEDS_WORK", 39),  # swing-metrics.md 2.5.1 example
    (0.0, "NEEDS_WORK", 0), (30.0, "NEEDS_WORK", 0),
])
def test_boundaries_spine_tilt_iron(cat, value, verdict, score):
    c = R.make_check(cat.metric("SPINE_TILT_IMPACT"), value, 198, "IRON", cat)
    assert (c["verdict"], c["score"]) == (verdict, score)
    assert c["deduction"] == 100 - score and c["weight"] == 0.7
    assert c["verdictLabel"] == cat.data["verdictLabels"][verdict]
    assert c["range"]["clubBasis"] == "IRON"
    assert c["deviation"] == (None if verdict == "GOOD" else ("BELOW" if value < 8 else "ABOVE"))


def test_md_examples_and_evidence_c(cat):
    c = R.make_check(cat.metric("PELVIS_SWAY_TOP"), -0.073, 0, "IRON", cat)
    assert (c["verdict"], c["score"], c["deduction"]) == ("CAUTION", 82, 18)
    c = R.make_check(cat.metric("FINISH_BALANCE"), 0.40, 0, "IRON", cat)  # d = 1.75 but evidence C
    assert (c["verdict"], c["score"], c["weight"]) == ("CAUTION", 60, 0.35)
    assert c["range"]["clubBasis"] == "ALL"


def test_wedge_uses_iron_range_and_driver_range(cat):
    m = cat.metric("TEMPO_RATIO")
    assert R.make_check(m, 2.8, 0, "WEDGE", cat)["range"]["clubBasis"] == "IRON"
    assert R.make_check(m, 2.8, 0, "WEDGE", cat)["verdict"] == "CAUTION"
    assert R.make_check(m, 2.8, 0, "DRIVER", cat)["verdict"] == "GOOD"


def test_info_and_unavailable_have_no_score(cat):
    arm = R.make_check(cat.metric("LEAD_ARM_TOP"), 127.6, 0, "IRON", cat)
    assert arm["verdict"] == "INFO" and arm["range"] is None and arm["deviation"] is None
    assert arm["score"] is arm["deduction"] is arm["weight"] is None
    assert arm["feedback"] == cat.metric("LEAD_ARM_TOP")["feedback"]["NO_RANGE"]
    ref = R.make_check(cat.metric("FORWARD_BEND_CHANGE_IMPACT"), -8.0, 0, "IRON", cat)
    assert ref["verdict"] == "INFO" and ref["deviation"] == "BELOW" and ref["range"] is not None
    assert ref["feedback"] == cat.metric("FORWARD_BEND_CHANGE_IMPACT")["feedback"]["BELOW"]
    low = R.make_check(cat.metric("HEAD_SWAY_TOP"), -0.5, 0, "IRON", cat, confidence="LOW")
    assert low["verdict"] == "INFO" and low["score"] is None
    na = R.make_check(cat.metric("HEAD_SWAY_TOP"), None, 0, "IRON", cat)
    assert na["verdict"] == "UNAVAILABLE" and na["score"] is None and na["feedback"]


# --------------------------------------------------------------------------- summary

def test_contract_example_scores_89(cat):
    checks = checks_for(cat, EXAMPLE_VALUES)
    s = R.summarize(checks, cat)
    ps = {p["phaseId"]: p for p in s["phaseScores"]}
    assert [p["phaseId"] for p in s["phaseScores"]] == [p["phaseId"] for p in cat.phases]
    assert {k: v["score"] for k, v in ps.items()} == {
        "ADDRESS": 100, "TAKEAWAY": None, "TOP": 95, "DOWNSWING": None, "IMPACT": 70, "FINISH": 100,
        "WHOLE_SWING": 100}
    assert s["overallScore"] == 89 and s["overallUnavailableReason"] is None
    assert ps["TOP"]["effectiveWeight"] == 26.7 and ps["TAKEAWAY"]["effectiveWeight"] is None
    assert ps["TAKEAWAY"]["unavailableReason"] == "NOT_MEASURED"
    assert ps["TAKEAWAY"]["unavailableMessage"] == cat.phases[1]["unmeasuredReason"]
    # INFO (LEAD_ARM_TOP) counted in the phase but not scored
    assert (ps["TOP"]["ruleCount"], ps["TOP"]["scoredRuleCount"]) == (4, 3)
    assert ps["TOP"]["deductions"][0]["metricId"] == "PELVIS_SWAY_TOP"
    assert ps["TOP"]["deductions"][0]["phaseDeduction"] == 5.5
    assert ps["IMPACT"]["deductions"][0]["phaseDeduction"] == 30.5
    assert [t["metricId"] for t in s["topImprovements"]] == ["SPINE_TILT_IMPACT", "PELVIS_SWAY_TOP"]
    assert s["verdictCounts"] == {"GOOD": 6, "CAUTION": 1, "NEEDS_WORK": 1, "INFO": 1, "UNAVAILABLE": 0}
    # same numbers as the contract example file
    from golfswing.schemas import contracts_dir

    ex = json.loads((contracts_dir() / "messages" / "analysis-result.example.json").read_text(encoding="utf-8"))
    assert s == ex["summary"]
    assert checks_for(cat, EXAMPLE_VALUES)[0]["feedback"] == ex["checks"][0]["feedback"]


def test_info_excluded_from_score(cat):
    a = R.summarize(checks_for(cat, EXAMPLE_VALUES), cat)
    b = R.summarize(checks_for(cat, {**EXAMPLE_VALUES, "LEAD_ARM_TOP": 30.0}), cat)
    assert a["overallScore"] == b["overallScore"]
    only_info = checks_for(cat, EXAMPLE_VALUES, conf={"HEAD_SWAY_TOP": "LOW", "HEAD_LIFT_TOP": "LOW",
                                                      "PELVIS_SWAY_TOP": "LOW"})
    ps = {p["phaseId"]: p for p in R.summarize(only_info, cat)["phaseScores"]}
    assert ps["TOP"]["score"] is None and ps["TOP"]["unavailableReason"] == "INFO_ONLY"
    assert ps["TOP"]["unavailableMessage"] == cat.scoring["phaseUnavailableReasons"]["INFO_ONLY"]


def test_unavailable_phase_and_renormalization(cat):
    s = R.summarize(checks_for(cat, {**EXAMPLE_VALUES, "FINISH_BALANCE": None}), cat)
    ps = {p["phaseId"]: p for p in s["phaseScores"]}
    assert ps["FINISH"]["score"] is None and ps["FINISH"]["unavailableReason"] == "UNAVAILABLE"
    assert ps["FINISH"]["ruleCount"] == 1 and ps["FINISH"]["deductions"] == []
    # (15*100 + 20*95 + 25*70 + 10*100) / 70 = 88.2
    assert s["overallScore"] == 88
    assert ps["ADDRESS"]["effectiveWeight"] == round(100 * 15 / 70, 1)
    assert s["verdictCounts"]["UNAVAILABLE"] == 1


def test_overall_null_conditions(cat):
    few = {k: v for k, v in EXAMPLE_VALUES.items() if k in ("TEMPO_RATIO", "SHOULDER_TILT_ADDRESS",
                                                           "SPINE_TILT_IMPACT")}
    s = R.summarize(checks_for(cat, few), cat)
    assert s["overallScore"] is None and s["overallUnavailableReason"] == "TOO_FEW_SCORED_RULES"
    assert s["overallUnavailableMessage"] == cat.scoring["overallUnavailableReasons"]["TOO_FEW_SCORED_RULES"]
    assert all(p["effectiveWeight"] is None for p in s["phaseScores"])
    # 4 scored rules but only ADDRESS(15) + TOP(20) phases = 35 < 50
    cov = {k: EXAMPLE_VALUES[k] for k in ("SHOULDER_TILT_ADDRESS", "HEAD_SWAY_TOP", "HEAD_LIFT_TOP",
                                          "PELVIS_SWAY_TOP")}
    s = R.summarize(checks_for(cat, cov), cat)
    assert s["overallScore"] is None and s["overallUnavailableReason"] == "LOW_PHASE_COVERAGE"
    ps = {p["phaseId"]: p for p in s["phaseScores"]}
    assert ps["TOP"]["score"] == 95 and ps["TOP"]["effectiveWeight"] is None


def test_down_the_line_phases(cat):
    vals = {"TEMPO_RATIO": 3.4, "HEAD_LIFT_TOP": 0.02, "SPINE_FORWARD_BEND_ADDRESS": 36.0,
            "TRAIL_KNEE_EXTENSION_TOP": 14.0, "PELVIS_THRUST_IMPACT": 0.15, "FORWARD_BEND_CHANGE_IMPACT": -3.0}
    checks = checks_for(cat, vals, view="DOWN_THE_LINE", club="DRIVER")
    assert [c["metricId"] for c in checks] == [m["metricId"] for m in cat.metrics_for_view("DOWN_THE_LINE")]
    s = R.summarize(checks, cat)
    ps = {p["phaseId"]: p for p in s["phaseScores"]}
    assert ps["FINISH"]["unavailableReason"] == "NO_METRIC_FOR_VIEW"
    assert ps["DOWNSWING"]["unavailableReason"] == "NOT_MEASURED"
    assert s["overallScore"] is not None  # coverage 70


def test_top_improvements_order_and_limit(cat):
    vals = {**EXAMPLE_VALUES, "HEAD_SWAY_TOP": -0.30, "TEMPO_RATIO": 2.6, "SHOULDER_TILT_ADDRESS": 25.0}
    tops = R.summarize(checks_for(cat, vals), cat)["topImprovements"]
    assert len(tops) == 3
    ded = [t["deduction"] for t in tops]
    assert ded == sorted(ded, reverse=True)
    assert all(t["verdict"] in ("NEEDS_WORK", "CAUTION") for t in tops)


def test_values_come_from_catalog_not_code(tmp_path, cat):
    data = copy.deepcopy(cat.data)
    m = next(x for x in data["metrics"] if x["metricId"] == "SPINE_TILT_IMPACT")
    m["range"]["IRON"] = {"good": {"min": 0, "max": 20}, "caution": {"min": -5, "max": 25}}
    m["label"] = "바뀐 이름"
    m["feedback"]["GOOD"] = "바뀐 문구"
    data["verdictLabels"]["GOOD"] = "좋음"
    data["scoring"]["ruleScore"]["cautionEdge"] = 50
    data["phases"][4]["weight"] = 35  # IMPACT
    p = tmp_path / "cat.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    cat2 = K.load_catalog(p, validate=False)
    c = R.make_check(cat2.metric("SPINE_TILT_IMPACT"), 2.6, 0, "IRON", cat2)
    assert (c["verdict"], c["label"], c["feedback"], c["verdictLabel"]) == ("GOOD", "바뀐 이름", "바뀐 문구", "좋음")
    assert R.make_check(cat2.metric("PELVIS_SWAY_TOP"), -0.1, 0, "IRON", cat2)["score"] == 50
    s = R.summarize(checks_for(cat2, EXAMPLE_VALUES), cat2)
    assert {p["phaseId"]: p["weight"] for p in s["phaseScores"]}["IMPACT"] == 35


# --------------------------------------------------------------------------- measurement on sequences

def test_measurement_and_confidence_rules(cat):
    seq, _ = build(make_swing(noise=0.001, seed=5))
    sw, checks, _ = analyse_swing(seq, "RIGHT", "FACE_ON", "IRON", cat)
    c = by_id(checks)
    assert [x["metricId"] for x in checks] == [m["metricId"] for m in cat.metrics_for_view("FACE_ON")]
    ev = seq.events
    t = seq.times
    tempo = (t[ev["TOP"]] - t[ev["ADDRESS"]]) / (t[ev["IMPACT"]] - t[ev["TOP"]])
    assert c["TEMPO_RATIO"]["value"] == R.round_half_up(tempo, 2)
    # SIGN_FLIP: SHOULDER_TILT_ADDRESS = -SHOULDER_TILT[ADDRESS]
    st = R._nanmean(sw.series["SHOULDER_TILT"][ev["ADDRESS"] - 1:ev["ADDRESS"] + 2])
    assert c["SHOULDER_TILT_ADDRESS"]["value"] == R.round_half_up(-st, 1)
    assert c["FINISH_BALANCE"]["frame"] == ev["FINISH"]
    assert all(x["value"] is None or isinstance(x["value"], float) or isinstance(x["value"], int) for x in checks)

    # warnings -> confidence steps / UNAVAILABLE / INFO
    sw.warnings = ["IMPACT_UNCERTAIN", "FINISH_NOT_CAPTURED", "FPS_METADATA_SUSPECT", "ADDRESS_NOT_STABLE"]
    c2 = by_id(R.evaluate_checks(sw, "FACE_ON", "IRON", cat))
    assert c2["SPINE_TILT_IMPACT"]["verdict"] == "INFO"            # MEDIUM -> LOW
    assert c2["FINISH_BALANCE"]["verdict"] == "UNAVAILABLE" and c2["FINISH_BALANCE"]["value"] is None
    assert c2["TEMPO_RATIO"]["verdict"] == "INFO"
    assert c2["HEAD_SWAY_TOP"]["confidence"] == "MEDIUM"           # HIGH -> MEDIUM (address based)
    assert c2["HEAD_SWAY_TOP"]["weight"] == round(0.7 * 0.8, 2)

    # low visibility of a required joint around the event -> one step lower
    sw.warnings = []
    sw.visibility = sw.visibility.copy()
    sw.visibility[ev["TOP"], 0] = 0.3  # NOSE at TOP
    c3 = by_id(R.evaluate_checks(sw, "FACE_ON", "IRON", cat))
    assert c3["HEAD_LIFT_TOP"]["confidence"] == "MEDIUM"
    assert c3["PELVIS_SWAY_TOP"]["confidence"] == "MEDIUM"         # pelvis unaffected


def test_missing_joint_gives_unavailable(cat):
    seq, _ = build(make_swing(noise=0.001, seed=6))
    seq.image[:, 0] = np.nan  # NOSE never detected
    sw, checks, _ = analyse_swing(seq, "RIGHT", "FACE_ON", "IRON", cat)
    c = by_id(checks)
    assert c["HEAD_SWAY_TOP"]["verdict"] == c["HEAD_LIFT_TOP"]["verdict"] == "UNAVAILABLE"
    s = R.summarize(checks, cat)
    assert {p["phaseId"]: p["score"] for p in s["phaseScores"]}["TOP"] is not None  # pelvis sway left


def test_left_handed_and_mirrored_video_give_same_values(cat):
    r, _ = build(make_swing(noise=0.0, seed=7))
    lft, _ = build(make_swing(noise=0.0, seed=7, handedness="LEFT"), hand="LEFT")
    _, cr, _ = analyse_swing(r, "RIGHT", "FACE_ON", "IRON", cat)
    _, cl, _ = analyse_swing(lft, "LEFT", "FACE_ON", "IRON", cat)
    for a, b in zip(cr, cl):
        assert a["metricId"] == b["metricId"]
        assert a["value"] == pytest.approx(b["value"], abs=0.02), a["metricId"]
