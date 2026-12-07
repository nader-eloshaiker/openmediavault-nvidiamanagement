"""Checks on the workbench YAML files that need no browser."""

import glob
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKBENCH = os.path.join(ROOT, "usr", "share", "openmediavault", "workbench")


class Workbench(unittest.TestCase):

    def test_no_escaped_quotes(self):
        # In a plain YAML value a backslash is kept as it is, so _("a \"b\"")
        # shows the backslashes in the web UI. Seen on the test NAS in a
        # tooltip.
        files = glob.glob(os.path.join(WORKBENCH, "**", "*.yaml"),
                          recursive=True)
        self.assertTrue(files)
        for path in files:
            with open(path, encoding="utf-8") as f:
                for number, line in enumerate(f, 1):
                    self.assertNotIn('\\"', line,
                                     f"{os.path.relpath(path, ROOT)}:{number}")


if __name__ == "__main__":
    unittest.main()
