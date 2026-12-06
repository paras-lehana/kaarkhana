# Support priority ordering in Context.call_on_close

## Context
Applications using Click often register multiple cleanup callbacks on a `Context` via `call_on_close`. Currently, callbacks always run in strict LIFO order, which can be inconvenient when independent subsystems register cleanup hooks at different times but require a specific teardown order (for example, flushing buffers before closing a connection). Adding a numerical `priority` parameter lets callers control teardown order explicitly while preserving default LIFO behavior.

## Requirements
R1. `Context.call_on_close(f, priority=0)` accepts an optional numerical `priority` parameter (`int` or `float`) with a default of `0`, registers `f` for execution on context close, and returns `f`.
R2. When `ctx.close()` is called, or when the context closes upon exiting a `with` block or calling `ctx.exit()`, callbacks with higher `priority` values execute before callbacks with lower `priority` values.
R3. Callbacks registered with equal `priority` values execute in LIFO (last-in, first-out) order relative to one another.
R4. Negative, zero, positive, and floating-point `priority` values are supported and ordered numerically (for example, `10` runs before `1.5`, which runs before `0`, which runs before `-5`).
R5. Calling `ctx.call_on_close(f)` without specifying `priority` defaults to `priority=0`, preserving backward-compatible LIFO execution order when all callbacks use the default priority.
R6. If a registered callback raises an exception during context teardown, remaining registered callbacks still execute, and the exception is propagated after teardown completes.

## Public API
- `click.Context.call_on_close(self, f: Callable[..., Any], priority: int | float = 0) -> Callable[..., Any]` (also accessible via `click.core.Context.call_on_close`).

## Examples
```python
import click

order = []
with click.Context(click.Command("app")) as ctx:
    ctx.call_on_close(lambda: order.append("default-1"))
    ctx.call_on_close(lambda: order.append("low"), priority=-10)
    ctx.call_on_close(lambda: order.append("high"), priority=10)
    ctx.call_on_close(lambda: order.append("default-2"))

assert order == ["high", "default-2", "default-1", "low"]
```

```python
import click

order = []
ctx = click.Context(click.Command("app"))
ctx.call_on_close(lambda: order.append("first-mid"), priority=1.5)
ctx.call_on_close(lambda: order.append("second-mid"), priority=1.5)
ctx.call_on_close(lambda: order.append("top"), priority=2)
ctx.close()

assert order == ["top", "second-mid", "first-mid"]
```

## Out of scope
- Adding a `priority` parameter to `Context.with_resource`.
- Changing the behavior of `Command`, `Group`, or parameter callbacks.

## Constraints
- Existing behaviour and existing tests must keep working.
- No new dependencies.
