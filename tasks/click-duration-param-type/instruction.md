# Add Duration parameter type for parsing time spans into timedelta

## Context
CLI developers often need parameters that accept human-readable duration strings (such as `10s`, `5m`, `2h`, `1d`) and convert them into `datetime.timedelta` objects for easier time interval handling without manually writing regex parsing routines.

## Requirements
R1. `click.Duration` must subclass `click.ParamType[datetime.timedelta]` with the class attribute `name = "duration"`.
R2. `Duration.convert(value, param, ctx)` must return `value` unchanged if `value` is already an instance of `datetime.timedelta`.
R3. `Duration.convert(value, param, ctx)` must parse string representations of duration consisting of one or more integer-unit pairs where supported units are `d` (days), `h` (hours), `m` (minutes), and `s` (seconds) (for example, `'10s'`, `'5m'`, `'2h'`, `'1d'`, `'1d2h30m5s'`), and return the corresponding `datetime.timedelta` object.
R4. `Duration.convert(value, param, ctx)` must allow multiple occurrences or non-standard orderings of units in valid duration strings (for example `'10s5m'` or `'1s2s'`) and sum their total duration into the returned `datetime.timedelta`.
R5. If `value` is a string that is empty, contains whitespace, contains invalid/unrecognized units, missing numeric amounts, or invalid trailing characters (such as `'10x'`), `Duration.convert` must call `self.fail(f"'{value}' is not a valid duration.", param, ctx)` raising a `click.BadParameter` exception.
R6. `click.DURATION` must be exposed as a pre-instantiated singleton instance of `click.Duration`.
R7. `click.convert_type(datetime.timedelta)` must return `click.DURATION`.

## Public API
- `click.Duration` (subclass of `click.ParamType[datetime.timedelta]`, importable from `click` and `click.types`)
- `click.DURATION` (instance of `click.Duration`, importable from `click` and `click.types`)

## Examples
```python
import datetime
import click

# Direct conversion
duration_type = click.Duration()
delta = duration_type.convert("1d2h30m5s", None, None)
assert delta == datetime.timedelta(days=1, hours=2, minutes=30, seconds=5)

# CLI Command usage
@click.command()
@click.option("--timeout", type=click.DURATION, default="30s")
def worker(timeout: datetime.timedelta):
    click.echo(f"Timeout in seconds: {timeout.total_seconds()}")
```

## Out of scope
- Support for fractional duration units (e.g., `'1.5h'`).
- Support for negative durations or negative sign prefixes (e.g., `'-10s'`).
- Support for units larger than days, such as weeks (`w`), months (`M`), or years (`y`).

## Constraints
- Existing behaviour and existing tests must keep working.
- No new dependencies.
