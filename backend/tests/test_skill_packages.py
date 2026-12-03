"""Local package routes in an isolated Flask app: no DB, env files or model calls."""
import ast
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

from flask import Flask, jsonify

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import skill_packages as packages


class SkillPackageTests(unittest.TestCase):
    def setUp(self):
        self.auth = SimpleNamespace(current_user=Mock(return_value={"id": "test-user"}),
                                    auth_required_response=lambda: (jsonify(success=False, code="auth_required"), 401))
        self.admin = SimpleNamespace(skill_available=Mock(return_value=True))
        self.modules = patch.dict(sys.modules, {"auth": self.auth, "admin_api": self.admin})
        self.modules.start()
        self.addCleanup(self.modules.stop)
        app = Flask(__name__)
        app.register_blueprint(packages.bp)
        app.testing = True
        self.client = app.test_client()
        self.url = "/api/skills/resume-fix/local-package"

    def test_download_requires_login_before_building(self):
        self.auth.current_user.return_value = None
        with patch.object(packages, "_builder") as builder:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 401)
        builder.assert_not_called()

    def test_disabled_skill_or_scene_blocks_package_and_preview(self):
        self.admin.skill_available.return_value = False
        for suffix in ("", "/preview"):
            self.assertEqual(self.client.get(self.url + suffix).status_code, 404)
        self.admin.skill_available.assert_called_with("resume-fix", "job")

    def test_unknown_skill_and_path_traversal_are_not_file_routes(self):
        for sid in ("jd-match", "missing", "..%2F..%2F.env"):
            self.assertEqual(self.client.get(f"/api/skills/{sid}/local-package").status_code, 404)
        self.assertIsNone(packages.package_info("jd-match"))

    def test_download_is_current_source_with_valid_manifest_and_no_private_files(self):
        response = self.client.get(self.url + "?path=../../.env")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/zip")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.data, packages._builder().build_archive())
        with zipfile.ZipFile(BytesIO(response.data)) as archive:
            manifest = json.loads(archive.read("resume-fix/PACKAGE-MANIFEST.json"))
            self.assertEqual(manifest["version"], packages.package_info("resume-fix")["version"])
            self.assertEqual(len(archive.namelist()), len(manifest["sha256"]) + 1)
            self.assertFalse(manifest["contains_real_resumes"])
            for name, sha in manifest["sha256"].items():
                payload = archive.read("resume-fix/" + name)
                self.assertEqual(hashlib.sha256(payload).hexdigest(), sha)
                self.assertEqual(payload, (packages.SKILL_ROOT / name).read_bytes())
            self.assertFalse(any(p in name for name in archive.namelist()
                                 for p in (".env", "outputs/", "uploads_data/", "__pycache__", ".pdf")))

    def test_package_validation_failure_is_safe_and_not_a_broken_zip(self):
        with patch.object(packages._builder(), "build_archive", side_effect=ValueError("private path")):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 503)
        self.assertIn("校验", response.get_json()["error"])
        self.assertNotIn("private path", response.get_data(as_text=True))

    def test_missing_package_returns_404(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(packages, "SKILL_ROOT", Path(tmp)):
            self.assertIsNone(packages.package_info("resume-fix"))
            self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_cli_and_web_archives_are_identical_and_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "skill.zip"
            packages._builder().package(out)
            self.assertEqual(out.read_bytes(), self.client.get(self.url).data)
            self.assertEqual(out.read_bytes(), self.client.get(self.url).data)

    def test_catalog_advertises_package_only_for_resume_fix(self):
        from skill_retrieval import load_skills_from_frontend_data
        # Exercise the production route without importing server startup (.env/DB).
        source = Path(__file__).resolve().parents[1] / "simple_server.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "list_skills")
        app = Flask("catalog-test")
        skills = {s.id: s for s in load_skills_from_frontend_data()}
        namespace = {"app": app, "jsonify": jsonify, "skills_dict": skills, "admin_api": self.admin,
                     "product_catalog": SimpleNamespace(synchronized=lambda fn: fn,
                                                        skill_scenes=lambda sid, scene: [scene]),
                     "_executable_ids": lambda: set(skills), "EXECUTABLE_FIELDS": {},
                     "REAL_USAGE_STATS": True, "get_user_counts": lambda: {},
                     "get_review_stats": lambda sid: None, "package_info": packages.package_info}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), "exec"), namespace)
        response = app.test_client().get("/api/skills")
        self.assertEqual(response.status_code, 200)
        rows = response.get_json()["skills"]
        self.assertEqual([r["id"] for r in rows if r.get("localPackage")], ["resume-fix"])
        resume = next(r for r in rows if r["id"] == "resume-fix")
        self.assertEqual(resume["localPackage"]["version"], packages._builder().VERSION)
        self.assertEqual(resume["promise"], skills["resume-fix"].promise)

    def test_preview_is_only_the_distributable_fixture(self):
        self.auth.current_user.return_value = None
        response = self.client.get(self.url + "/preview?path=../../candidate.pdf")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/png")
        self.assertEqual(response.data, (packages.SKILL_ROOT / "assets/example-preview.png").read_bytes())
        response.close()

    def test_preview_refuses_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            (root / "private.png").write_bytes(b"private fixture")
            (root / "assets/example-preview.png").symlink_to(root / "private.png")
            with patch.object(packages, "SKILL_ROOT", root):
                self.assertEqual(self.client.get(self.url + "/preview").status_code, 404)


if __name__ == "__main__":
    unittest.main()
