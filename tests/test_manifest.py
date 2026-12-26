"""manifest 读写测试：用合成图片，验证 schema 封装与异常帧处理。"""

import os
import struct

import cv2
import numpy as np

from inventory import manifest
from models.schema import SCHEMA_VERSION


def _make_frame(directory: str, number: int, width: int = 64, height: int = 48) -> str:
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, f"frame_{number:03d}.png")
    image = np.full((height, width, 3), 120, dtype=np.uint8)
    cv2.imencode(".png", image)[1].tofile(path)
    return path


def test_scan_frames_sorted_by_number(tmp_path) -> None:
    directory = str(tmp_path / "before")
    _make_frame(directory, 3)
    _make_frame(directory, 1)
    _make_frame(directory, 2)
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, "note.txt"), "w") as handle:
        handle.write("ignore")

    frames = manifest.scan_frames(directory)
    assert [os.path.basename(p) for p in frames] == [
        "frame_001.png", "frame_002.png", "frame_003.png"
    ]


def test_write_and_read_manifest(tmp_path) -> None:
    directory = str(tmp_path / "before")
    _make_frame(directory, 1, 80, 60)

    path = manifest.write_manifest("task-001", "before", directory)
    assert path and os.path.isfile(path)

    data = manifest.read_manifest(directory)
    assert data["schema_version"] == SCHEMA_VERSION
    assert data["kind"] == "capture_round"
    assert data["task_id"] == "task-001"
    payload = data["payload"]
    assert payload["phase"] == "before"
    assert payload["status"] == "ok"
    assert len(payload["screenshots"]) == 1
    shot = payload["screenshots"][0]
    assert (shot["width"], shot["height"]) == (80, 60)
    assert shot["phase"] == "before"


def test_bad_frame_marks_round_needs_review(tmp_path) -> None:
    directory = str(tmp_path / "after")
    _make_frame(directory, 1)
    broken = os.path.join(directory, "frame_002.png")
    with open(broken, "wb") as handle:
        handle.write(b"not a png")

    round_data = manifest.build_capture_round("task-001", "after", directory)
    assert round_data.status == "needs_review"
    assert round_data.screenshots[1].width == 0


def test_empty_round_is_incomplete(tmp_path) -> None:
    directory = str(tmp_path / "empty")
    os.makedirs(directory, exist_ok=True)
    round_data = manifest.build_capture_round("task-001", "before", directory)
    assert round_data.status == "incomplete"
    assert round_data.screenshots == []


def test_read_missing_manifest_returns_empty(tmp_path) -> None:
    assert manifest.read_manifest(str(tmp_path)) == {}


def test_finish_marker_roundtrip() -> None:
    assert manifest.parse_finish_marker(
        manifest.finish_marker("before", 1234)
    ) == ("before", 1234)
    assert manifest.parse_finish_marker(
        manifest.finish_marker("after")
    ) == ("after", None)
    assert manifest.parse_finish_marker("普通日志") is None
    assert manifest.parse_finish_marker(
        "__capture_round_finished__:middle"
    ) is None


def test_png_size_fast_reads_complete_png(tmp_path) -> None:
    directory = str(tmp_path / "before")
    _make_frame(directory, 1, 80, 60)
    path = os.path.join(directory, "frame_001.png")
    assert manifest._png_size_fast(path) == (80, 60)
    assert manifest._size_of(path) == (80, 60)


def test_png_size_falls_back_when_iend_missing(tmp_path) -> None:
    """头部看似合法但缺 IEND 的截断 PNG 不能走快速路径，仍按解码失败处理。"""
    path = tmp_path / "frame_001.png"
    header = (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\rIHDR"
        + struct.pack(">II", 10, 20)
    )
    path.write_bytes(header + b"garbage")
    assert manifest._png_size_fast(str(path)) is None
    assert manifest._size_of(str(path)) == (0, 0)


def test_finish_marker_roundtrip() -> None:
    assert manifest.parse_finish_marker(
        manifest.finish_marker("before", 1234)
    ) == ("before", 1234)
    assert manifest.parse_finish_marker(
        manifest.finish_marker("after")
    ) == ("after", None)
    assert manifest.parse_finish_marker("普通日志") is None
    assert manifest.parse_finish_marker(
        "__capture_round_finished__:middle"
    ) is None


def test_png_size_fast_reads_complete_png(tmp_path) -> None:
    directory = str(tmp_path / "before")
    _make_frame(directory, 1, 80, 60)
    path = os.path.join(directory, "frame_001.png")
    assert manifest._png_size_fast(path) == (80, 60)
    assert manifest._size_of(path) == (80, 60)


def test_png_size_falls_back_when_iend_missing(tmp_path) -> None:
    """头部看似合法但缺 IEND 的截断 PNG 不能走快速路径，仍按解码失败处理。"""
    path = tmp_path / "frame_001.png"
    header = (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\rIHDR"
        + struct.pack(">II", 10, 20)
    )
    path.write_bytes(header + b"garbage")
    assert manifest._png_size_fast(str(path)) is None
    assert manifest._size_of(str(path)) == (0, 0)
