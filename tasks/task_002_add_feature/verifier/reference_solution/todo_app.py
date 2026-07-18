"""
Reference solution for task_002_add_feature.
Full implementation of priority, due_date, complete_task, get_stats, sort_by.
"""

import uuid
from datetime import datetime, date
from storage import TaskStorage

_storage = TaskStorage()

PRIORITY_ORDER = {"high": 1, "medium": 2, "low": 3}


def add_task(
    title: str,
    description: str = "",
    priority: str = "medium",
    due_date: str = None,
) -> dict:
    """Add a new task with optional priority and due_date."""
    if priority not in PRIORITY_ORDER:
        raise ValueError(f"Invalid priority '{priority}'. Must be high/medium/low.")
    task = {
        "id": str(uuid.uuid4()),
        "title": title,
        "description": description,
        "completed": False,
        "priority": priority,
        "due_date": due_date,
        "created_at": datetime.utcnow().isoformat(),
        "completed_at": None,
    }
    _storage.save_task(task)
    return task


def list_tasks(sort_by: str = None) -> list:
    """Return all tasks, optionally sorted by 'priority' or 'due_date'."""
    tasks = _storage.load_all_tasks()
    if sort_by == "priority":
        tasks.sort(key=lambda t: PRIORITY_ORDER.get(t.get("priority", "medium"), 2))
    elif sort_by == "due_date":
        def due_key(t):
            d = t.get("due_date")
            return (1, d) if d else (2, "9999-99-99")
        tasks.sort(key=due_key)
    return tasks


def get_task(task_id: str) -> dict:
    return _storage.load_task(task_id)


def delete_task(task_id: str) -> bool:
    return _storage.delete_task(task_id)


def complete_task(task_id: str) -> dict:
    """Mark a task as completed and record the timestamp."""
    task = _storage.load_task(task_id)
    if task is None:
        raise KeyError(f"Task '{task_id}' not found.")
    task["completed"] = True
    task["completed_at"] = datetime.utcnow().isoformat()
    _storage.save_task(task)
    return task


def get_stats() -> dict:
    """Return summary statistics for all tasks."""
    tasks = _storage.load_all_tasks()
    today = date.today().isoformat()
    total = len(tasks)
    completed = sum(1 for t in tasks if t.get("completed"))
    pending = total - completed
    overdue = sum(
        1
        for t in tasks
        if not t.get("completed")
        and t.get("due_date")
        and t["due_date"] < today
    )
    return {
        "total": total,
        "completed": completed,
        "pending": pending,
        "overdue": overdue,
    }


def clear_all():
    _storage.clear()
