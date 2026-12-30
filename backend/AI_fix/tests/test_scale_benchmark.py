from backend.AI_fix.evaluation import scale


def test_matrix_exercises_delivery_routing_and_review():
    report = scale.run(2)
    assert report["regression_patterns"] == 16
    assert report["n"] == len(scale.SCENARIOS) * 2
    assert report["failures"] == [], report
    assert report["by_scenario"]["fallback"]["backup_calls"] == 2
    assert report["by_scenario"]["multi_file"]["unverified"] == 2
    assert report["by_scenario"]["multi_retry"]["unverified"] == 2
    assert report["by_scenario"]["wrong_path"]["no_fix"] == 2
    assert report["by_scenario"]["partial"]["behavior_mismatches"] == 2
    assert report["by_scenario"]["partial"]["public_unverified"] == 2
    assert report["suite"] == scale.run(2)["suite"]


def test_scoring_detects_wrong_delivery():
    from types import SimpleNamespace
    result = SimpleNamespace(status="verified", candidate="wrong", diff="patch", checks={},
                             patch_strategy="exact")
    assert "candidate" in scale.errors(result, "verified", "right", "exact")
    assert "unexpected_patch" in scale.errors(result, "no_fix", "", None)

