"""Where the risk is: a local-folder scan has no share, and its folders still show.

Locations were built from `assets.share` only, so a workspace that had scanned
only local folders got an empty "Where the risk is" card and an empty Folder /
path filter. The scanned folder is now the location and its first-level folders
are the children - on the SQL path and on the report-rows path alike.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from uuid import uuid4

from backend import store

ROOT = "C:\\data\\Corp"


def _file(folder: str, name: str, level: str) -> dict:
    path = f"{ROOT}\\{folder}\\{name}" if folder else f"{ROOT}\\{name}"
    return {
        "path": path, "name": name, "extension": ".txt", "size": 10,
        "modified_at": "2026-06-01T00:00:00+00:00",
        "risk": {"level": level, "score": 50},
        "findings": [{"type": "Email", "framework": "GDPR"}],
    }


class LocalFolderLocationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig = store.DB_PATH
        store.DB_PATH = Path(self._tmp.name) / "loc.sqlite"
        store.init_db()
        self.tid = f"t-{uuid4().hex[:8]}"
        store.create_tenant(self.tid, "LOC")
        files = [
            _file("Finance\\Tax", "a.txt", "CRITICAL"),
            _file("Finance", "b.txt", "HIGH"),
            _file("HR", "c.txt", "MEDIUM"),
            _file("", "root.txt", "LOW"),
        ]
        store.save_scan_history(self.tid, {"scan_id": "s1", "source": "local", "summary": {}, "files": files})

    def tearDown(self) -> None:
        store.DB_PATH = self._orig
        self._tmp.cleanup()

    def _assert_tree(self, locations: list[dict]) -> None:
        by_label = {(item["label"], item["depth"]): item for item in locations}
        self.assertEqual(by_label[("Corp", 0)]["count"], 4)
        self.assertEqual(by_label[("Finance", 1)]["count"], 2)
        self.assertEqual(by_label[("Finance", 1)]["severity_file_counts"], {"CRITICAL": 1, "HIGH": 1})
        self.assertEqual(by_label[("HR", 1)]["count"], 1)
        # A file directly in the scanned folder counts for the folder, not as a child.
        self.assertEqual({label for label, depth in by_label if depth == 1}, {"Finance", "HR"})

    def test_sql_facets_list_the_scanned_folder_and_its_folders(self) -> None:
        with mock.patch.dict(os.environ, {"DSPM_LIVE_CACHE": "0", "DSPM_INVENTORY_FACETS_CACHE_SECONDS": "0"}):
            facets = store._inventory_facets(self.tid)
        self.assertEqual(facets["source"], "normalized")
        self._assert_tree(facets["locations"])

    def test_report_rows_facets_agree(self) -> None:
        rows = store._inventory_blob_rows(self.tid)
        self._assert_tree(store._facets_from_rows(rows, "blob")["locations"])

    def test_common_folder(self) -> None:
        self.assertEqual(store._common_folder("C:\\a\\b\\x.txt", "C:\\a\\c\\y.txt"), "C:\\a")
        self.assertEqual(store._common_folder("C:\\a\\bc.txt", "C:\\a\\bd.txt"), "C:\\a")
        self.assertEqual(store._common_folder("/srv/one/f.txt", "/srv/one/f.txt"), "/srv/one")


if __name__ == "__main__":
    unittest.main()
