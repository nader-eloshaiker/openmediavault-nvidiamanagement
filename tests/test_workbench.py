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
DASHBOARD = os.path.join(WORKBENCH, "dashboard.d")
# The classic UI and Atrium UI store the user's chosen widgets by ID, so
# an ID never changes. New widgets are added here with a new UUID.
WIDGET_IDS = {
    "nvidiamanagement-gauge-load.yaml": "2d6cfb67-7227-4652-aaf0-a96dd7d51754",
    "nvidiamanagement-gauge-memory.yaml": "8ec12cca-d6f2-4323-98b0-381ad87d3536",
    "nvidiamanagement-gauge-temperature.yaml":
        "fa5d807a-af13-4656-a73d-49e1f2e35c6c",
    "nvidiamanagement-live-activity.yaml":
        "88950a37-10de-4ad1-b3a5-76054cac5d54",
    "nvidiamanagement-live-temperature.yaml":
        "3d9a3e33-56d8-45e7-b560-dc0324b768df",
    "nvidiamanagement-programs.yaml": "97bd3264-1a2b-435a-a4aa-31ebd1d5e7b5",
    "nvidiamanagement-summary.yaml": "f34610cf-74ad-4bea-8acc-edffa233310c",
}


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


class Dashboard(unittest.TestCase):

    def widgets(self):
        found = {}
        for path in sorted(glob.glob(os.path.join(DASHBOARD, "*.yaml"))):
            with open(path, encoding="utf-8") as f:
                found[os.path.basename(path)] = f.read()
        self.assertTrue(found)
        return found

    def test_ids_never_change(self):
        ids = {}
        for name, text in self.widgets().items():
            match = re.search(r"^  id: (\S+)$", text, re.M)
            self.assertTrue(match, name)
            ids[name] = match.group(1)
        self.assertEqual(ids, WIDGET_IDS)

    def test_data_source_only(self):
        # OMV 8.10 reads a widget's data from `dataSource`. A widget has
        # only that one, not also the old `request` or `store` key.
        for name, text in self.widgets().items():
            self.assertEqual(len(re.findall(r"^  dataSource:$", text, re.M)),
                             1, name)
            self.assertNotRegex(text, r"(?m)^\s+(request|store):", name)

    def test_live_charts(self):
        # A live chart has 1 to 4 series and polls no faster than every
        # 5 seconds; its data call is a read that returns plain numbers.
        charts = 0
        for name, text in self.widgets().items():
            if not re.search(r"^  type: livechart$", text, re.M):
                continue
            charts += 1
            period = re.search(r"^  reloadPeriod: (\d+)$", text, re.M)
            self.assertTrue(period and int(period.group(1)) >= 5000, name)
            series = re.findall(r"^      - prop: ", text, re.M)
            self.assertTrue(1 <= len(series) <= 4, name)
            self.assertRegex(text, r"(?m)^        method: get\w+$", name)
        self.assertGreater(charts, 0)

    def test_depends_on_omv_8_10(self):
        # dataSource and livechart came with openmediavault 8.10.0; cols
        # would need 8.11.0.
        with open(os.path.join(ROOT, "debian", "control"),
                  encoding="utf-8") as f:
            self.assertIn("openmediavault (>= 8.10.0)", f.read())
        for name, text in self.widgets().items():
            self.assertNotRegex(text, r"(?m)^  cols:", name)


if __name__ == "__main__":
    unittest.main()
