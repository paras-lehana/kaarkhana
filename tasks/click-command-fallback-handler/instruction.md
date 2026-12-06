# Add fallback_command to Group for handling unknown subcommands

## Context
Developers building command-line interfaces with Click need a way to handle arbitrary unknown subcommand names gracefully, such as proxying unrecognized commands to external tools, without raising a `NoSuchCommand` error.

## Requirements
R1. The `click.Group` constructor accepts an optional `fallback_command` keyword argument which defaults to `None`.
R2. The `fallback_command` parameter accepts either a `click.Command` instance or a callable function.
R3. When a `Group` receives an unknown subcommand name and `fallback_command` is set to a `click.Command` instance, it invokes that command, forwarding the unknown subcommand name as the first argument followed by any subsequent unparsed arguments.
R4. When a `Group` receives an unknown subcommand name and `fallback_command` is set to a callable function, it invokes that callable with the current `Context` and the list of remaining arguments including the unknown subcommand name.
R5. Explicitly registered subcommands take precedence over `fallback_command`, so any known subcommand name continues to invoke its registered command normally.
R6. If `fallback_command` is `None` (the default), invoking an unknown subcommand raises a `NoSuchCommand` exception as usual.

## Public API
- `click.Group(..., fallback_command: Command | t.Callable[..., t.Any] | None = None)` (importable from `click` and `click.core`).

## Examples
```python
import click

@click.group(fallback_command=click.Command("proxy", callback=lambda **kwargs: print("proxy")))
def cli():
    pass

# Running cli unknown-sub --flag will invoke the fallback command
```

## Out of scope
- Changing shell completion behavior for unknown subcommands.
- Modifying non-Group command classes.

## Constraints
- Existing behaviour and existing tests must keep working.
- No new dependencies.
