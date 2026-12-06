# Add echo_table utility function for aligned tabular output

## Context
CLI applications built with Click often need to display structured data such as lists of records, status summaries, or configuration values in a clean, readable table. Currently, developers must manually calculate column widths, pad cells, and handle ANSI color codes when printing tables. Adding `click.echo_table` provides a built-in utility for aligned tabular output that integrates with Click's stream and color handling.

## Requirements
R1. Calling `click.echo_table(headers, rows, file=None, color=None, padding=2)` converts each cell in `headers` and `rows` to a string using `str(cell)`, calculates each column's width as the maximum display width across the header and all rows, and prints the header row followed by each data row using `click.echo(..., file=file, color=color)`.
R2. Column display width is calculated after stripping ANSI escape sequences from each cell so that styled text aligns visually with unstyled text.
R3. Each row is formatted by left-aligning every cell to its column width, joining adjacent columns with `" " * padding`, and omitting trailing spaces after the final column.
R4. When `rows` is empty and `headers` is non-empty, `click.echo_table` prints only the formatted `headers` row.
R5. When `headers` is empty and `rows` is empty, `click.echo_table` prints nothing.
R6. If `padding` is less than `0`, `click.echo_table` raises `ValueError` with the message `"padding must be non-negative"`.
R7. If any row in `rows` has a length different from `len(headers)`, `click.echo_table` raises `ValueError` with the message `"row length must match headers length"`.

## Public API
- `click.echo_table(headers: Sequence[Any], rows: Iterable[Sequence[Any]], file: IO[Any] | None = None, color: bool | None = None, padding: int = 2) -> None`, exported from `click` (`click/__init__.py`).

## Examples
```python
import click

click.echo_table(["Name", "Age"], [["Alice", "30"], ["Bob", "25"]])
```
Output:
```text
Name   Age
Alice  30
Bob    25
```

```python
import io
import click

buf = io.StringIO()
click.echo_table(
    ["Item", "Status"],
    [[click.style("db", fg="green"), "ok"], ["cache", "down"]],
    file=buf,
    color=False,
    padding=4,
)
```
`buf.getvalue()` is:
```text
Item     Status
db       ok
cache    down
```

## Out of scope
- Border characters, header separator lines, right/center alignment, or column-specific alignment options.
- Modifying `click.echo`, `click.secho`, or `click.HelpFormatter`.

## Constraints
- Existing behaviour and existing tests must keep working.
- No new dependencies.
