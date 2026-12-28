"""任务/轮次目录管理测试：合成目录，不触碰真实 data/tasks。"""

from datetime import datetime

import pytest

from inventory import task


def test_task_id_from_timestamp() -> None:
    assert task.generate_task_id(datetime(2026, 12, 12, 16, 20, 5)) == "20261212_162005"


def test_validate_task_id_and_phase() -> None:
    assert task.is_valid_task_id("20261212_162005")
    assert task.is_valid_task_id("task-1_a")
    assert not task.is_valid_task_id("../escape")
    assert task.is_valid_phase("before") and task.is_valid_phase("after")
    assert not task.is_valid_phase("middle")


def test_round_directories_separate_phases() -> None:
    before = task.round_directory("task-001", "before")
    after = task.round_directory("task-001", "after")
    assert before.endswith("task-001/before") or before.endswith("task-001\\before")
    assert before != after
    with pytest.raises(ValueError):
        task.round_directory("task-001", "bad")


def test_resolve_task_id_generates_new_for_before(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(task, "TASKS_DIR", str(tmp_path / "tasks"))
    monkeypatch.setattr(task, "CURRENT_TASK_PATH", str(tmp_path / "tasks" / "current_task.json"))

    first = task.resolve_task_id("before", now=datetime(2026, 12, 12, 16, 20, 5))
    second = task.resolve_task_id("before", now=datetime(2026, 12, 12, 16, 25, 0))

    assert first == "20261212_162005"
    assert second == "20261212_162500"  # 每次 BEFORE 开启新任务
    assert task.read_current_task_id() == second


def test_after_reuses_current_task(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(task, "TASKS_DIR", str(tmp_path / "tasks"))
    monkeypatch.setattr(task, "CURRENT_TASK_PATH", str(tmp_path / "tasks" / "current_task.json"))

    task.write_current_task_id("my_task")
    assert task.resolve_task_id("after") == "my_task"


def test_after_without_current_task_raises(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(task, "CURRENT_TASK_PATH", str(tmp_path / "missing.json"))
    with pytest.raises(ValueError, match="没有当前任务"):
        task.resolve_task_id("after")


def test_explicit_task_id_overrides(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(task, "CURRENT_TASK_PATH", str(tmp_path / "current.json"))
    assert task.resolve_task_id("after", explicit="chosen") == "chosen"
    assert task.read_current_task_id() == "chosen"


def test_clear_current_task_id_removes_pointer(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(task, "CURRENT_TASK_PATH", str(tmp_path / "current.json"))
    task.write_current_task_id("t1")

    # 指定了不匹配的任务时不误清。
    assert task.clear_current_task_id("t2") is False
    assert task.read_current_task_id() == "t1"

    assert task.clear_current_task_id("t1") is True
    assert task.read_current_task_id() is None
    # 文件已不存在再清视为成功。
    assert task.clear_current_task_id("t1") is True



def test_frame_filename_and_parse() -> None:
    name = task.frame_filename("20261227_153000", "before", 7)
    assert name == "20261227_153000_before_007.png"
    assert task.parse_frame_name(name) == 7
    assert task.parse_frame_name(name, "20261227_153000", "before") == 7
    assert task.parse_frame_name(name, "20261227_153000", "after") is None
    assert task.parse_frame_name(name, "other", "before") is None
    assert task.parse_frame_name("frame_007.png") is None
    assert task.parse_frame_name("20261227_153000_before_abc.png") is None


def test_frame_filename_rejects_invalid_args() -> None:
    with pytest.raises(ValueError):
        task.frame_filename("../bad", "before", 1)
    with pytest.raises(ValueError):
        task.frame_filename("t1", "middle", 1)
