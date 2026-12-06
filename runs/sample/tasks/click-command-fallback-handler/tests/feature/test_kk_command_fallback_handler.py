import pytest
import click


# covers: R1, R6
def test_group_fallback_default(runner):
    group_cls = getattr(click, "Group")

    @group_cls()
    def cli():
        pass

    result = runner.invoke(cli, ["unknown-cmd"])
    assert result.exit_code != 0
    assert "No such command" in result.output


# covers: R2, R3
def test_group_fallback_command_instance(runner):
    group_cls = getattr(click, "Group")
    command_cls = getattr(click, "Command")

    called_with = []

    def proxy_callback(**kwargs):
        called_with.append(kwargs)
        click.echo("proxy-executed")

    fallback = command_cls("proxy", callback=proxy_callback, ignore_unknown_options=True, allow_extra_args=True)
    
    @group_cls(fallback_command=fallback)
    def cli():
        pass

    result = runner.invoke(cli, ["unknown-sub", "--flag", "arg1"])
    assert result.exit_code == 0
    assert "proxy-executed" in result.output


# covers: R2, R4
def test_group_fallback_callable(runner):
    group_cls = getattr(click, "Group")

    captured = {}

    def my_fallback(ctx, args):
        captured["ctx"] = ctx
        captured["args"] = args
        click.echo(f"callable-fallback: {args}")

    @group_cls(fallback_command=my_fallback)
    def cli():
        pass

    result = runner.invoke(cli, ["foo", "bar", "--baz"])
    assert result.exit_code == 0
    assert "callable-fallback: ['foo', 'bar', '--baz']" in result.output
    assert captured["ctx"] is not None


# covers: R5
def test_explicit_subcommand_precedence(runner):
    group_cls = getattr(click, "Group")
    command_cls = getattr(click, "Command")

    fallback = command_cls("proxy", callback=lambda **kwargs: click.echo("fallback"))

    @group_cls(fallback_command=fallback)
    def cli():
        pass

    @cli.command("known")
    def known():
        click.echo("known-executed")

    result = runner.invoke(cli, ["known"])
    assert result.exit_code == 0
    assert "known-executed" in result.output
    assert "fallback" not in result.output
