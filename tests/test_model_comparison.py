import json
from pathlib import Path

import pytest
from combined_model_benchmark import schedule
from local_model_benchmark import ALL_CASES
from model_comparison_summary import summarize

from backend.ollama import LLAMA, MODEL
from backend import config


def test_evaluation_pin_does_not_enable_operator_use(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPSPILOT_MODEL_TAG", LLAMA)
    monkeypatch.setenv("OPSPILOT_LOCAL_MODEL", "1")
    monkeypatch.setenv("OLLAMA_NO_CLOUD", "1")
    monkeypatch.setattr(config, "RUNTIME_MODELS", frozenset({MODEL}))
    assert not config.Settings.from_env().local_model
    monkeypatch.setenv("OPSPILOT_MODEL_TAG", MODEL)
    assert config.Settings.from_env().local_model
    monkeypatch.delenv("OLLAMA_NO_CLOUD")
    assert not config.Settings.from_env().local_model


def test_counterbalanced_schedule_keeps_every_case() -> None:
    pairs = schedule(True)
    assert len(pairs) == len(ALL_CASES) * 2
    for index, case in enumerate(ALL_CASES):
        expected = (MODEL, LLAMA) if index % 2 == 0 else (LLAMA, MODEL)
        assert pairs[index * 2 : index * 2 + 2] == [(case, model) for model in expected]


def test_interruption_remains_in_reliability_and_class_denominators(
    tmp_path: Path,
) -> None:
    trials, samples = tmp_path / "trials.jsonl", tmp_path / "samples.csv"
    trials.write_text(
        json.dumps(
            {
                "model": LLAMA,
                "scenario": "healthy",
                "residency": "cold",
                "started": "2026-12-08T10:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    samples.write_text(
        "utc,available_mib,daemon_runner_ws_bytes,pages_in_s,pages_out_s,power\n",
        encoding="ascii",
    )
    row = summarize(trials, samples)[LLAMA]["all"]
    assert row["started"] == row["interrupted"] == row["expected_stop"] == 1
    assert row.get("correct_stop", 0) == row.get("passed", 0) == 0
