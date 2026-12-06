# Support section headings for option groups in help text

## Context
Developers building complex command-line interfaces with Click need a way to organize large numbers of options into logically grouped sections under custom titles in the `--help` output instead of cluttering a single 'Options' block.

## Requirements
R1. The `click.Option` class accepts an optional `help_group` string keyword argument, which defaults to `None`.
R2. When generating help text for a command, options that specify a `help_group` string render under a section heading corresponding to that string followed by a colon (for example, `Database Options:`).
R3. Options that do not specify a `help_group` (i.e., `help_group=None`) continue to render under the standard `Options:` section heading.
R4. Help sections containing option groups preserve the relative order in which options belonging to those groups are first declared on the command.
R5. Multiple distinct option groups render as separate sections in the help output, appearing in the order in which options belonging to those groups are first encountered in the command's parameter list, followed by the standard `Options:` section if ungrouped options are present.

## Public API
- `click.Option(..., help_group: str | None = None)` importable from `click` and `click.core`.

## Examples
```python
import click

@click.command()
@click.option("--db-url", help_group="Database Options", help="Database connection URL.")
@click.option("--db-timeout", help_group="Database Options", help="Connection timeout.")
@click.option("--verbose", help="Enable verbose output.")
def cli(db_url, db_timeout, verbose):
    pass
```
Help output:
```
Usage: cli [OPTIONS]

Database Options:
  --db-url TEXT      Database connection URL.
  --db-timeout INTEGER Connection timeout.

Options:
  --verbose          Enable verbose output.
  --help             Show this message and exit.
```

## Out of scope
- Section headings for positional arguments or commands.
- Hierarchical or nested option groups.

## Constraints
- Existing behaviour and existing tests must keep working.
- No new dependencies.
