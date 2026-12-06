import pytest
import click


# covers: R1
def test_option_help_group_init():
    opt_cls = getattr(click, "Option")
    opt = opt_cls(["--foo"], help_group="Custom Group")
    assert opt.help_group == "Custom Group"

    opt_default = opt_cls(["--bar"])
    assert opt_default.help_group is None


# covers: R2, R3
def test_help_group_rendering(runner):
    @click.command()
    @click.option("--db-url", help_group="Database Options", help="Database URL.")
    @click.option("--verbose", help="Verbose mode.")
    def cli(db_url, verbose):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Database Options:" in result.output
    assert "Options:" in result.output
    assert "--db-url" in result.output
    assert "--verbose" in result.output


# covers: R4
def test_help_group_preserves_order(runner):
    @click.command()
    @click.option("--beta", help_group="Group B", help="Beta option.")
    @click.option("--alpha", help_group="Group A", help="Alpha option.")
    @click.option("--gamma", help_group="Group B", help="Gamma option.")
    def cli(beta, alpha, gamma):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    
    group_a_idx = result.output.index("Group A:")
    group_b_idx = result.output.index("Group B:")
    
    # Group B appears first because --beta is declared first
    assert group_b_idx < group_a_idx

    # Within Group B, --beta appears before --gamma
    beta_idx = result.output.index("--beta")
    gamma_idx = result.output.index("--gamma")
    assert beta_idx < gamma_idx


# covers: R5
def test_multiple_groups_and_standard_options(runner):
    @click.command()
    @click.option("--standard", help="Standard option.")
    @click.option("--custom", help_group="Custom Group", help="Custom option.")
    def cli(standard, custom):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    
    custom_idx = result.output.index("Custom Group:")
    options_idx = result.output.index("Options:")
    
    # Custom group appears first since --custom is encountered before --standard
    assert custom_idx < options_idx
