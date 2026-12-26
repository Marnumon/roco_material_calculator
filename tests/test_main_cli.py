"""采集 CLI 参数与轮次准备测试：只测解析与目录，不启动热键。"""

import os
import time
from datetime import datetime

import pytest

import main
from inventory import manifest, task


def test_parse_args_requires_phase() -> None:
    with pytest.raises(SystemExit):
        main.parse_args([])


def test_parse_args_before_with_optional_task_id() -> None:
    args = main.parse_args(["--phase", "before"])
    assert args.phase == "before" and args.task_id is None

    args = main.parse_args(["--phase", "after", "--task-id", "task-x"])
    assert args.phase == "after" and args.task_id == "task-x"


def test_parse_args_rejects_unknown_phase() -> None:
    with pytest.raises(SystemExit):
        main.parse_args(["--phase", "middle"])


def test_finalize_writes_before_marking_finished() -> None:
    """清单必须先落盘再标记结束，否则主循环会提前退出导致清单丢失。"""
    state: dict = {"finished": False}
    seen: list[bool] = []

    def writer():
        # writer 执行期间结束标记仍必须是 False
        seen.append(state["finished"])
        return "manifest.json"

    result = main.finalize_once(state, writer)

    assert result == "manifest.json"
    assert seen == [False]
    assert state["finished"] is True


def test_finalize_marks_finished_even_if_writer_raises() -> None:
    """写文件抛错时也要解除主循环，避免进程卡死。"""
    state: dict = {"finished": False}

    def writer():
        raise OSError("disk full")

    with pytest.raises(OSError):
        main.finalize_once(state, writer)

    assert state["finished"] is True


def test_finalize_is_idempotent() -> None:
    """Ctrl+Alt+Enter 与 Ctrl+C 都可能触发，只允许写一次。"""
    state: dict = {"finished": False}
    calls: list[int] = []

    def writer():
        calls.append(1)

    main.finalize_once(state, writer)
    main.finalize_once(state, writer)

    assert calls == [1]


def test_prepare_round_creates_phase_directory(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(task, "TASKS_DIR", str(tmp_path / "tasks"))
    monkeypatch.setattr(task, "CURRENT_TASK_PATH", str(tmp_path / "tasks" / "current.json"))

    task_id, directory = main.prepare_round(
        "before", now=datetime(2026, 12, 12, 16, 30, 0)
    )
    assert task_id == "20261212_163000"
    assert directory.endswith("before")
    import os

    assert os.path.isdir(directory)


def test_main_finish_announces_marker_and_exits_promptly(
    monkeypatch, tmp_path, capsys
) -> None:
    """热键结束：唤醒不再等 0.5s 轮询，且输出带 pid 的结束标记。"""
    monkeypatch.setattr(task, "TASKS_DIR", str(tmp_path / "tasks"))
    monkeypatch.setattr(
        task, "CURRENT_TASK_PATH", str(tmp_path / "tasks" / "current.json")
    )
    monkeypatch.setenv(manifest.CAPTURE_FINISH_ENV, "1")
    writes: list[tuple[str, str]] = []
    monkeypatch.setattr(
        manifest,
        "write_manifest",
        lambda tid, ph, d: writes.append((tid, ph)) or d,
    )

    class FakeListener:
        def __init__(self) -> None:
            self.stopped = False

        def stop(self) -> None:
            self.stopped = True

    listener = FakeListener()

    def fake_hotkey(**kwargs):
        # 模拟 Ctrl+Alt+Enter 回调在监听线程里立即触发。
        kwargs["on_finish"](None)
        return listener, object()

    monkeypatch.setattr(main.capture, "start_manual_capture_hotkey", fake_hotkey)

    started = time.monotonic()
    rc = main.main(["--phase", "before", "--task-id", "task-marker"])
    elapsed = time.monotonic() - started

    assert rc == 0
    assert elapsed < 1.0
    assert writes == [("task-marker", "before")]
    assert listener.stopped is True
    out = capsys.readouterr().out
    assert manifest.finish_marker("before", os.getpid()) in out


def test_main_finish_announces_marker_and_exits_promptly(
    monkeypatch, tmp_path, capsys
) -> None:
    """热键结束：唤醒不再等 0.5s 轮询，且输出带 pid 的结束标记。"""
    monkeypatch.setattr(task, "TASKS_DIR", str(tmp_path / "tasks"))
    monkeypatch.setattr(
        task, "CURRENT_TASK_PATH", str(tmp_path / "tasks" / "current.json")
    )
    monkeypatch.setenv(manifest.CAPTURE_FINISH_ENV, "1")
    writes: list[tuple[str, str]] = []
    monkeypatch.setattr(
        manifest,
        "write_manifest",
        lambda tid, ph, d: writes.append((tid, ph)) or d,
    )

    class FakeListener:
        def __init__(self) -> None:
            self.stopped = False

        def stop(self) -> None:
            self.stopped = True

    listener = FakeListener()

    def fake_hotkey(**kwargs):
        # 模拟 Ctrl+Alt+Enter 回调在监听线程里立即触发。
        kwargs["on_finish"](None)
        return listener, object()

    monkeypatch.setattr(main.capture, "start_manual_capture_hotkey", fake_hotkey)

    started = time.monotonic()
    rc = main.main(["--phase", "before", "--task-id", "task-marker"])
    elapsed = time.monotonic() - started

    assert rc == 0
    assert elapsed < 1.0
    assert writes == [("task-marker", "before")]
    assert listener.stopped is True
    out = capsys.readouterr().out
    assert manifest.finish_marker("before", os.getpid()) in out
