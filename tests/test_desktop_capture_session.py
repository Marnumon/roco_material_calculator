"""采集会话归属测试：单会话绑定任务与阶段，切换/结束/删除不串台。"""

from __future__ import annotations

import queue

import desktop
from inventory import manifest, task


class FakeProc:
    def __init__(self, pid: int = 100, running: bool = True) -> None:
        self.pid = pid
        self.running = running
        self.terminated = False
        self.waited = False

    def poll(self):
        return None if self.running else 0

    def terminate(self) -> None:
        self.terminated = True
        self.running = False

    def wait(self, timeout=None):
        self.waited = True
        return 0

    def kill(self) -> None:
        self.terminated = True
        self.running = False


class FakeButton:
    def __init__(self) -> None:
        self.text = None

    def configure(self, **kwargs) -> None:
        if "text" in kwargs:
            self.text = kwargs["text"]


class FakeAnalyzeButton:
    def __init__(self) -> None:
        self.text = None
        self.state = None

    def configure(self, **kwargs) -> None:
        self.text = kwargs.get("text", self.text)
        self.state = kwargs.get("state", self.state)


class FakeRoot:
    def __init__(self) -> None:
        self.scheduled: list[tuple[int, object]] = []

    def after(self, delay: int, callback: object) -> None:
        self.scheduled.append((delay, callback))


def _make_app(current_task: str | None = "t2") -> desktop.DesktopApp:
    app = object.__new__(desktop.DesktopApp)
    app.current_task = current_task
    app._capture_session = None
    app._capture_buttons = {}
    app.calls = []
    app.output = queue.Queue()
    app._refresh_task_list = lambda: app.calls.append("list")
    app._refresh_collect_area = lambda: app.calls.append("collect")
    app._minimize_window = lambda: app.calls.append("minimize")
    app._restore_window = lambda: app.calls.append("restore")
    return app


def test_capture_button_only_marks_owning_task_and_phase() -> None:
    app = _make_app(current_task="t2")
    app._capture_buttons = {"before": FakeButton(), "after": FakeButton()}
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": FakeProc(pid=101),
        "pid": 101,
    }

    # 任务 2 任何阶段都不应显示「结束截图」。
    app._refresh_capture_button(task.PHASE_BEFORE)
    app._refresh_capture_button(task.PHASE_AFTER)
    assert app._capture_buttons["before"].text == "开始截图"
    assert app._capture_buttons["after"].text == "开始截图"

    # 回到任务 1：只有正在采集的采集前阶段显示「结束截图」。
    app.current_task = "t1"
    app._refresh_capture_button(task.PHASE_BEFORE)
    app._refresh_capture_button(task.PHASE_AFTER)
    assert app._capture_buttons["before"].text == "结束截图"
    assert app._capture_buttons["after"].text == "开始截图"


def test_toggle_on_other_task_starts_new_session(monkeypatch) -> None:
    app = _make_app(current_task="t2")
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": FakeProc(pid=101),
        "pid": 101,
    }
    calls: list[tuple[str, str | None]] = []
    app._start_hotkey_capture = lambda phase: calls.append(("start", phase))
    app._finish_hotkey_capture = lambda: calls.append(("finish", None))

    app._toggle_hotkey_capture(task.PHASE_BEFORE)
    assert calls == [("start", task.PHASE_BEFORE)]

    # 只有当前任务+阶段的会话才走「结束截图」。
    app.current_task = "t1"
    app._toggle_hotkey_capture(task.PHASE_BEFORE)
    assert calls[-1] == ("finish", None)
    app._toggle_hotkey_capture(task.PHASE_AFTER)
    assert calls[-1] == ("start", task.PHASE_AFTER)


