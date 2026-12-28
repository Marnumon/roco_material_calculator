"""图片查看器纯逻辑测试：适应窗口缩放、以鼠标为锚点的缩放。

只看可纯计算的部分，不创建真实 Tk 窗口（GUI 交互在主程序冒烟里验证）。
"""

from __future__ import annotations

import pytest

import desktop


def test_fit_image_scale_shrinks_large_image() -> None:
    # 图片比视图大：按较小比例缩小，留 padding。
    scale = desktop.fit_image_scale((1000, 500), (500, 500), padding=0)
    assert scale == pytest.approx(0.5)
    scale = desktop.fit_image_scale((500, 1000), (500, 500), padding=0)
    assert scale == pytest.approx(0.5)


def test_fit_image_scale_never_enlarges_small_image() -> None:
    # 小图不放大，最大 1.0。
    assert desktop.fit_image_scale((100, 80), (800, 600)) == 1.0


def test_fit_image_scale_handles_invalid_size() -> None:
    assert desktop.fit_image_scale((0, 0), (800, 600)) == 1.0
    assert desktop.fit_image_scale((100, 100), (0, 0)) == 1.0


def test_zoom_at_point_keeps_anchor_position() -> None:
    # 以鼠标点 (100, 100) 放大 2 倍：该点在画面中的位置保持不变。
    scale, offset = desktop.zoom_at_point(
        1.0, (0.0, 0.0), (100.0, 100.0), 2.0, bounds=(0.1, 8.0)
    )
    assert scale == pytest.approx(2.0)
    # 锚点下的图片坐标：放大前 (100-0)/1 = 100；放大后应满足 100 = offset + 100*2
    assert offset[0] == pytest.approx(100 - 100 * 2)
    assert offset[1] == pytest.approx(100 - 100 * 2)


def test_zoom_at_point_shrink_uses_inverse() -> None:
    scale, offset = desktop.zoom_at_point(
        2.0, (-100.0, -100.0), (100.0, 100.0), 0.5, bounds=(0.1, 8.0)
    )
    assert scale == pytest.approx(1.0)
    assert offset[0] == pytest.approx(100 - (100 - (-100)) * 0.5)


def test_zoom_at_point_respects_bounds() -> None:
    scale, _ = desktop.zoom_at_point(8.0, (0.0, 0.0), (10.0, 10.0), 5.0)
    assert scale == pytest.approx(8.0)
    scale, _ = desktop.zoom_at_point(0.1, (0.0, 0.0), (10.0, 10.0), 0.01)
    assert scale == pytest.approx(0.1)


def test_viewer_frame_entries_orders_before_then_after(monkeypatch) -> None:
    before = desktop.task.PHASE_BEFORE
    after = desktop.task.PHASE_AFTER
    frames = {
        before: ["/x/before/t1_before_001.png", "/x/before/t1_before_002.png"],
        after: ["/x/after/t1_after_001.png", "/x/after/t1_after_002.png"],
    }
    monkeypatch.setattr(desktop, "phase_frames", lambda _tid, phase: frames[phase])

    entries = desktop.viewer_frame_entries("t1")

    assert entries == [
        ("/x/before/t1_before_001.png", before),
        ("/x/before/t1_before_002.png", before),
        ("/x/after/t1_after_001.png", after),
        ("/x/after/t1_after_002.png", after),
    ]
    assert [phase for _path, phase in entries] == [before, before, after, after]


def test_viewer_frame_entries_skips_empty_phase(monkeypatch) -> None:
    before = desktop.task.PHASE_BEFORE
    after = desktop.task.PHASE_AFTER
    frames = {
        before: [],
        after: ["/x/t1_after_001.png"],
    }
    monkeypatch.setattr(desktop, "phase_frames", lambda _tid, phase: frames[phase])

    assert desktop.viewer_frame_entries("t1") == [("/x/t1_after_001.png", after)]


def test_viewer_title_shows_phase_and_filename() -> None:
    assert (
        desktop.viewer_title(desktop.task.PHASE_BEFORE, "/tmp/20261227_153000_before_001.png")
        == "采集前 · 20261227_153000_before_001.png"
    )
    assert (
        desktop.viewer_title(desktop.task.PHASE_AFTER, "/tmp/20261227_153000_after_002.png")
        == "采集后 · 20261227_153000_after_002.png"
    )
