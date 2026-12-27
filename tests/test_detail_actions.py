"""详情页分析按钮与自动保存相关纯逻辑测试（不创建 GUI 窗口）。"""

from __future__ import annotations

import os

import desktop
from inventory import corrections, task


def test_capture_button_label() -> None:
    assert desktop.capture_button_label(False) == "开始截图"
    assert desktop.capture_button_label(True) == "结束截图"


def test_stop_capture_process_terminates_and_writes_manifest(tmp_path, monkeypatch) -> None:
    """结束截图：终止运行中的子进程并补写该轮 manifest；已退出则不动。"""
    written: list[tuple[str, str]] = []
    monkeypatch.setattr(
        desktop.manifest,
        "write_manifest",
        lambda tid, ph, d: written.append((tid, ph)) or d,
    )
    monkeypatch.setattr(
        desktop.task,
        "round_directory",
        lambda tid, ph: str(tmp_path / tid / ph),
    )

    class FakeProc:
        def __init__(self, running: bool) -> None:
            self.running = running
            self.terminated = False

        def poll(self):
            return None if self.running else 0

        def terminate(self) -> None:
            self.terminated = True
            self.running = False

        def wait(self, timeout=None):
            return 0

    running = FakeProc(True)
    assert desktop.stop_capture_process(running, "t1", task.PHASE_BEFORE) is True
    assert running.terminated is True
    assert written == [("t1", task.PHASE_BEFORE)]

    exited = FakeProc(False)
    assert desktop.stop_capture_process(exited, "t1", task.PHASE_AFTER) is False
    assert written == [("t1", task.PHASE_BEFORE)]  # 已退出进程不补写


def test_any_capture_running_and_task_filter() -> None:
    class FakeProc:
        def __init__(self, running: bool) -> None:
            self.running = running

        def poll(self):
            return None if self.running else 0

    app = object.__new__(desktop.DesktopApp)
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": FakeProc(True),
        "pid": 101,
    }
    assert app._any_capture_running() is True
    assert app._capture_active_for("t1") is True
    assert app._capture_active_for("t1", task.PHASE_BEFORE) is True
    assert app._capture_active_for("t1", task.PHASE_AFTER) is False
    assert app._capture_active_for("t2") is False
    assert app._capture_active_for(None) is False

    app._capture_session["proc"] = FakeProc(False)
    assert app._any_capture_running() is False
    assert app._capture_active_for("t1") is False
    app._capture_session = None
    assert app._any_capture_running() is False


def test_on_capture_finished_early_terminates_and_restores() -> None:
    class FakeProc:
        def __init__(self) -> None:
            self.running = True
            self.terminated = False

        def poll(self):
            return None if self.running else 0

        def terminate(self) -> None:
            self.terminated = True
            self.running = False

    app = object.__new__(desktop.DesktopApp)
    proc = FakeProc()
    session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": proc,
        "pid": 101,
    }
    calls: list[str] = []
    app._capture_session = session
    app.current_task = "t1"
    app._restore_window = lambda: calls.append("restore")
    app._refresh_task_list = lambda: calls.append("list")
    app._refresh_collect_area = lambda: calls.append("collect")

    app._on_capture_finished_early(session)

    assert proc.terminated is True
    assert app._capture_session is None
    assert calls == ["restore", "list", "collect"]
    # 已清理的会话再次收到标记不重复刷新/恢复。
    app._on_capture_finished_early(session)
    assert calls == ["restore", "list", "collect"]


def test_on_capture_finished_early_only_refreshes_owning_task() -> None:
    """任务 1 的采集结束时不刷新当前正在查看的任务 2 界面。"""

    class FakeProc:
        def __init__(self) -> None:
            self.running = True

        def poll(self):
            return None if self.running else 0

        def terminate(self) -> None:
            self.running = False

    app = object.__new__(desktop.DesktopApp)
    session = {
        "task_id": "t1",
        "phase": task.PHASE_AFTER,
        "proc": FakeProc(),
        "pid": 102,
    }
    calls: list[str] = []
    app._capture_session = session
    app.current_task = "t2"
    app._restore_window = lambda: calls.append("restore")
    app._refresh_task_list = lambda: calls.append("list")
    app._refresh_collect_area = lambda: calls.append("collect")

    app._on_capture_finished_early(session)

    assert app._capture_session is None
    assert calls == ["restore", "list"]