def test_start_capture_on_another_task_ends_old_session_for_its_own_task(monkeypatch) -> None:
    app = _make_app(current_task="t2")
    old_proc = FakeProc(pid=101)
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": old_proc,
        "pid": 101,
    }
    stopped: list[tuple[int, str, str]] = []
    started: list[tuple[str, str]] = []
    new_proc = FakeProc(pid=202)

    def fake_stop(proc, task_id, phase):
        stopped.append((proc.pid, task_id, phase))
        proc.running = False
        return True

    class FakeThread:
        def __init__(self, target, args, daemon=True) -> None:
            self.target = target
            self.args = args

        def start(self) -> None:
            pass

    monkeypatch.setattr(desktop, "stop_capture_process", fake_stop)
    monkeypatch.setattr(
        desktop,
        "start_process",
        lambda kind, task_id: started.append((kind, task_id)) or new_proc,
    )
    monkeypatch.setattr(desktop.threading, "Thread", FakeThread)

    app._start_hotkey_capture(task.PHASE_BEFORE)

    # 旧会话按它自己的任务与阶段收尾，新会话绑定当前查看的任务 2。
    assert stopped == [(101, "t1", task.PHASE_BEFORE)]
    assert started == [("capture_before", "t2")]
    assert app._capture_session is not None
    assert app._capture_session["task_id"] == "t2"
    assert app._capture_session["phase"] == task.PHASE_BEFORE
    assert app._capture_session["proc"] is new_proc
    assert app._capture_session["pid"] == 202
    assert "list" in app.calls
    assert "collect" not in app.calls  # 当前在任务 2，不刷新任务 1 的采集区
    assert "minimize" in app.calls


def test_finish_capture_uses_session_task_not_current_task(monkeypatch) -> None:
    app = _make_app(current_task="t2")
    proc = FakeProc(pid=101)
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_AFTER,
        "proc": proc,
        "pid": 101,
    }
    stopped: list[tuple[int, str, str]] = []

    def fake_stop(proc_arg, task_id, phase):
        stopped.append((proc_arg.pid, task_id, phase))
        proc_arg.running = False
        return True

    monkeypatch.setattr(desktop, "stop_capture_process", fake_stop)

    app._finish_hotkey_capture()

    assert stopped == [(101, "t1", task.PHASE_AFTER)]
    assert app._capture_session is None
    assert app.calls == ["list"]  # 任务 2 页面无需刷新采集区

    # 当前查看的就是会话所属任务时，额外刷新采集区。
    app.current_task = "t1"
    app.calls.clear()
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_AFTER,
        "proc": FakeProc(pid=103),
        "pid": 103,
    }
    app._finish_hotkey_capture()
    assert app.calls == ["list", "collect"]


def test_delete_task_stops_its_capture_before_removing(monkeypatch) -> None:
    app = _make_app(current_task="t1")
    proc = FakeProc(pid=101)
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": proc,
        "pid": 101,
    }
    events: list[tuple[str, str]] = []
    monkeypatch.setattr(
        desktop, "stop_capture_process",
        lambda p, tid, ph: events.append(("stop", tid)) or True,
    )
    monkeypatch.setattr(desktop.task, "read_current_task_id", lambda: "t1")
    monkeypatch.setattr(
        desktop.task,
        "clear_current_task_id",
        lambda expected=None: events.append(("clear_pointer", expected)) or True,
    )
    monkeypatch.setattr(desktop.task_meta, "load", lambda: {"t1": "备注", "t2": "保留"})
    monkeypatch.setattr(
        desktop.task_meta,
        "save",
        lambda notes: events.append(("save_notes", notes)) or True,
    )
    app._selected_task_rows = lambda: [{"task_id": "t1", "name": "t1"}]
    monkeypatch.setattr(
        desktop.DesktopApp,
        "_remove_task_dir",
        staticmethod(lambda tid: events.append(("remove", tid)) or True),
    )
    import tkinter.messagebox as messagebox

    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)

    app._delete_selected()

    assert events == [
        ("stop", "t1"),
        ("remove", "t1"),
        ("clear_pointer", "t1"),
        ("save_notes", {"t2": "保留"}),
    ]
    assert app._capture_session is None
    assert app.current_task is None


def test_delete_selected_operates_on_all_selected_tasks(monkeypatch) -> None:
    app = _make_app(current_task="t2")
    proc = FakeProc(pid=102)
    app._capture_session = {
        "task_id": "t2",
        "phase": task.PHASE_BEFORE,
        "proc": proc,
        "pid": 102,
    }
    events: list[tuple] = []
    monkeypatch.setattr(
        desktop, "stop_capture_process",
        lambda p, tid, ph: events.append(("stop", tid)) or True,
    )
    monkeypatch.setattr(desktop.task, "read_current_task_id", lambda: "t1")
    monkeypatch.setattr(
        desktop.task,
        "clear_current_task_id",
        lambda expected=None: events.append(("clear_pointer", expected)) or True,
    )
    monkeypatch.setattr(desktop.task_meta, "load", lambda: {"t1": "a", "t2": "b", "t3": "c"})
    monkeypatch.setattr(
        desktop.task_meta,
        "save",
        lambda notes: events.append(("save_notes", dict(notes))) or True,
    )
    app._selected_task_rows = lambda: [
        {"task_id": "t1", "name": "t1"},
        {"task_id": "t2", "name": "t2"},
    ]
    monkeypatch.setattr(
        desktop.DesktopApp,
        "_remove_task_dir",
        staticmethod(lambda tid: events.append(("remove", tid)) or True),
    )
    import tkinter.messagebox as messagebox

    asked: dict[str, str] = {}

    def fake_confirm(title: str, message: str) -> bool:
        asked["title"] = title
        asked["message"] = message
        return True

    monkeypatch.setattr(messagebox, "askyesno", fake_confirm)

    app._delete_selected()

    assert asked["title"] == "删除任务"
    assert "选中的 2 个任务" in asked["message"]
    assert "t1" in asked["message"] and "t2" in asked["message"]
    assert events == [
        ("stop", "t2"),
        ("remove", "t1"),
        ("remove", "t2"),
        ("clear_pointer", "t1"),
        ("save_notes", {"t3": "c"}),
    ]
    assert app._capture_session is None
    assert app.current_task is None


