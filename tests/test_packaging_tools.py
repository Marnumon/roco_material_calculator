"""打包工具纯逻辑测试：卸载器目录保护、发布目录资源校验。"""

from __future__ import annotations

import importlib.util
import pathlib
import shutil

import pytest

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


def _make_release_app(tmp_path: pathlib.Path) -> pathlib.Path:
    app = tmp_path / "RocoMaterialCalculator"
    (app / "_internal").mkdir(parents=True)
    (app / "RocoMaterialCalculator.exe").write_text("", encoding="utf-8")
    (app / "Uninstall.exe").write_text("", encoding="utf-8")
    resources = app / "resources"
    resources.mkdir()
    shutil.copy2(ROOT / "resources" / "app_icon.ico", resources / "app_icon.ico")
    shutil.copytree(ROOT / "resources" / "templates", resources / "templates")
    shutil.copytree(ROOT / "resources" / "material_icons", resources / "material_icons")
    return app


def test_validate_app_accepts_matching_resources(tmp_path) -> None:
    build_release = _load("mt_build_release_ok", "packaging/build_release.py")
    build_release.validate_app(_make_release_app(tmp_path))


def test_validate_app_reports_missing_template_resource(tmp_path) -> None:
    build_release = _load("mt_build_release_missing", "packaging/build_release.py")
    app = _make_release_app(tmp_path)
    next((app / "resources" / "templates").glob("*.png")).unlink()
    with pytest.raises(RuntimeError, match="模板资源"):
        build_release.validate_app(app)


def _make_release_app(tmp_path: pathlib.Path) -> pathlib.Path:
    app = tmp_path / "RocoMaterialCalculator"
    (app / "_internal").mkdir(parents=True)
    (app / "RocoMaterialCalculator.exe").write_text("", encoding="utf-8")
    (app / "Uninstall.exe").write_text("", encoding="utf-8")
    resources = app / "resources"
    resources.mkdir()
    shutil.copy2(ROOT / "resources" / "app_icon.ico", resources / "app_icon.ico")
    shutil.copytree(ROOT / "resources" / "templates", resources / "templates")
    shutil.copytree(ROOT / "resources" / "material_icons", resources / "material_icons")
    return app


def test_validate_app_accepts_matching_resources(tmp_path) -> None:
    build_release = _load("mt_build_release_ok", "packaging/build_release.py")
    build_release.validate_app(_make_release_app(tmp_path))


def test_validate_app_reports_missing_template_resource(tmp_path) -> None:
    build_release = _load("mt_build_release_missing", "packaging/build_release.py")
    app = _make_release_app(tmp_path)
    next((app / "resources" / "templates").glob("*.png")).unlink()
    with pytest.raises(RuntimeError, match="模板资源"):
        build_release.validate_app(app)
