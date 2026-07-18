"""
Automated verifier for task_002_add_feature.

Checks:
  - add_task() accepts priority and due_date
  - list_tasks(sort_by='priority') returns high-priority first
  - list_tasks(sort_by='due_date') returns tasks with dates first, then None
  - complete_task() marks a task done with timestamp
  - get_stats() returns correct total/completed/pending/overdue counts
"""

import sys
import os
import difflib
import json
import pytest
from datetime import date, timedelta

REPO_PATH = os.environ.get("REPO_PATH", os.path.dirname(__file__) + "/../repo")
REFERENCE_PATH = os.path.join(os.path.dirname(__file__), "reference_solution")

sys.path.insert(0, REPO_PATH)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def clean_state():
    import todo_app
    todo_app.clear_all()
    yield
    todo_app.clear_all()


# ---------------------------------------------------------------------------
# Tests: add_task with priority and due_date
# ---------------------------------------------------------------------------

def test_add_task_default_priority():
    import todo_app
    t = todo_app.add_task("Buy groceries")
    assert t.get("priority") == "medium"


def test_add_task_high_priority():
    import todo_app
    t = todo_app.add_task("Deploy hotfix", priority="high")
    assert t.get("priority") == "high"


def test_add_task_invalid_priority():
    import todo_app
    with pytest.raises((ValueError, KeyError)):
        todo_app.add_task("Bad task", priority="urgent")


def test_add_task_with_due_date():
    import todo_app
    t = todo_app.add_task("Submit report", due_date="2030-12-31")
    assert t.get("due_date") == "2030-12-31"


def test_add_task_default_due_date_is_none():
    import todo_app
    t = todo_app.add_task("Casual task")
    assert t.get("due_date") is None


# ---------------------------------------------------------------------------
# Tests: list_tasks with sort_by
# ---------------------------------------------------------------------------

def test_list_tasks_sort_by_priority():
    import todo_app
    todo_app.add_task("Low task", priority="low")
    todo_app.add_task("High task", priority="high")
    todo_app.add_task("Medium task", priority="medium")

    tasks = todo_app.list_tasks(sort_by="priority")
    priorities = [t["priority"] for t in tasks]
    assert priorities[0] == "high", f"Expected 'high' first, got: {priorities}"
    assert priorities[-1] == "low", f"Expected 'low' last, got: {priorities}"


def test_list_tasks_sort_by_due_date():
    import todo_app
    todo_app.add_task("No date task")
    todo_app.add_task("Later task", due_date="2030-06-15")
    todo_app.add_task("Earlier task", due_date="2025-01-01")

    tasks = todo_app.list_tasks(sort_by="due_date")
    # Tasks with dates come first, None last
    assert tasks[-1].get("due_date") is None, \
        f"Task with no date should be last: {[t.get('due_date') for t in tasks]}"
    # First date should be earlier
    assert tasks[0].get("due_date") is not None


def test_list_tasks_no_sort():
    import todo_app
    todo_app.add_task("Task A")
    todo_app.add_task("Task B")
    tasks = todo_app.list_tasks()
    assert len(tasks) == 2


# ---------------------------------------------------------------------------
# Tests: complete_task
# ---------------------------------------------------------------------------

def test_complete_task_marks_done():
    import todo_app
    t = todo_app.add_task("Write docs")
    result = todo_app.complete_task(t["id"])
    assert result["completed"] is True


def test_complete_task_records_timestamp():
    import todo_app
    t = todo_app.add_task("Finish report")
    result = todo_app.complete_task(t["id"])
    assert result.get("completed_at") is not None
    assert isinstance(result["completed_at"], str)
    assert len(result["completed_at"]) > 0


def test_complete_task_not_found():
    import todo_app
    with pytest.raises((KeyError, ValueError, LookupError)):
        todo_app.complete_task("nonexistent-id-000")


def test_complete_task_persists():
    import todo_app
    t = todo_app.add_task("Persistent task")
    todo_app.complete_task(t["id"])
    fetched = todo_app.get_task(t["id"])
    assert fetched["completed"] is True


# ---------------------------------------------------------------------------
# Tests: get_stats
# ---------------------------------------------------------------------------

def test_get_stats_empty():
    import todo_app
    stats = todo_app.get_stats()
    assert stats["total"] == 0
    assert stats["completed"] == 0
    assert stats["pending"] == 0
    assert stats["overdue"] == 0


def test_get_stats_counts():
    import todo_app
    t1 = todo_app.add_task("Task 1")
    t2 = todo_app.add_task("Task 2")
    todo_app.complete_task(t1["id"])

    stats = todo_app.get_stats()
    assert stats["total"] == 2
    assert stats["completed"] == 1
    assert stats["pending"] == 1


def test_get_stats_overdue():
    import todo_app
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    future = (date.today() + timedelta(days=30)).isoformat()
    todo_app.add_task("Overdue task", due_date=yesterday)
    todo_app.add_task("Future task", due_date=future)

    stats = todo_app.get_stats()
    assert stats["overdue"] == 1


def test_get_stats_completed_not_overdue():
    import todo_app
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    t = todo_app.add_task("Done overdue", due_date=yesterday)
    todo_app.complete_task(t["id"])

    stats = todo_app.get_stats()
    assert stats["overdue"] == 0  # completed tasks not counted as overdue


# ---------------------------------------------------------------------------
# Diff similarity score
# ---------------------------------------------------------------------------

def _file_lines(filepath: str):
    try:
        with open(filepath, "r") as f:
            return f.readlines()
    except FileNotFoundError:
        return []


def compute_similarity_score() -> dict:
    files_to_check = ["todo_app.py", "storage.py"]
    scores = {}
    for fname in files_to_check:
        agent_lines = _file_lines(os.path.join(REPO_PATH, fname))
        ref_lines = _file_lines(os.path.join(REFERENCE_PATH, fname))
        if not ref_lines:
            scores[fname] = 1.0
            continue
        ratio = difflib.SequenceMatcher(None, agent_lines, ref_lines).ratio()
        scores[fname] = round(ratio, 4)
    overall = round(sum(scores.values()) / len(scores), 4) if scores else 0.0
    return {"per_file": scores, "overall": overall}


def test_diff_similarity_score(tmp_path):
    score_data = compute_similarity_score()
    output_file = os.environ.get(
        "SCORE_OUTPUT_PATH", str(tmp_path / "similarity_score.json")
    )
    with open(output_file, "w") as f:
        json.dump(score_data, f, indent=2)
    print(f"\n[Verifier] Similarity scores: {score_data}")
    assert score_data["overall"] >= 0.0


if __name__ == "__main__":
    score = compute_similarity_score()
    print(json.dumps(score, indent=2))
    sys.exit(pytest.main([__file__, "-v"]))
