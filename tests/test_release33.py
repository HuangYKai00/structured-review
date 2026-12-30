import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"structured-review/scripts"))
from unittest.mock import patch

from release_review import release_review


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.data = dict(version="0.4.0-dev.5", projects=["格点", "番茄钟"],
                         package=dict(version="0.4.0-dev.5", status="pass", evidence="包内测试通过"),
                         evidence={name:dict(request=dict(restart=dict(project=name)),
                             register=dict(required=["F-遗留"], observations={
                               "F-遗留":dict(version="本版", status="pass", evidence="当前包无头复测")} ))
                                   for name in ("格点", "番茄钟")})
        self.obs = self.data["evidence"]["格点"]["register"]["observations"]
        self.patcher = patch("release_review.restart", return_value=dict(version="本版", ready=True))
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_all_pass(self):
        self.assertTrue(release_review(self.data)["ready"])

    def test_missing_project(self):
        self.data["evidence"].pop("格点")
        self.assertEqual(release_review(self.data)["waiting"], ["格点"])
        self.assertFalse(release_review(self.data)["ready"])

    def test_missing_or_failed_item(self):
        row = self.obs.pop("F-遗留")
        self.assertEqual(release_review(self.data)["projects"]["格点"]["unverified"], ["F-遗留"])
        self.obs["F-遗留"] = dict(row, status="fail")
        self.assertEqual(release_review(self.data)["blocked"], ["格点"])

    def test_version_mismatch(self):
        self.obs["F-遗留"]["version"] = "旧版"
        with self.assertRaises(ValueError):
            release_review(self.data)

    def test_package_pending(self):
        self.data["package"]["status"] = "pending"
        self.assertFalse(release_review(self.data)["ready"])
