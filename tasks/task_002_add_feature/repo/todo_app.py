"""
To-Do CLI Application — incomplete version (task_002_add_feature).

Currently supports only basic add/list operations.
Missing: priority, due_date, sort_by, complete_task(), get_stats().
"""

import uuid
from datetime import datetime
from storage import TaskStorage

_storage = TaskStorage()


def add_task(title: str, description: str = "") -> dict:
    """Add a new task and return it.
    
    TODO: Add support for `priority` and `due_date` parameters.
    """
    task = {
        "id": str(uuid.uuid4()),
        "title": title,
        "description": description,
        "completed": False,
        "created_at": datetime.utcnow().isoformat(),
        # Missing: priority, due_date, completed_at
    }
    _storage.save_task(task)
    return task


def list_tasks(sort_by: str = None) -> list:
    """Return all tasks.
    
    TODO: Implement sort_by='priority' and sort_by='due_date'.
    Currently ignores sort_by entirely.
    """
    tasks = _storage.load_all_tasks()
    # sort_by is ignored — feature not implemented
    return tasks


def get_task(task_id: str) -> dict:
    """Return a single task by ID, or None if not found."""
    return _storage.load_task(task_id)


def delete_task(task_id: str) -> bool:
    """Delete a task by ID. Returns True if deleted, False if not found."""
    return _storage.delete_task(task_id)


# TODO: Implement complete_task(task_id) -> dict
# TODO: Implement get_stats() -> dict


def clear_all():
    """Remove all tasks (used in tests)."""
    _storage.clear()
