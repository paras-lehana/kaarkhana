import io

import pytest

import click


# covers: R1, R3
def test_echo_table_basic(runner):
    buf = io.StringIO()
    click.echo_table(
        ["Name", "Age"],
        [["Alice", 30], ["Bob", 25]],
        file=buf,
    )
    assert buf.getvalue() == "Name   Age\nAlice  30\nBob    25\n"

    @click.command()
    def cli():
        click.echo_table(["Key", "Val"], [["a", 1], ["longer", None]])

    result = runner.invoke(cli)
    assert result.exit_code == 0
    assert result.output == "Key     Val\na       1\nlonger  None\n"


# covers: R1, R3
def test_echo_table_padding_and_no_trailing_spaces():
    buf = io.StringIO()
    click.echo_table(
        ["Item", "Status"],
        [["db", "ok"], ["cache", "down"]],
        file=buf,
        padding=4,
    )
    lines = buf.getvalue().splitlines()
    assert lines == [
        "Item     Status",
        "db       ok",
        "cache    down",
    ]
    for line in lines:
        assert line == line.rstrip(" ")

    buf_zero = io.StringIO()
    click.echo_table(["A", "B"], [["1", "2"]], file=buf_zero, padding=0)
    assert buf_zero.getvalue() == "AB\n12\n"


# covers: R2, R3
def test_echo_table_ansi_alignment():
    styled_db = click.style("db", fg="green")
    styled_header = click.style("Item", bold=True)

    buf_color = io.StringIO()
    click.echo_table(
        [styled_header, "Status"],
        [[styled_db, "ok"], ["cache", "down"]],
        file=buf_color,
        color=True,
        padding=4,
    )
    assert buf_color.getvalue() == (
        f"{styled_header}     Status\n"
        f"{styled_db}       ok\n"
        "cache    down\n"
    )

    buf_no_color = io.StringIO()
    click.echo_table(
        [styled_header, "Status"],
        [[styled_db, "ok"], ["cache", "down"]],
        file=buf_no_color,
        color=False,
        padding=4,
    )
    assert buf_no_color.getvalue() == (
        "Item     Status\n"
        "db       ok\n"
        "cache    down\n"
    )


# covers: R1
def test_echo_table_rows_iterable():
    buf = io.StringIO()
    rows = (pair for pair in [("x", 10), ("yy", 2)])
    click.echo_table(["K", "V"], rows, file=buf)
    assert buf.getvalue() == "K   V\nx   10\nyy  2\n"


# covers: R3, R4
def test_echo_table_empty_rows():
    buf = io.StringIO()
    click.echo_table(["ColA", "ColB"], [], file=buf)
    assert buf.getvalue() == "ColA  ColB\n"


# covers: R5
def test_echo_table_empty_headers_and_rows():
    buf = io.StringIO()
    click.echo_table([], [], file=buf)
    assert buf.getvalue() == ""


# covers: R6
def test_echo_table_negative_padding():
    buf = io.StringIO()
    with pytest.raises(ValueError) as exc_info:
        click.echo_table(["A"], [["1"]], file=buf, padding=-1)
    assert "padding must be non-negative" in str(exc_info.value)


# covers: R7
def test_echo_table_row_length_mismatch():
    buf = io.StringIO()
    with pytest.raises(ValueError) as exc_short:
        click.echo_table(["A", "B"], [["1"]], file=buf)
    assert "row length must match headers length" in str(exc_short.value)

    with pytest.raises(ValueError) as exc_long:
        click.echo_table(["A", "B"], [["1", "2", "3"]], file=buf)
    assert "row length must match headers length" in str(exc_long.value)