def test_delete_selected_cancel_keeps_all_selected_tasks(monkeypatch) -> None:
    app = _make_app(current_task="t1")
    events: list[tuple] = []
    app._selected_task_rows = lambda: [
        {"task_id": "t1", "name": "t1"},
        {"task_id": "t2", "name": "t2"},
    ]
    monkeypatch.setattr(
        desktop.DesktopApp,
        "_remove_task_dir",
        staticmethod(lambda tid: events.append(("remove", tid)) or True),
    )
    import tkinter.messagebox as messagebox

    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: False)

    app._delete_selected()

    assert events == []


def test_selected_task_rows_returns_all_selected_rows() -> None:
    class FakeTree:
        def selection(self):
            return ("t2", "missing", "t1")

    app = _make_app()
    app.task_tree = FakeTree()
    app._task_rows = {
        "t1": {"task_id": "t1", "name": "t1"},
        "t2": {"task_id": "t2", "name": "t2"},
    }
    assert [row["task_id"] for row in app._selected_task_rows()] == ["t2", "t1"]


def test_stop_capture_for_other_task_keeps_session(monkeypatch) -> None:
    app = _make_app(current_task="t2")
    proc = FakeProc(pid=101)
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": proc,
        "pid": 101,
    }
    monkeypatch.setattr(
        desktop, "stop_capture_process",
        lambda p, tid, ph: (_ for _ in ()).throw(AssertionError("不应结束其他任务")),
    )
    app._stop_capture_for_task("t2")
    assert app._capture_session is not None
    assert proc.running is True


def test_poll_finish_marker_ignores_stale_pid_then_ends_owning_session() -> None:
    app = _make_app(current_task="t2")
    app.root = FakeRoot()
    app.output = queue.Queue()
    proc = FakeProc(pid=101)
    session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": proc,
        "pid": 101,
    }
    app._capture_session = session

    app.output.put(manifest.finish_marker(task.PHASE_BEFORE, 999))
    app._poll()
    assert app._capture_session is session
    assert proc.terminated is False
    assert app.calls == []

    app.output.put(manifest.finish_marker(task.PHASE_BEFORE, 101))
    app._poll()
    assert app._capture_session is None
    assert proc.terminated is True
    assert app.calls == ["restore", "list"]
    assert app.root.scheduled and app.root.scheduled[-1][0] == 50


def test_poll_done_token_fallback_only_matches_active_session() -> None:
    app = _make_app(current_task="t1")
    app.root = FakeRoot()
    app.output = queue.Queue()
    proc = FakeProc(pid=303)
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_AFTER,
        "proc": proc,
        "pid": 303,
    }

    app.output.put(desktop.capture_done_token(task.PHASE_AFTER, 303))
    app._poll()
    assert app._capture_session is None
    assert app.calls == ["restore", "list", "collect"]

    # 会话已清空后迟到的旧 token 被忽略，不恢复窗口也不刷新。
    app.calls.clear()
    app.output.put(desktop.capture_done_token(task.PHASE_AFTER, 303))
    app._poll()
    assert app.calls == []


