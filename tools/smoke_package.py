"""Responsibility: end-to-end proof of packaging + verifier with a probe feature on click (full, partial and regression).
Boundary: needs Docker and the Harbor CLI (run on the Docker host); writes only under runs/smoke/.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kaarkhana.adapters.click import ClickAdapter  # noqa: E402
from kaarkhana.models import Candidate, GateResult, TaskDraft  # noqa: E402
from kaarkhana.stages.harbor import validate, write_matrix  # noqa: E402
from kaarkhana.stages.package import write_task_package  # noqa: E402

OUT = ROOT / "runs" / "smoke"
TEST_PATH = "tests/test_kk_probe.py"
F2P = [f"{TEST_PATH}::test_probe_value", f"{TEST_PATH}::test_probe_type"]
P2P = ["tests/test_basic.py::test_basic_functionality", "tests/test_basic.py::test_repr",
       "tests/test_basic.py::test_return_values"]

TEST_CODE = """import click.utils


def test_probe_value():
    assert click.utils.probe_answer() == 42


def test_probe_type():
    assert isinstance(click.utils.probe_answer(), int)
"""

INSTRUCTION = """# Add `click.utils.probe_answer`

Add a public function `probe_answer()` to `click.utils` that takes no arguments and returns the integer `42`.
"""


def append_probe(body: str) -> str:
    """Bash that appends `def probe_answer() -> int: <body>` to the end of src/click/utils.py."""
    return f"cat >> src/click/utils.py <<'KK_EOF'\n\n\ndef probe_answer() -> int:\n    {body}\nKK_EOF\n"


BREAK_REPR = """python3 - <<'KK_EOF'
from pathlib import Path
p = Path("src/click/core.py")
old = 'return f"<{self.__class__.__name__} {self.name}>"'
text = p.read_text()
assert old in text, "repr line not found"
p.write_text(text.replace(old, 'return f"<{self.__class__.__name__}: {self.name}>"', 1))
KK_EOF
"""

VARIANTS = {
    # slug: (bash that edits /repo, expected nop, expected oracle)
    "smoke-probe": (append_probe("return 42"), 0.0, 1.0),
    "smoke-probe-partial": (append_probe("return 42.0"), 0.0, 0.5),  # value test passes, type test fails
    "smoke-probe-regress": (append_probe("return 42") + BREAK_REPR, 0.0, 0.0),  # breaks P2P test_repr
}


def in_container(image: str, script: str) -> str:
    proc = subprocess.run(["docker", "run", "--rm", "-i", image, "bash", "-s"], input=script,
                          capture_output=True, text=True, check=True)
    return proc.stdout


def make_patch(image: str, edit: str) -> str:
    patch = in_container(image, "set -e\ncd /repo\n" + edit + "git diff --no-color\n")
    if "diff --git" not in patch:
        raise SystemExit(f"no patch produced by:\n{edit}")
    return patch


def check_p2p_exist(image: str) -> None:
    out = in_container(image, "cd /repo && python -m pytest --collect-only -q -p no:cacheprovider tests/test_basic.py\n")
    missing = [i for i in P2P if i not in out.splitlines()]
    if missing:
        raise SystemExit(f"P2P ids not collected: {missing}")


def make_draft(slug: str, patch: str) -> TaskDraft:
    cand = Candidate(id=slug, title=f"Smoke: add click.utils.probe_answer ({slug})",
                     summary="Probe task that checks the packaging and the verifier end to end.",
                     subsystem="utils", change_kind="new_api", surface="python_api",
                     public_api=["click.utils.probe_answer"], files_likely=["src/click/utils.py"],
                     acceptance=["probe_answer() returns the int 42"], novelty_terms=["probe_answer"], difficulty="S")
    draft = TaskDraft(slug=slug, candidate=cand, instruction_md=INSTRUCTION, test_path=TEST_PATH,
                      test_code=TEST_CODE, patch=patch, f2p=list(F2P), p2p=list(P2P))
    draft.gates["smoke"] = GateResult("smoke", True, {"note": "hand-built probe, not factory output"})
    draft.log("smoke", "built", variant=slug)
    return draft


def check_reproducible(draft: TaskDraft, adapter: ClickAdapter, task_dir: Path, evidence: dict) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        again = write_task_package(draft, adapter.spec, adapter, Path(tmp), evidence=evidence)
        if (again / "manifest.sha256").read_bytes() != (task_dir / "manifest.sha256").read_bytes():
            raise SystemExit(f"{draft.task_name}: packaging is not byte-reproducible")


def oracle_report(row: dict) -> str:
    trial = row.get("oracle", {}).get("trial_dir")
    report = Path(trial) / "verifier" / "report.json" if trial else None
    if not report or not report.is_file():
        return "no report.json"
    data = json.loads(report.read_text(encoding="utf-8"))
    return (f"{data.get('reason')}; f2p {data['fail_to_pass']['passed']}/{data['fail_to_pass']['total']}, "
            f"p2p {data['pass_to_pass']['passed']}/{data['pass_to_pass']['total']}, "
            f"failing {list(data['fail_to_pass']['failing']) + list(data['pass_to_pass']['failing'])}")


def main() -> int:
    adapter = ClickAdapter()
    image = adapter.spec.image_tag
    check_p2p_exist(image)
    tasks_root = OUT / "tasks"
    shutil.rmtree(tasks_root, ignore_errors=True)
    dirs = []
    for slug, (edit, _, _) in VARIANTS.items():
        draft = make_draft(slug, make_patch(image, edit))
        evidence = {"smoke": True}
        task_dir = write_task_package(draft, adapter.spec, adapter, tasks_root, evidence=evidence)
        check_reproducible(draft, adapter, task_dir, evidence)
        dirs.append(task_dir)
        print(f"packaged {task_dir}")
    harbor_bin = shutil.which("harbor") or str(Path(sys.executable).parent / "harbor")
    results = validate(dirs, OUT / "jobs", harbor_bin=harbor_bin, concurrency=3)
    write_matrix(results, OUT / "matrix.md", OUT / "matrix.json")
    print((OUT / "matrix.md").read_text(encoding="utf-8"))
    ok = True
    for slug, (_, want_nop, want_oracle) in VARIANTS.items():
        row = results[f"click-{slug}"]
        got = (row["nop"]["reward"], row["oracle"]["reward"])
        good = got == (want_nop, want_oracle) and not row["nop"]["exception"] and not row["oracle"]["exception"]
        ok &= good
        print(f"{'OK ' if good else 'BAD'} click-{slug}: nop={got[0]} oracle={got[1]} "
              f"(want {want_nop}/{want_oracle}) | oracle: {oracle_report(row)}")
        for agent in ("nop", "oracle"):
            if row[agent]["exception"]:
                print(f"    {agent} exception: {row[agent]['exception']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
