import click
from click.shell_completion import CompletionItem, FishComplete, ZshComplete


# covers: R1, R2
def test_completion_item_category_init_and_slots():
    item = CompletionItem("git", category="Commands")
    assert item.category == "Commands"

    default_item = CompletionItem("git")
    assert default_item.category is None

    assert "category" in CompletionItem.__slots__


# covers: R3, R4
def test_zsh_format_completion_with_category_and_help():
    cli = click.Command("mycli")
    zsh = ZshComplete(cli, {}, "mycli", "_MYCLI_COMPLETE")

    item = CompletionItem("git", help="Run git", category="Commands")
    assert zsh.format_completion(item) == "plain\ngit\n[Commands] Run git"

    dir_item = CompletionItem("src", type="dir", help="Source", category="Files")
    assert zsh.format_completion(dir_item) == "dir\nsrc\n[Files] Source"


# covers: R3, R4
def test_zsh_format_completion_with_category_no_help():
    cli = click.Command("mycli")
    zsh = ZshComplete(cli, {}, "mycli", "_MYCLI_COMPLETE")

    item_none = CompletionItem("status", category="Commands")
    assert zsh.format_completion(item_none) == "plain\nstatus\n[Commands]"

    item_empty = CompletionItem("status", help="", category="Commands")
    assert zsh.format_completion(item_empty) == "plain\nstatus\n[Commands]"


# covers: R4
def test_zsh_format_completion_escapes_colons_with_category():
    cli = click.Command("mycli")
    zsh = ZshComplete(cli, {}, "mycli", "_MYCLI_COMPLETE")

    item_no_help = CompletionItem("foo:bar", category="Options")
    assert zsh.format_completion(item_no_help) == "plain\nfoo\\:bar\n[Options]"

    item_with_help = CompletionItem("foo:bar", help="Baz", category="Options")
    assert zsh.format_completion(item_with_help) == "plain\nfoo\\:bar\n[Options] Baz"


# covers: R5
def test_zsh_format_completion_without_category_or_empty_category():
    cli = click.Command("mycli")
    zsh = ZshComplete(cli, {}, "mycli", "_MYCLI_COMPLETE")

    assert zsh.format_completion(CompletionItem("foo:bar")) == "plain\nfoo:bar\n_"
    assert (
        zsh.format_completion(CompletionItem("foo:bar", category=""))
        == "plain\nfoo:bar\n_"
    )
    assert (
        zsh.format_completion(CompletionItem("foo:bar", help="Baz", category=None))
        == "plain\nfoo\\:bar\nBaz"
    )
    assert (
        zsh.format_completion(CompletionItem("foo:bar", help="Baz", category=""))
        == "plain\nfoo\\:bar\nBaz"
    )


# covers: R6
def test_fish_format_completion_with_category_and_help():
    cli = click.Command("mycli")
    fish = FishComplete(cli, {}, "mycli", "_MYCLI_COMPLETE")

    item = CompletionItem("git", help="Run git", category="Commands")
    assert fish.format_completion(item) == "plain,git\t[Commands] Run git"

    escaped_item = CompletionItem(
        "git", help="Line1\nLine2\tTab", category="Commands"
    )
    assert (
        fish.format_completion(escaped_item)
        == "plain,git\t[Commands] Line1\\nLine2 Tab"
    )


# covers: R6
def test_fish_format_completion_with_category_no_help():
    cli = click.Command("mycli")
    fish = FishComplete(cli, {}, "mycli", "_MYCLI_COMPLETE")

    item_none = CompletionItem("status", category="Commands")
    assert fish.format_completion(item_none) == "plain,status\t[Commands]"

    item_empty = CompletionItem("status", help="", category="Commands")
    assert fish.format_completion(item_empty) == "plain,status\t[Commands]"


# covers: R7
def test_fish_format_completion_without_category_or_empty_category():
    cli = click.Command("mycli")
    fish = FishComplete(cli, {}, "mycli", "_MYCLI_COMPLETE")

    assert fish.format_completion(CompletionItem("status")) == "plain,status"
    assert (
        fish.format_completion(CompletionItem("status", category=""))
        == "plain,status"
    )
    assert (
        fish.format_completion(CompletionItem("git", help="Run git", category=None))
        == "plain,git\tRun git"
    )
    assert (
        fish.format_completion(CompletionItem("git", help="Run git", category=""))
        == "plain,git\tRun git"
    )