def test_refresh_analysis_button_disabled_while_task_capturing(monkeypatch) -> None:
    app = _make_app(current_task="t1")
    app.busy = False
    app.tk = type("TkConst", (), {"NORMAL": "normal", "DISABLED": "disabled"})()
    app.analyze_btn = FakeAnalyzeButton()
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": FakeProc(pid=101),
        "pid": 101,
    }
    monkeypatch.setattr(desktop, "phase_frames", lambda _tid, _ph: ["frame.png"])
    monkeypatch.setattr(desktop, "has_report", lambda _tid: False)

    app._refresh_analysis_button()
    assert app.analyze_btn.text == "开始分析"
    assert app.analyze_btn.state == "disabled"

    # 会话属于别的任务时，本任务的分析按钮保持可用。
    app._capture_session["task_id"] = "t2"
    app._refresh_analysis_button()
    assert app.analyze_btn.state == "normal"


def test_start_analysis_blocked_only_by_same_task_capture(monkeypatch) -> None:
    app = _make_app(current_task="t1")
    app.busy = False
    runs: list[tuple[str, str, str | None]] = []
    app._run_kind = lambda label, kind, tid=None: runs.append((label, kind, tid))
    monkeypatch.setattr(desktop, "phase_frames", lambda _tid, _ph: ["frame.png"])
    monkeypatch.setattr(desktop, "has_report", lambda _tid: False)
    monkeypatch.setattr(desktop.run_state, "clear_confirmation", lambda _tid: None)

    running = FakeProc(pid=101)
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": running,
        "pid": 101,
    }
    app._start_analysis()
    assert runs == []

    app._capture_session = {
        "task_id": "t2",
        "phase": task.PHASE_BEFORE,
        "proc": FakeProc(pid=102),
        "pid": 102,
    }
    app._start_analysis()
    assert runs == [("分析截图", "analyze", "t1")]


class FakePage:
    def __init__(self) -> None:
        self.raised = False

    def tkraise(self) -> None:
        self.raised = True


class FakeCloseRoot(FakeRoot):
    def __init__(self, events: list[str]) -> None:
        super().__init__()
        self.events = events
        self.destroyed = False

    def destroy(self) -> None:
        self.destroyed = True
        self.events.append("destroy")


def test_show_home_stops_active_capture_and_writes_manifest(monkeypatch) -> None:
    app = _make_app(current_task="t1")
    app._page = "detail"
    app.page_home = FakePage()
    proc = FakeProc(pid=101)
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_BEFORE,
        "proc": proc,
        "pid": 101,
    }
    stopped: list[tuple[int, str, str]] = []

    def fake_stop(proc_arg, task_id, phase):
        stopped.append((proc_arg.pid, task_id, phase))
        proc_arg.running = False
        return True

    monkeypatch.setattr(desktop, "stop_capture_process", fake_stop)

    app._show_home()

    # 返回导航页前自动结束采集并按会话归属补写清单。
    assert stopped == [(101, "t1", task.PHASE_BEFORE)]
    assert app._capture_session is None
    assert app._page == "home"
    assert app.page_home.raised is True
    # 离开详情页只需刷新任务列表，不再刷新采集区。
    assert app.calls == ["list"]


def test_show_home_without_capture_does_not_stop(monkeypatch) -> None:
    app = _make_app(current_task="t1")
    app.page_home = FakePage()
    monkeypatch.setattr(
        desktop,
        "stop_capture_process",
        lambda *a: (_ for _ in ()).throw(AssertionError("没有采集会话不应终止进程")),
    )

    app._show_home()

    assert app._capture_session is None
    assert app._page == "home"
    assert app.page_home.raised is True
    assert app.calls == ["list"]


def test_on_close_stops_active_capture_then_destroys(monkeypatch) -> None:
    events: list[str] = []
    app = _make_app(current_task="t1")
    app.root = FakeCloseRoot(events)
    proc = FakeProc(pid=101)
    app._capture_session = {
        "task_id": "t1",
        "phase": task.PHASE_AFTER,
        "proc": proc,
        "pid": 101,
    }

    def fake_stop(proc_arg, task_id, phase):
        events.append(f"stop:{proc_arg.pid}:{task_id}:{phase}")
        proc_arg.running = False
        return True

    monkeypatch.setattr(desktop, "stop_capture_process", fake_stop)

    app._on_close()

    # 先结束采集子进程（补写清单），再销毁窗口；退出时不再刷新界面。
    assert events == ["stop:101:t1:after", "destroy"]
    assert app._capture_session is None
    assert app.root.destroyed is True
    assert app.calls == []


def test_on_close_without_capture_only_destroys() -> None:
    events: list[str] = []
    app = _make_app(current_task="t1")
    app.root = FakeCloseRoot(events)

    app._on_close()

    assert events == ["destroy"]
    assert app.root.destroyed is True
    assert app.calls == []
