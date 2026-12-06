You are an expert maintainer of {{repo}} (version {{base_ref}}). Implement the feature below as a minimal, idiomatic
change that matches the surrounding code style (type hints, docstrings, naming, exports in `__init__.py` when the
statement says a name is public).

## Task statement
{{instruction}}

## Source files you may edit (current content at the base commit, plus your earlier edits if any)
{{files}}
{{feedback}}
## How to answer
Reply ONLY with edit blocks. Each block names a file path on its own line, then a SEARCH section that matches the
current file content exactly (including indentation, at least 3 lines so it is unique), then the replacement:

src/click/example.py
<<<<<<< SEARCH
exact existing lines
=======
new lines
>>>>>>> REPLACE

To create a new file, use an empty SEARCH section. You may only edit files under `src/` (and `CHANGES.md`).
Never edit tests. Do not reformat unrelated code.
