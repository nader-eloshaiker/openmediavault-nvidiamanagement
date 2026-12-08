"""Checks on the workbench YAML files that need no browser."""

import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKBENCH = os.path.join(ROOT, "usr", "share", "openmediavault", "workbench")
# RPC fields that carry text chosen by someone other than the admin:
# program and container names, compose projects, kernel messages.
UNTRUSTED = {"program", "file", "container", "project", "text"}


def yaml_files():
    return sorted(glob.glob(os.path.join(WORKBENCH, "**", "*.yaml"),
                            recursive=True))


def columns(path):
    """The datatable columns of a workbench file, as dicts of their
    top-level `key: value` lines. A small line parser, so the tests need
    no PyYAML."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    found, i = [], 0
    while i < len(lines):
        match = re.match(r"^(\s*)columns:\s*$", lines[i])
        i += 1
        if not match:
            continue
        base = len(match.group(1))
        while i < len(lines):
            item = re.match(r"^(\s*)- (\w+):\s*(.*)$", lines[i])
            if not item or len(item.group(1)) < base:
                break
            indent = len(item.group(1))
            column = {item.group(2): item.group(3)}
            i += 1
            while i < len(lines) and (not lines[i].strip() or
                                      len(lines[i]) - len(lines[i].lstrip())
                                      > indent):
                pair = re.match(r"^\s{%d}(\w+):\s*(.*)$" % (indent + 2),
                                lines[i])
                if pair:
                    column[pair.group(1)] = pair.group(2)
                i += 1
            found.append(column)
    return found


class Workbench(unittest.TestCase):

    def test_no_escaped_quotes(self):
        # In a plain YAML value a backslash is kept as it is, so _("a \"b\"")
        # shows the backslashes in the web UI. Seen on the test NAS in a
        # tooltip.
        files = yaml_files()
        self.assertTrue(files)
        for path in files:
            with open(path, encoding="utf-8") as f:
                for number, line in enumerate(f, 1):
                    self.assertNotIn('\\"', line,
                                     f"{os.path.relpath(path, ROOT)}:{number}")

    def test_every_column_has_a_cell_template(self):
        # OMV 8 draws a column without cellTemplateName through the grid's
        # default cell, which binds the value as (sanitized) HTML: a
        # program named <a href=...> would show as a link. Seen in OMV
        # 8.8's workbench bundle.
        total = 0
        for path in yaml_files():
            for column in columns(path):
                total += 1
                where = "%s: %s" % (os.path.relpath(path, ROOT),
                                    column.get("prop"))
                self.assertIn("cellTemplateName", column, where)
                if column.get("prop") in UNTRUSTED:
                    self.assertEqual(column["cellTemplateName"], "text",
                                     where)
        self.assertGreater(total, 20)

    def test_parser_sees_untrusted_columns(self):
        props = {c.get("prop") for p in yaml_files() for c in columns(p)}
        self.assertTrue(UNTRUSTED <= props, UNTRUSTED - props)


if __name__ == "__main__":
    unittest.main()