def test_analysis_button_spec_before_report(monkeypatch) -> None:
    monkeypatch.setattr(desktop, "phase_frames", lambda _tid, _ph: ["frame.png"])
    monkeypatch.setattr(desktop, "has_report", lambda _tid: False)
    spec = desktop.analysis_button_spec("t1")
    assert spec["text"] == "开始分析"
    assert spec["enabled"] is True


def test_analysis_button_spec_after_report(monkeypatch) -> None:
    """已出报告时按钮变「重新分析」，仍可点击，无需回到看板/菜单。"""
    monkeypatch.setattr(desktop, "phase_frames", lambda _tid, _ph: ["frame.png"])
    monkeypatch.setattr(desktop, "has_report", lambda _tid: True)
    spec = desktop.analysis_button_spec("t1")
    assert spec["text"] == "重新分析"
    assert spec["enabled"] is True


def test_analysis_button_spec_requires_both_rounds_ready(monkeypatch) -> None:
    """两轮都就绪（有截图或声明空背包）才可用；单侧截图不再自动放行。"""
    monkeypatch.setattr(
        desktop,
        "phase_frames",
        lambda _tid, ph: [] if ph == task.PHASE_AFTER else ["frame.png"],
    )
    monkeypatch.setattr(desktop, "has_report", lambda _tid: False)
    # 只有采集前有截图、采集后既无截图也未声明 -> 不可用（回退自动推断）。
    monkeypatch.setattr(desktop.empty_backpack, "is_declared", lambda *_a: False)
    assert desktop.analysis_button_spec("t1")["enabled"] is False

    # 采集后声明空背包 -> 两轮就绪，可用。
    monkeypatch.setattr(
        desktop.empty_backpack, "is_declared",
        lambda _tid, ph: ph == task.PHASE_AFTER,
    )
    assert desktop.analysis_button_spec("t1")["enabled"] is True

    # 两轮都没有截图、也没声明则无从分析。
    monkeypatch.setattr(desktop, "phase_frames", lambda _tid, _ph: [])
    monkeypatch.setattr(desktop.empty_backpack, "is_declared", lambda *_a: False)
    assert desktop.analysis_button_spec("t1")["enabled"] is False

    monkeypatch.setattr(desktop, "phase_frames", lambda _tid, _ph: ["frame.png"])
    busy = desktop.analysis_button_spec("t1", busy=True)
    assert busy["text"] == "分析中"
    assert busy["enabled"] is False


def test_analysis_button_spec_disabled_while_capturing(monkeypatch) -> None:
    """当前任务正在采集（帧仍在写入）时分析按钮禁用。"""
    monkeypatch.setattr(desktop, "phase_frames", lambda _tid, _ph: ["frame.png"])
    monkeypatch.setattr(desktop, "has_report", lambda _tid: False)
    assert desktop.analysis_button_spec("t1")["enabled"] is True
    checking = desktop.analysis_button_spec("t1", capturing=True)
    assert checking["text"] == "开始分析"
    assert checking["enabled"] is False


def test_candidate_material_ids_exclude_existing_and_follow_inventory_order() -> None:
    candidates = desktop.candidate_material_ids(
        {"喵喵草", "已有材料", "向阳花"}, {"已有材料"}
    )
    assert candidates == ["向阳花", "喵喵草"]


def test_clear_old_corrections_keeps_raw_evidence(tmp_path, monkeypatch) -> None:
    """重新分析清掉旧修正，但原始识别证据文件不被改动。"""
    analysis_dir = str(tmp_path / "analysis")
    os.makedirs(analysis_dir, exist_ok=True)
    monkeypatch.setattr(
        desktop, "paths_for_task", lambda _tid: {"analysis_dir": analysis_dir}
    )
    assert corrections.save_corrections(
        "t1",
        analysis_dir,
        [{"type": "set_material", "phase": "after", "material_id": "向阳花", "quantity": 7}],
    )
    assert len(corrections.load_corrections(analysis_dir)["payload"]["corrections"]) == 1

    raw_path = os.path.join(analysis_dir, "before_snapshot.json")
    raw_bytes = b'{"schema_version":1,"kind":"raw","payload":{}}'
    with open(raw_path, "wb") as handle:
        handle.write(raw_bytes)

    assert desktop.clear_old_corrections("t1") is True
    assert corrections.load_corrections(analysis_dir)["payload"]["corrections"] == []
    with open(raw_path, "rb") as handle:
        assert handle.read() == raw_bytes
