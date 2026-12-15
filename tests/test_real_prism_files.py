"""Files written by real GraphPad Prism (MIT-licensed fixtures from the R package pzfx, see demo-data/prism-real-pzfx/LICENSE-pzfx)."""
import glob
import os
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from figstat import pzfx   # noqa: E402

FILES = sorted(glob.glob(os.path.join(ROOT, "demo-data", "prism-real-pzfx", "*.pzfx")))
UNSUPPORTED = {"column_hugetable.pzfx"}   # kept on save, not shown


def read(path):
    with open(path, encoding="utf-8-sig") as fh:
        return fh.read()


def table_ids(text):
    root = ET.fromstring(text)
    return [t.get("ID") for t in list(root) if t.tag in ("Table", "HugeTable")]


class RealPrismFiles(unittest.TestCase):
    def test_fixtures_present(self):
        self.assertGreaterEqual(len(FILES), 20)

    def test_every_file_loads_and_roundtrips_without_losing_tables(self):
        for f in FILES:
            with self.subTest(file=os.path.basename(f)):
                text = read(f)
                proj = pzfx.loads(text)
                if os.path.basename(f) not in UNSUPPORTED:
                    self.assertTrue(proj.tables)
                self.assertEqual(table_ids(pzfx.dumps(proj)), table_ids(text))

    def test_known_values(self):
        by = {os.path.basename(f): pzfx.loads(read(f)) for f in FILES}
        self.assertEqual(next(iter(by["comma_decimal.pzfx"].tables.values())).values(0), [3.5])


if __name__ == "__main__":
    unittest.main()
