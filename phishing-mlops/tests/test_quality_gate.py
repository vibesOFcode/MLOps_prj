import copy

import pytest

from mlops.quality_gate.gate import build_report, decide, evaluate_checks, to_markdown

SPEC = {"version": 1, "checks": [
    {"id": "perf.recall", "source": "metrics.test.recall", "op": ">=", "threshold": 0.75, "severity": "blocking", "description": "r"},
    {"id": "perf.fpr", "source": "metrics.test.fpr", "op": "<=", "threshold": 0.05, "severity": "blocking", "description": "f"},
    {"id": "data.leak", "source": "data.group_overlap_total", "op": "==", "threshold": 0, "severity": "blocking", "description": "l"},
    {"id": "model.path", "source": "model.legit_path_flip_rate", "op": "<=", "threshold": 0.2, "severity": "warning", "description": "p"},
]}
GOOD = {"candidate": "rf", "candidate_run_id": "abc", "features": {"feature_version": "1.0.0"},
        "metrics": {"test": {"recall": 0.80, "fpr": 0.03}}, "data": {"group_overlap_total": 0},
        "model": {"legit_path_flip_rate": 0.0}}


def test_pass_when_everything_ok():
    assert build_report(GOOD, SPEC)["status"] == "PASS"


@pytest.mark.parametrize("path,value", [(("metrics", "test", "recall"), 0.70), (("metrics", "test", "fpr"), 0.08),
                                         (("data", "group_overlap_total"), 1)])
def test_fail_on_any_blocking_violation(path, value):
    m = copy.deepcopy(GOOD)
    d = m
    for k in path[:-1]:
        d = d[k]
    d[path[-1]] = value
    rep = build_report(m, SPEC)
    assert rep["status"] == "FAIL" and rep["n_blocking_failed"] == 1


def test_warning_does_not_fail_but_is_reported():
    m = copy.deepcopy(GOOD)
    m["model"]["legit_path_flip_rate"] = 0.9
    rep = build_report(m, SPEC)
    assert rep["status"] == "PASS" and rep["n_warnings"] == 1
    assert "⚠️" in to_markdown(rep)


def test_missing_measurement_is_a_failure():
    m = copy.deepcopy(GOOD)
    del m["metrics"]["test"]["recall"]
    res = evaluate_checks(m, SPEC)
    assert decide(res) == "FAIL" and res[0]["note"] == "mesure absente"


def test_nan_metric_fails():
    m = copy.deepcopy(GOOD)
    m["metrics"]["test"]["recall"] = float("nan")
    assert build_report(m, SPEC)["status"] == "FAIL"


def test_boundary_values_are_inclusive():
    m = copy.deepcopy(GOOD)
    m["metrics"]["test"].update(recall=0.75, fpr=0.05)
    assert build_report(m, SPEC)["status"] == "PASS"


def test_real_thresholds_file_is_well_formed():
    import yaml

    from mlops.quality_gate.gate import OPS, THRESHOLDS
    spec = yaml.safe_load(THRESHOLDS.read_text(encoding="utf-8"))
    ids = [c["id"] for c in spec["checks"]]
    assert len(ids) == len(set(ids))
    for c in spec["checks"]:
        assert c["op"] in OPS and c["severity"] in {"blocking", "warning"}
        assert {"id", "source", "op", "threshold", "severity", "description"} <= c.keys()
