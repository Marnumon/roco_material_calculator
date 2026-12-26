"""打包工具纯逻辑测试：卸载器目录保护。"""

from __future__ import annotations

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_uninstaller_only_accepts_roco_material_calculator_app_dir(tmp_path) -> None:
    uninstaller = _load("mt_uninstaller", "packaging/uninstaller.py")
    good = tmp_path / "RocoMaterialCalculator"
    good.mkdir()
    assert not uninstaller._is_our_app_dir(str(good))  # 空目录也拒绝
    (good / "RocoMaterialCalculator.exe").write_text("", encoding="utf-8")
    assert uninstaller._is_our_app_dir(str(good))

    other = tmp_path / "Other"
    other.mkdir()
    (other / "RocoMaterialCalculator.exe").write_text("", encoding="utf-8")
    assert not uninstaller._is_our_app_dir(str(other))

    no_exe = tmp_path / "x" / "RocoMaterialCalculator"
    (no_exe / "_internal").mkdir(parents=True)
    assert uninstaller._is_our_app_dir(str(no_exe))
