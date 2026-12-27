"""Fail if any notebook code cell is not valid Python (used by CI and pre-commit)."""

import ast
import sys
from pathlib import Path

import nbformat

ROOT = Path(__file__).resolve().parents[1]
bad = 0
nbs = sorted(p for p in ROOT.rglob("*.ipynb") if ".ipynb_checkpoints" not in p.parts)
for nb_path in nbs:
    nb = nbformat.read(nb_path, as_version=4)
    nbformat.validate(nb)
    for i, cell in enumerate(nb.cells):
        if cell.cell_type != "code":
            continue
        src = "\n".join(line for line in cell.source.splitlines() if not line.lstrip().startswith(("%", "!")))
        try:
            ast.parse(src)
        except SyntaxError as e:
            bad += 1
            print(f"SYNTAX ERROR {nb_path.relative_to(ROOT)} cell {i}: line {e.lineno}: {e.msg}")
print(f"checked {len(nbs)} notebooks, {bad} syntax errors")
sys.exit(1 if bad else 0)
