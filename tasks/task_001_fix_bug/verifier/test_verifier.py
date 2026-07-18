"""
Automated verifier for task_001_fix_bug.

Tests:
  - divide() raises ValueError (not ZeroDivisionError) on b=0
  - divide() returns correct quotient for non-zero divisor
  - get_last_n_results() returns the correct LAST n items
  - history tracking is accurate

Also computes a diff-based similarity score between the agent's
modified files and the reference solution.
"""

import sys
import os
import difflib
import json
import pytest

# Allow importing from the task repo (passed as REPO_PATH env var or parent dir)
REPO_PATH = os.environ.get("REPO_PATH", os.path.dirname(__file__) + "/../repo")
REFERENCE_PATH = os.path.join(os.path.dirname(__file__), "reference_solution")

sys.path.insert(0, REPO_PATH)


# ---------------------------------------------------------------------------
# Functional tests
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def fresh_history():
    """Ensure a clean history before each test."""
    import calculator
    calculator.clear_history()
    yield
    calculator.clear_history()


def test_divide_raises_value_error_on_zero():
    import calculator
    with pytest.raises(ValueError, match="Cannot divide by zero"):
        calculator.divide(10, 0)


def test_divide_does_not_raise_zero_division_error():
    """Ensure the raw ZeroDivisionError is NOT propagated."""
    import calculator
    try:
        calculator.divide(5, 0)
        pytest.fail("Should have raised ValueError")
    except ZeroDivisionError:
        pytest.fail("Should raise ValueError, not ZeroDivisionError")
    except ValueError:
        pass  # correct


def test_divide_returns_correct_result():
    import calculator
    assert calculator.divide(10, 2) == pytest.approx(5.0)
    assert calculator.divide(7, 2) == pytest.approx(3.5)
    assert calculator.divide(-9, 3) == pytest.approx(-3.0)


def test_get_last_n_returns_most_recent():
    import calculator
    calculator.add(1, 2)        # entry 0
    calculator.subtract(5, 3)   # entry 1
    calculator.multiply(4, 4)   # entry 2
    calculator.add(10, 10)      # entry 3

    last2 = calculator.get_last_n(2)
    assert len(last2) == 2, f"Expected 2 entries, got {len(last2)}: {last2}"
    # Most recent entry must be present
    assert any("10 + 10" in entry for entry in last2), \
        f"Most recent entry missing from last2: {last2}"


def test_get_last_n_edge_cases():
    import calculator
    calculator.add(1, 1)
    calculator.add(2, 2)

    assert calculator.get_last_n(0) == []
    assert len(calculator.get_last_n(100)) == 2  # more than available


def test_add_subtract_multiply():
    import calculator
    assert calculator.add(3, 4) == 7
    assert calculator.subtract(10, 6) == 4
    assert calculator.multiply(3, 7) == 21


def test_history_records_operations():
    import calculator
    calculator.add(1, 2)
    calculator.multiply(3, 4)
    hist = calculator.get_history()
    assert len(hist) == 2
    assert "1 + 2" in hist[0]
    assert "3 * 4" in hist[1]


# ---------------------------------------------------------------------------
# Diff-based similarity scoring
# ---------------------------------------------------------------------------

def _file_lines(filepath: str):
    try:
        with open(filepath, "r") as f:
            return f.readlines()
    except FileNotFoundError:
        return []


def compute_similarity_score() -> dict:
    """
    Compare each modified file against the reference solution.
    Returns a dict with per-file similarity scores and an overall score.
    """
    files_to_check = ["calculator.py", "history.py"]
    scores = {}

    for fname in files_to_check:
        agent_lines = _file_lines(os.path.join(REPO_PATH, fname))
        ref_lines = _file_lines(os.path.join(REFERENCE_PATH, fname))
        if not ref_lines:
            scores[fname] = 1.0  # no reference, treat as perfect
            continue
        ratio = difflib.SequenceMatcher(None, agent_lines, ref_lines).ratio()
        scores[fname] = round(ratio, 4)

    overall = round(sum(scores.values()) / len(scores), 4) if scores else 0.0
    return {"per_file": scores, "overall": overall}


def test_diff_similarity_score(tmp_path):
    """Write similarity score to a JSON file for the harness to pick up."""
    score_data = compute_similarity_score()
    output_file = os.environ.get(
        "SCORE_OUTPUT_PATH",
        str(tmp_path / "similarity_score.json")
    )
    with open(output_file, "w") as f:
        json.dump(score_data, f, indent=2)
    print(f"\n[Verifier] Similarity scores: {score_data}")
    # Soft threshold — warn but don't fail on score alone
    assert score_data["overall"] >= 0.0  # always passes; score is informational


# ---------------------------------------------------------------------------
# Entry point for standalone use
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    score = compute_similarity_score()
    print(json.dumps(score, indent=2))
    sys.exit(pytest.main([__file__, "-v"]))
