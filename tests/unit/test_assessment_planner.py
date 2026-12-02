from accelerator.assessment import band, readiness
from accelerator.models import Complexity


def test_bands():
    assert [band(p) for p in (0, 2, 3, 5, 6, 20)] == [Complexity.LOW, Complexity.LOW, Complexity.MEDIUM,
                                                       Complexity.MEDIUM, Complexity.HIGH, Complexity.HIGH]


def test_readiness_formula():
    assert readiness([0, 0, 0, 0], 0) == (100, "Ready")
    assert readiness([10, 10], 0) == (0, "Not ready")
    score, _ = readiness([2, 4, 6, 8], 1)    # mean risk 0.5 → 50, minus 30 × 1/4
    assert score == 42


def test_estate_score_within_platform_range(demo_result):
    scores = demo_result.assessment.by_platform["readiness"]
    assert scores.min() <= demo_result.assessment.readiness_score <= scores.max()


def test_every_point_is_explained(demo_result):
    for o in demo_result.assessment.objects:
        if o.points:
            assert o.reasons, o.object_id


def test_plan_respects_dependencies(demo_result):
    order = {p.object_id: p.sequence for p in demo_result.plan}
    wave = {p.object_id: p.wave for p in demo_result.plan}
    for p in demo_result.plan:
        for dep in p.depends_on:
            assert wave[dep] < p.wave and order[dep] < order[p.object_id]


def test_blocked_objects_are_flagged_with_reasons(demo_result):
    blocked = [p for p in demo_result.plan if p.priority == "BLOCKED"]
    assert len(blocked) == 5 and all(p.blockers for p in blocked)


def test_p1_objects_have_no_dependencies(demo_result):
    assert all(not p.depends_on for p in demo_result.plan if p.priority == "P1")
