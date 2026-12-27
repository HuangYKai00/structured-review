"""T52 只使用临时目录里的两个来源和两个真实目录链接。"""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import release_v21 as release


class Release21(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="隔离 验证-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo, self.home = self.base / "工作区", self.base / "模拟用户"
        self.dest = self.base / "备份"
        self.paths = release.locations(self.repo, self.home)
        for name, version in (("workspace", "2.1.0"), ("cc-switch", "1.1.0")):
            path = self.paths[name]
            (path / "scripts").mkdir(parents=True)
            (path / "SKILL.md").write_text(
                f'---\nname: structured-review\nmetadata:\n  version: "{version}"\n---\n', encoding="utf8")
            (path / "scripts/review.py").write_text("raise Exception('禁止执行')", encoding="utf8")
            (path / ".隐藏").write_bytes(b"\xff\x00\r\n")
        for name, owner in release.LINKS.items():
            kind = "symlink" if name == "codex" else "junction"
            release.make_link(self.paths[name], self.paths[owner], kind)

    def audit(self, **opts):
        return release.audit(self.repo, self.home, **opts)

    def snapshot(self):
        return {p: (p.read_bytes(), p.stat().st_mtime_ns)
                for owner in release.OWNERS for p in self.paths[owner].rglob("*") if p.is_file()}

    def test_inventory_no_write_and_verified_roundtrip(self):
        before = self.snapshot()
        report = self.audit()
        self.assertFalse(self.dest.exists())
        self.assertEqual(report["sources"]["agents"]["version"], "2.1.0")
        self.assertEqual(report["sources"]["codex"]["version"], "1.1.0")
        saved = self.audit(backup=self.dest, simulate=True)
        again = self.audit(verify=self.dest, simulate=True)
        self.assertEqual(saved, again)
        self.assertEqual(self.audit(), report)
        self.assertEqual(before, self.snapshot())
        links = saved["rehearsal"]
        self.assertTrue(links["restored"])
        self.assertEqual(links["codex_sha256"], [report["sources"][k]["sha256"]
                                                for k in ("cc-switch", "workspace", "cc-switch")])
        self.assertEqual((self.dest / "workspace/.隐藏").read_bytes(), b"\xff\x00\r\n")

    def test_requires_independent_new_destination(self):
        with self.assertRaisesRegex(ValueError, "备份"):
            self.audit(simulate=True)
        for dest in (Path("relative"), self.repo / "new", self.paths["codex"] / "new",
                     self.paths["workspace"] / "new", self.home / ".." / "new"):
            with self.subTest(dest=dest), self.assertRaises(ValueError):
                self.audit(backup=dest)
        self.audit(backup=self.dest)
        with self.assertRaises(FileExistsError):
            self.audit(backup=self.dest)
        self.audit(verify=self.dest)

    def test_drift_blocks_rehearsal(self):
        self.audit(backup=self.dest)
        for path in (self.paths["workspace"] / ".隐藏", self.dest / "cc-switch/.隐藏",
                     self.dest / "manifest.json"):
            with self.subTest(path=path), patch.object(release, "rehearse") as rehearse:
                old = path.read_bytes()
                path.write_bytes(old + b" ")
                with self.assertRaises(ValueError):
                    self.audit(verify=self.dest, simulate=True)
                rehearse.assert_not_called()
                path.write_bytes(old)
        self.audit(verify=self.dest)

    def test_nested_link_and_redirected_backup_parent(self):
        redirect = self.base / "链接"
        release.make_link(redirect, self.home, "junction")
        with self.assertRaisesRegex(ValueError, "重定向"):
            self.audit(backup=redirect / "new")
        release.make_link(self.paths["workspace"] / "外部包", self.paths["cc-switch"], "junction")
        with self.assertRaisesRegex(ValueError, "包中"):
            self.audit(backup=self.dest)
        self.assertFalse(self.dest.exists())

    def test_reject_source_mixup_and_same_version(self):
        wrong = dict(self.paths, codex=self.paths["agents"])
        with patch.object(release, "locations", return_value=wrong), self.assertRaisesRegex(ValueError, "指向"):
            self.audit()
        (self.paths["workspace"] / "SKILL.md").write_bytes((self.paths["cc-switch"] / "SKILL.md").read_bytes())
        with self.assertRaisesRegex(ValueError, "同版本"):
            self.audit(backup=self.dest, simulate=True)

    def test_failed_switch_always_restores_old_target(self):
        expected = self.audit(backup=self.dest)["sources"]["codex"]["sha256"]
        move = release.move_new
        for step in ("第二次改名失败", "切换后校验失败"):
            observed = []

            def inject(src, dst):
                if src.name == "候选" and step == "第二次改名失败":
                    raise OSError("模拟占用")
                move(src, dst)
                if src.name == "候选":
                    (dst / ".隐藏").write_bytes(b"changed")
                if src.name == "旧版":
                    observed.append(release.package(dst)[0]["sha256"])

            with self.subTest(step=step), patch.object(release, "move_new", side_effect=inject):
                with self.assertRaisesRegex((ValueError, OSError), "模拟占用|切换结果"):
                    self.audit(verify=self.dest, simulate=True)
                self.assertEqual(observed, [expected])
        self.audit(verify=self.dest)

    def test_move_never_replaces_an_existing_empty_directory(self):
        self.dest.mkdir()
        with self.assertRaisesRegex(ValueError, "已存在"):
            release.move_new(self.paths["workspace"], self.dest)
        self.assertTrue(self.paths["workspace"].is_dir())
