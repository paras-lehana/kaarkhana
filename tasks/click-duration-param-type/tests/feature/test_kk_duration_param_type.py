import datetime
import pytest
import click


# covers: R1, R6
def test_duration_type_attributes_and_singleton():
    Duration = click.Duration
    DURATION = click.DURATION

    assert issubclass(Duration, click.ParamType)
    assert Duration.name == "duration"
    assert isinstance(DURATION, Duration)
    assert click.types.DURATION is DURATION
    assert click.types.Duration is Duration


# covers: R2
def test_duration_convert_timedelta_instance():
    duration_type = click.Duration()
    td = datetime.timedelta(days=1, hours=2, minutes=3, seconds=4)
    result = duration_type.convert(td, None, None)
    assert result is td


# covers: R3
def test_duration_convert_standard_strings():
    duration_type = click.Duration()
    
    assert duration_type.convert("10s", None, None) == datetime.timedelta(seconds=10)
    assert duration_type.convert("5m", None, None) == datetime.timedelta(minutes=5)
    assert duration_type.convert("2h", None, None) == datetime.timedelta(hours=2)
    assert duration_type.convert("1d", None, None) == datetime.timedelta(days=1)
    assert duration_type.convert("1d2h30m5s", None, None) == datetime.timedelta(
        days=1, hours=2, minutes=30, seconds=5
    )


# covers: R4
def test_duration_convert_out_of_order_and_duplicates():
    duration_type = click.Duration()
    
    assert duration_type.convert("10s5m", None, None) == datetime.timedelta(minutes=5, seconds=10)
    assert duration_type.convert("1s2s", None, None) == datetime.timedelta(seconds=3)
    assert duration_type.convert("1d1d1h", None, None) == datetime.timedelta(days=2, hours=1)


# covers: R5
def test_duration_convert_invalid_strings():
    duration_type = click.Duration()
    invalid_inputs = ["", "   ", "10x", "5m 2s", "m", "10", "1.5h", "-10s", "1w"]

    for invalid in invalid_inputs:
        with pytest.raises(click.BadParameter) as exc_info:
            duration_type.convert(invalid, None, None)
        assert f"'{invalid}' is not a valid duration." in str(exc_info.value)


# covers: R7
def test_convert_type_timedelta():
    param_type = click.convert_type(datetime.timedelta)
    assert param_type is click.DURATION


# covers: R3, R6
def test_duration_cli_command(runner):
    @click.command()
    @click.option("--timeout", type=click.DURATION, default="30s")
    def cli(timeout):
        assert isinstance(timeout, datetime.timedelta)
        click.echo(f"Timeout: {int(timeout.total_seconds())}s")

    result = runner.invoke(cli, ["--timeout", "1h30m"])
    assert result.exit_code == 0
    assert "Timeout: 5400s" in result.output

    result_default = runner.invoke(cli, [])
    assert result_default.exit_code == 0
    assert "Timeout: 30s" in result_default.output


# covers: R5, R6
def test_duration_cli_invalid_input(runner):
    @click.command()
    @click.option("--timeout", type=click.DURATION)
    def cli(timeout):
        pass

    result = runner.invoke(cli, ["--timeout", "invalid"])
    assert result.exit_code != 0
    assert "'invalid' is not a valid duration." in result.output
