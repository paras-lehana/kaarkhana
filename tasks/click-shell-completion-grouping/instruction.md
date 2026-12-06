# Support category grouping metadata on CompletionItem

## Context
CLI applications with many commands, options, or completion values often benefit from grouping suggestions under named categories (such as "Commands", "Options", or "Files"). Adding a `category` attribute to `CompletionItem` lets custom and built-in shell completers attach group metadata to completion items so that shell completion renderers like Zsh and Fish can display category information alongside completions.

## Requirements
R1. `CompletionItem.__init__` accepts an optional `category: str | None = None` parameter and stores it on `self.category` (included in `__slots__`).
R2. Calling `CompletionItem("git", category="Commands")` initializes an instance with `item.category == "Commands"`, and omitting `category` initializes `item.category` to `None`.
R3. `ZshComplete.format_completion(item)` includes the category in the description line when `item.category` is a non-empty string: if `item.help` is also present, the description is `f"[{item.category}] {item.help}"`; if `item.help` is `None` or empty, the description is `f"[{item.category}]"`.
R4. In `ZshComplete.format_completion(item)`, when `item.category` is a non-empty string, colons in `item.value` are escaped as `r"\:"` because the description is not `"_"`, and the returned string has the form `f"{item.type}\n{value}\n{descr}"`.
R5. When `item.category` is `None` or empty, `ZshComplete.format_completion(item)` produces the exact same output as before (`help_ = item.help or "_"`, escaping colons in `item.value` only when `help_ != "_"`).
R6. `FishComplete.format_completion(item)` includes a category tag in the description after `\t` when `item.category` is a non-empty string: if `item.help` is also present, the description is `f"[{item.category}] {item.help}"` (with `\n` escaped as `\\n` and `\t` replaced by a space); if `item.help` is `None` or empty, the description is `f"[{item.category}]"`.
R7. When `item.category` is `None` or empty, `FishComplete.format_completion(item)` produces the exact same output as before.

## Public API
- `click.shell_completion.CompletionItem(value, type="plain", help=None, category=None, **kwargs)`
  - `item.category`: `str | None` attribute on `CompletionItem` instances.

## Examples
```python
from click.shell_completion import CompletionItem, FishComplete, ZshComplete

item = CompletionItem("git", help="Run git", category="Commands")
assert item.category == "Commands"

zsh = ZshComplete(cli, {}, "mycli", "_MYCLI_COMPLETE")
assert zsh.format_completion(item) == "plain\ngit\n[Commands] Run git"

fish = FishComplete(cli, {}, "mycli", "_MYCLI_COMPLETE")
assert fish.format_completion(item) == "plain,git\t[Commands] Run git"

item_no_help = CompletionItem("status", category="Commands")
assert zsh.format_completion(item_no_help) == "plain\nstatus\n[Commands]"
assert fish.format_completion(item_no_help) == "plain,status\t[Commands]"
```

## Out of scope
- Changing `BashComplete` or `PowerShellComplete` formatting.
- Modifying the shell completion script templates (`_SOURCE_ZSH`, `_SOURCE_FISH`, `_SOURCE_BASH`, `_SOURCE_POWERSHELL`).
- Automatically assigning categories to built-in `Command`, `Group`, or `Parameter` completions.

## Constraints
- Existing behaviour and existing tests must keep working.
- No new dependencies.
