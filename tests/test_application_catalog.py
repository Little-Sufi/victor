import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core.application_catalog import ApplicationCatalog


class ApplicationCatalogTests(unittest.TestCase):
    def _catalog(self):
        catalog = ApplicationCatalog(platform="windows", cache_ttl=3600)
        catalog._entries = [
            catalog._entry("Photo Editor", r"C:\Program Files\Photo Editor\editor.exe", [r"C:\Program Files\Photo Editor\editor.exe"], "test", aliases=["photo"]),
            catalog._entry("Photo Exporter", r"C:\Tools\Photo Exporter\export.exe", [r"C:\Tools\Photo Exporter\export.exe"], "test", aliases=["photo"]),
        ]
        catalog._loaded_at = time.monotonic()
        return catalog

    def test_named_alias_can_be_ambiguous_without_dispatching(self):
        catalog = self._catalog()
        result = catalog.launch("photo")
        self.assertEqual(result["status"], "ambiguous")
        self.assertFalse(result["success"])
        self.assertEqual(len(result["alternatives"]), 2)

    def test_launch_uses_argv_and_never_a_shell(self):
        catalog = ApplicationCatalog(platform="windows", cache_ttl=3600)
        entry = catalog._entry(
            "Safe Tool",
            r"C:\Program Files\Safe Tool\safe.exe",
            [r"C:\Program Files\Safe Tool\safe.exe", "--profile", "name; Remove-Item *"],
            "test",
            aliases=["safe"],
        )
        catalog._entries = [entry]
        catalog._loaded_at = time.monotonic()
        with patch("core.application_catalog.subprocess.Popen") as popen:
            result = catalog.launch("safe")
        self.assertEqual(result["status"], "dispatched")
        self.assertTrue(result["success"])
        popen.assert_called_once()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], entry["argv"])
        self.assertFalse(kwargs["shell"])

    def test_explicit_path_with_spaces_is_one_argv_element(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "program with spaces.exe"
            path.write_text("placeholder", encoding="utf-8")
            catalog = ApplicationCatalog(platform="windows", cache_ttl=3600)
            catalog._entries = []
            catalog._loaded_at = time.monotonic()
            with patch("core.application_catalog.subprocess.Popen") as popen:
                result = catalog.launch(str(path))
            self.assertEqual(result["status"], "dispatched")
            self.assertEqual(popen.call_args.args[0], [str(path)])
            self.assertFalse(popen.call_args.kwargs["shell"])

    def test_unavailable_platform_is_inspectable(self):
        catalog = ApplicationCatalog(platform="plan9")
        self.assertEqual(catalog.list(), [])
        status = catalog.status()
        self.assertFalse(status["available"])
        self.assertTrue(any("Unsupported platform" in error for error in status["errors"]))


if __name__ == "__main__":
    unittest.main()
