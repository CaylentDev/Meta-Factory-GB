"""Pytest entrypoint wrapping the Phase 0 verification suite."""
from run_phase0_suite import run_all


def test_phase0_all_positive_and_negative_invariants():
    report = run_all()
    assert report["exit_code"] == 0
    assert report["summary"]["total"] == 19
    assert report["summary"]["positive"] == 6
    assert report["summary"]["negative"] == 13
    assert report["summary"]["failed"] == 0
