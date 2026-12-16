"""Offline deterministic CI tests for Freefall Turbo JEPA router & patch integrity."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "jepa_router"))

from desktop_stream import ACTIONS  # noqa: E402
from jepa_attention_router import GoalConditionedJEPARouter  # noqa: E402
from run_kimi_benchmark import collect_training_trajectories  # noqa: E402
from test_closed_loop_kimi import run_stress_test  # noqa: E402


def test_jepa_router_150_frame_stress_benchmark():
    f_t, acts, f_next = collect_training_trajectories(num_steps=380)
    router = GoalConditionedJEPARouter(num_actions=len(ACTIONS), latent_dim=32)
    router.train_self_supervised(f_t, acts, f_next, epochs=180, lr=0.055, l1_gate=0.16)

    stress = run_stress_test(router)
    assert stress["total_frames"] == 150
    assert stress["action_recall"].startswith("30/30"), stress
    assert stress["jepa_nuisance_false_positives"].startswith("0/115"), stress


def test_patch_and_benchmark_artifacts_exist_and_are_valid():
    patch_path = ROOT / "patches" / "freefall-turbo.patch"
    assert patch_path.is_file()
    patch_text = patch_path.read_text(encoding="utf-8")
    assert "src/freefall/brain/loop.py" in patch_text
    assert "app/Sources/FreefallCore/Safety.swift" in patch_text
    assert "app/Sources/FreefallClient/Capture.swift" in patch_text
    assert "src/freefall/decide/local.py" in patch_text

    bench_path = ROOT / "benchmarks" / "closed_loop_results.json"
    data = json.loads(bench_path.read_text(encoding="utf-8"))
    assert data["closed_loop_jepa"]["goal_completed"] is True
    assert data["closed_loop_full"]["goal_completed"] is False
    assert data["closed_loop_jepa"]["prompt_tokens"] < data["closed_loop_full"]["prompt_tokens"]
