"""Unified-diff parsing — the piece that makes `ScanMode.DIFF` reachable."""

from __future__ import annotations

from codesentry.vcs.diff import parse_unified_diff, restrict_to_diff
from tests.conftest import make_file

SIMPLE = """diff --git a/app.py b/app.py
index 1234567..89abcde 100644
--- a/app.py
+++ b/app.py
@@ -1,4 +1,6 @@
 import os
+import subprocess
 
-old_line = 1
+new_line = 2
+another = 3
 tail = 4
"""


class TestParse:
    def test_added_line_numbers_are_new_file_positions(self) -> None:
        [changed] = parse_unified_diff(SIMPLE)
        assert changed.path == "app.py"
        # hunk starts at new line 1: 1=import os, 2=+import subprocess,
        # 3=blank, 4=+new_line, 5=+another, 6=tail
        assert changed.added_lines == {2, 4, 5}
        assert changed.removed_count == 1

    def test_new_file_detected(self) -> None:
        diff = """diff --git a/n.py b/n.py
new file mode 100644
--- /dev/null
+++ b/n.py
@@ -0,0 +1,2 @@
+a = 1
+b = 2
"""
        [changed] = parse_unified_diff(diff)
        assert changed.is_new_file
        assert changed.added_lines == {1, 2}

    def test_deleted_file_is_not_reportable(self) -> None:
        diff = """diff --git a/gone.py b/gone.py
deleted file mode 100644
--- a/gone.py
+++ /dev/null
@@ -1,2 +0,0 @@
-a = 1
-b = 2
"""
        [changed] = parse_unified_diff(diff)
        assert changed.is_deleted
        assert not changed.is_reportable

    def test_multiple_files(self) -> None:
        diff = SIMPLE + """diff --git a/b.py b/b.py
--- a/b.py
+++ b/b.py
@@ -1 +1,2 @@
 x = 1
+y = 2
"""
        changed = parse_unified_diff(diff)
        assert [c.path for c in changed] == ["app.py", "b.py"]
        assert changed[1].added_lines == {2}

    def test_multiple_hunks_track_offsets(self) -> None:
        diff = """diff --git a/m.py b/m.py
--- a/m.py
+++ b/m.py
@@ -1,2 +1,3 @@
 a
+b
 c
@@ -20,2 +21,3 @@
 x
+y
 z
"""
        [changed] = parse_unified_diff(diff)
        assert changed.added_lines == {2, 22}

    def test_binary_file_marked(self) -> None:
        diff = """diff --git a/i.png b/i.png
index 111..222 100644
Binary files a/i.png and b/i.png differ
"""
        [changed] = parse_unified_diff(diff)
        assert changed.is_binary
        assert not changed.added_lines


class TestHostileInput:
    """A diff comes from a stranger's pull request."""

    def test_empty_diff(self) -> None:
        assert parse_unified_diff("") == []

    def test_garbage_never_raises(self) -> None:
        for junk in ("@@@@@@", "diff --git", "\x00\x01", "+++ \n@@ -x,y +z @@", "@@ -1,1 +1,1 @@"):
            parse_unified_diff(junk)

    def test_path_traversal_rejected(self) -> None:
        diff = """diff --git a/../../etc/passwd b/../../etc/passwd
--- a/../../etc/passwd
+++ b/../../etc/passwd
@@ -1 +1,2 @@
 x
+root::0:0
"""
        for changed in parse_unified_diff(diff):
            assert ".." not in changed.path.split("/")

    def test_absolute_path_rejected(self) -> None:
        diff = "diff --git a//etc/shadow b//etc/shadow\n+++ b//etc/shadow\n@@ -1 +1 @@\n+x\n"
        for changed in parse_unified_diff(diff):
            assert not changed.path.startswith("/")


class TestRestrictToDiff:
    def test_changed_file_gets_its_added_lines(self) -> None:
        files = [make_file("app.py", "a\nb\nc\n"), make_file("other.py", "z\n")]
        changed = parse_unified_diff(SIMPLE)
        restricted = {f.path: f for f in restrict_to_diff(files, changed)}

        assert restricted["app.py"].reportable_lines == frozenset({2, 4, 5})
        assert restricted["app.py"].can_report(2)
        assert not restricted["app.py"].can_report(3)

    def test_untouched_file_reports_nothing(self) -> None:
        """Content is kept for context, but nothing in it is reportable."""
        files = [make_file("other.py", "z\n")]
        restricted = restrict_to_diff(files, parse_unified_diff(SIMPLE))
        assert restricted[0].reportable_lines == frozenset()
        assert not restricted[0].can_report(1)
        assert restricted[0].content == "z\n"

    def test_content_is_preserved(self) -> None:
        files = [make_file("app.py", "a\nb\nc\n")]
        restricted = restrict_to_diff(files, parse_unified_diff(SIMPLE))
        assert restricted[0].content == "a\nb\nc\n"
