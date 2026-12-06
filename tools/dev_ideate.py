"""Developer smoke check for P1 + G1: print the candidates the model proposes and the novelty verdicts.

Usage (on the Docker host, from the repo root): python tools/dev_ideate.py [count]
"""

from __future__ import annotations

import sys
from pathlib import Path

from kaarkhana.adapters import get_adapter
from kaarkhana.llm import LLM, LLMConfig
from kaarkhana.repo import RepoMirror
from kaarkhana.stages.ideate import ideate, novelty_gate

adapter = get_adapter("click")
mirror = RepoMirror(adapter.spec, Path("cache"))
llm = LLM(LLMConfig.from_env(), Path("runs/dev/cassette"))
outline = adapter.outline(mirror.show, mirror.files())
print(f"outline chars: {len(outline)}; upstream {mirror.upstream[:12]}")
for cand in ideate(llm, adapter, mirror, int(sys.argv[1]) if len(sys.argv) > 1 else 12):
    gate = novelty_gate(cand, mirror, ("src/click",))
    print(f"{'NEW ' if gate.passed else 'SEEN'} {cand.id:40} {cand.cell} terms={gate.details['terms']}")
    if not gate.passed:
        print(f"      hits: {list(gate.details['hits'].items())[:2]}")
print(llm.calls)
