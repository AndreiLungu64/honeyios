"""The Python classifier must give the TS classifier's features and verdicts on every recorded session
(full, and cut in half as a live unfinished session)."""

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from honeyios.collector.classifier import classify, compute_features
from honeyios.shared.events import parse_event

CASES: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "golden" / "classifier.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", CASES, ids=[f"{c['sessionId'][:8]}-{c['variant']}" for c in CASES])
def test_case(case: dict[str, Any]) -> None:
    events = [parse_event(e) for e in case["events"]]
    features = compute_features(events).model_dump(by_alias=True)
    for key, expected in case["features"].items():
        actual = features[key]
        if isinstance(expected, float) or isinstance(actual, float):
            assert actual == pytest.approx(expected), key
        else:
            assert actual == expected, key
    assert asdict(classify(compute_features(events))) == case["verdict"]
