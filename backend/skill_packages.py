"""Distribute project-owned local skills; never expose outputs or uploaded resumes."""
import importlib.util
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from flask import Blueprint, current_app, jsonify, send_file

bp = Blueprint("skill_packages", __name__)
SKILL_ROOT = Path(__file__).resolve().parents[1] / "skills" / "resume-fix"


@lru_cache(maxsize=1)
def _builder():
    # Fixed maintained source, never a client-provided path or downloaded code.
    spec = importlib.util.spec_from_file_location(
        "liushui_resume_fix_package", SKILL_ROOT / "scripts" / "package_skill.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _preview_path():
    path = SKILL_ROOT / "assets" / "example-preview.png"
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(SKILL_ROOT.resolve()):
        return None
    return path


def package_info(skill_id):
    if skill_id != "resume-fix" or not (SKILL_ROOT / "SKILL.md").is_file():
        return None
    try:
        version = _builder().VERSION
    except (OSError, ImportError):
        return None
    return {"version": version, "name": "简历精批 · 本地部署版",
            "filename": f"resume-fix-{version}.zip", "hasPreview": _preview_path() is not None}


def _available(skill_id):
    from admin_api import skill_available
    return skill_id == "resume-fix" and skill_available(skill_id, "job")


def _missing():
    return jsonify(success=False, error="本地部署包不存在或已暂停下载"), 404


@bp.get("/api/skills/<skill_id>/local-package")
def download_package(skill_id):
    from auth import current_user, auth_required_response
    if not current_user():
        return auth_required_response()
    if not _available(skill_id):
        return _missing()
    info = package_info(skill_id)
    if not info:
        return _missing()
    try:
        data = _builder().build_archive()
    except (OSError, ValueError, AssertionError):
        current_app.logger.warning("Local skill package failed validation: %s", skill_id)
        return jsonify(success=False, error="部署包校验未通过，请联系管理员检查 Skill 文件"), 503
    response = send_file(BytesIO(data), mimetype="application/zip", as_attachment=True,
                         download_name=info["filename"])
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Access-Control-Expose-Headers"] = "Content-Disposition"
    return response


@bp.get("/api/skills/<skill_id>/local-package/preview")
def package_preview(skill_id):
    # This is a synthetic, distributable fixture, not a user's resume.
    if not _available(skill_id):
        return _missing()
    path = _preview_path()
    if path is None:
        return _missing()
    response = send_file(path, mimetype="image/png")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
