# -*- coding: utf-8 -*-
"""Autotest_tool 路徑自動尋找（scope_wave_saver.tooldir）。"""
import os
import tempfile
import unittest
from unittest import mock

from scope_wave_saver import tooldir as T


class ToolDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        self.repo = os.path.join(self.base, "Socpe_PS-Remote-Console")
        os.makedirs(self.repo)
        self.p_repo = mock.patch.object(T, "REPO_DIR", self.repo)
        self.p_fixed = mock.patch.object(T, "_FIXED", ())
        self.p_repo.start()
        self.p_fixed.start()

    def tearDown(self):
        self.p_repo.stop()
        self.p_fixed.stop()
        self.tmp.cleanup()

    def _mk(self, name):
        d = os.path.join(self.base, name)
        os.makedirs(os.path.join(d, "u2core"))
        return d

    def test_sibling(self):
        d = self._mk("Autotest_tool")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("U2_TOOL_DIR", None)
            self.assertEqual(T.find(), os.path.abspath(d))

    def test_bad_env_falls_through(self):
        d = self._mk("Autotest_tool")
        with mock.patch.dict(os.environ, {"U2_TOOL_DIR": os.path.join(self.base, "nope")}):
            self.assertEqual(T.find(), os.path.abspath(d))

    def test_env_wins(self):
        self._mk("Autotest_tool")
        other = self._mk("Other_tool")
        with mock.patch.dict(os.environ, {"U2_TOOL_DIR": other}):
            self.assertEqual(T.find(), os.path.abspath(other))

    def test_zip_main_folder(self):
        d = self._mk("Autotest_tool-main")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("U2_TOOL_DIR", None)
            self.assertEqual(T.find(), os.path.abspath(d))

    def test_none(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("U2_TOOL_DIR", None)
            self.assertIsNone(T.find())


if __name__ == "__main__":
    unittest.main()
