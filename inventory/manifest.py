"""采集轮次清单（manifest.json）读写。

每轮采集结束写一份 manifest，记录该轮所有原始截图的路径、尺寸和时间，
按 schema 封装为 CaptureRound。manifest 只描述"拍了什么"，不覆盖截图本身。

原则：
- 帧清单来自目录扫描，不依赖内存计数，进程重启后仍可重建。
- 读取失败/尺寸异常的帧会被记录并让轮次标记为 incomplete，不静默丢弃。
"""

from __future__ import annotations

import os
import re
import struct
import threading
from datetime import datetime
from typing import Any

import cv2
import numpy as np

from models.schema import CaptureRound, Screenshot, envelope
from modules.storage import load_json, save_raw

MANIFEST_NAME = "manifest.json"
_FRAME_RE = re.compile(r"^frame_(\d+)\.png$")

# 桌面端通过子进程标准输出识别「本轮截图已结束」的标记前缀。
# 结束截图后子进程先写 manifest 再输出该标记，桌面端即可立刻刷新界面与恢复窗口，
# 不必等待子进程完成退出清理（打包后这段清理可能耗时数秒）。
CAPTURE_FINISH_ENV = "ROCO_MATERIAL_CALCULATOR_CAPTURE_MARKER"
_CAPTURE_FINISH_PREFIX = "__capture_round_finished__:"

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_IEND = b"\x00\x00\x00\x00IEND\xae\x42\x60\x82"

_write_lock = threading.Lock()


def finish_marker(phase: str, pid: int | None = None) -> str:
    """构造采集结束标记行（供子进程输出给桌面端）。"""
    suffix = "" if pid is None else f":{int(pid)}"
    return f"{_CAPTURE_FINISH_PREFIX}{phase}{suffix}"


def parse_finish_marker(line: Any) -> tuple[str, int | None] | None:
    """解析采集结束标记；不是标记返回 None。"""
    if not isinstance(line, str):
        return None
    text = line.strip()
    if not text.startswith(_CAPTURE_FINISH_PREFIX):
        return None
    rest = text[len(_CAPTURE_FINISH_PREFIX):]
    phase, _, pid_text = rest.partition(":")
    if phase not in ("before", "after"):
        return None
    try:
        pid = int(pid_text) if pid_text else None
    except ValueError:
        pid = None
    return phase, pid


def _png_size_fast(path: str) -> tuple[int, int] | None:
    """仅读 PNG 头尾校验并取尺寸；非完整 PNG 返回 None 交给解码兜底。"""
    try:
        with open(path, "rb") as handle:
            head = handle.read(24)
            if (
                len(head) < 24
                or head[:8] != _PNG_SIGNATURE
                or head[12:16] != b"IHDR"
            ):
                return None
            handle.seek(-len(_PNG_IEND), os.SEEK_END)
            if handle.read(len(_PNG_IEND)) != _PNG_IEND:
                return None
        width, height = struct.unpack(">II", head[16:24])
        if width <= 0 or height <= 0:
            return None
        return (int(width), int(height))
    except (OSError, struct.error, ValueError):
        return None


def _size_of(path: str) -> tuple[int, int]:
    """读取图片 (宽, 高)；无法解码返回 (0, 0)。

    采集帧都是 PNG：先校验签名/IHDR 与末尾 IEND 直接取尺寸（避免对每张
    全尺寸图解码，结束截图时可马上写清单）；校验不通过再走完整解码。
    """
    fast = _png_size_fast(path)
    if fast is not None:
        return fast
    try:
        data = np.fromfile(path, dtype=np.uint8)
        image = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if image is None:
            return (0, 0)
        height, width = image.shape[:2]
        return (int(width), int(height))
    except (OSError, ValueError):
        return (0, 0)


def _captured_at(path: str) -> str:
    try:
        return datetime.fromtimestamp(os.path.getmtime(path)).isoformat(timespec="seconds")
    except OSError:
        return ""


def scan_frames(directory: str) -> list[str]:
    """返回轮次目录内按编号排序的 frame_NNN.png 路径。"""
    if not os.path.isdir(directory):
        return []
    matched = []
    for name in os.listdir(directory):
        match = _FRAME_RE.fullmatch(name)
        if match:
            matched.append((int(match.group(1)), os.path.join(directory, name)))
    return [path for _, path in sorted(matched)]


def build_capture_round(
    task_id: str,
    phase: str,
    directory: str,
) -> CaptureRound:
    """扫描目录，构造 CaptureRound（含每张截图的尺寸与采集时间）。"""
    frames = scan_frames(directory)
    screenshots = []
    for path in frames:
        width, height = _size_of(path)
        screenshots.append(
            Screenshot(
                path=path.replace("\\", "/"),
                phase=phase,
                captured_at=_captured_at(path),
                width=width,
                height=height,
            )
        )

    if not frames:
        status = "incomplete"
    elif all(shot.width > 0 and shot.height > 0 for shot in screenshots):
        status = "ok"
    else:
        status = "needs_review"

    return CaptureRound(phase=phase, screenshots=screenshots, status=status)


def write_manifest(task_id: str, phase: str, directory: str) -> str | None:
    """写 manifest.json，返回路径；失败返回 None。"""
    round_data = build_capture_round(task_id, phase, directory)
    payload = envelope("capture_round", round_data)
    payload["task_id"] = task_id
    path = os.path.join(directory, MANIFEST_NAME)
    with _write_lock:
        if not save_raw(payload, path):
            return None
    return path


def read_manifest(directory: str) -> dict[str, Any]:
    """读取 manifest；文件缺失或损坏返回空 dict。"""
    return load_json(os.path.join(directory, MANIFEST_NAME))
