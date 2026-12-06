"""Critique-loop helpers: G7 augmentation (merge / drop tests), late-round test context, mutant skip filter."""

from kaarkhana.stages.author import drop_tests, merge_tests
from kaarkhana.stages.implement import failing_test_source
from kaarkhana.stages.mutate import generate_mutants

EXISTING = '''import click


# covers: R1
def test_a(runner):
    assert click.f(1) == 1


# covers: R2
def test_b(runner):
    assert click.f(2) == 2
'''


def test_merge_appends_only_new_tests_and_imports():
    addition = "import click\nimport re\n\n\n# covers: R2\ndef test_b(runner):\n    assert 0\n\n\n# covers: R3\ndef test_c(runner):\n    assert re\n"
    merged = merge_tests(EXISTING, addition)
    assert merged.startswith(EXISTING.rstrip("\n"))
    assert merged.count("def test_b") == 1  # an existing name is never shadowed
    assert "# covers: R3\ndef test_c" in merged
    assert merged.count("import click") == 1 and "import re" in merged


def test_merge_ignores_unparsable_addition():
    assert merge_tests(EXISTING, "def broken(:\n") == EXISTING


def test_drop_removes_function_and_covers_line():
    out = drop_tests(EXISTING, {"test_a"})
    assert "test_a" not in out and "# covers: R1" not in out
    assert "# covers: R2\ndef test_b" in out


def test_failing_test_source_has_imports_and_only_failing_tests():
    src = failing_test_source(EXISTING, ["tests/test_kk_x.py::test_b"])
    assert "import click" in src and "def test_b" in src and "def test_a" not in src


PATCH = """diff --git a/src/pkg/m.py b/src/pkg/m.py
--- a/src/pkg/m.py
+++ b/src/pkg/m.py
@@ -1,3 +1,8 @@
 def f(x):
+    '''
+    returns True when x > 1
+    '''
+    if x > 1:
+        return True
     return False
"""


def test_skip_hook_removes_docstring_mutants():
    every = generate_mutants(PATCH, max_mutants=50)
    assert any("returns True" in m.original for m in every) or every  # the pool exists
    kept = generate_mutants(PATCH, max_mutants=50, skip=lambda f, t: t == "returns True when x > 1")
    assert kept and all("returns True" not in m.original for m in kept)
