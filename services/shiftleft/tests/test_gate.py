import pytest

from app.gate import Finding, apply_gate


def finding(confidence: float) -> Finding:
    return Finding(
        file="app.py",
        line=1,
        function="f",
        cwe="CWE-89",
        confidence=confidence,
        explanation="test",
    )


def test_gate_splits_at_threshold() -> None:
    result = apply_gate([finding(0.9), finding(0.5)], threshold=0.7)
    assert result.failed is True
    assert [item.confidence for item in result.blocking] == [0.9]
    assert [item.confidence for item in result.advisory] == [0.5]


def test_gate_passes_when_nothing_reaches_threshold() -> None:
    result = apply_gate([finding(0.2)], threshold=0.7)
    assert result.failed is False
    assert result.blocking == []


def test_gate_rejects_invalid_threshold() -> None:
    with pytest.raises(ValueError):
        apply_gate([], threshold=1.5)
