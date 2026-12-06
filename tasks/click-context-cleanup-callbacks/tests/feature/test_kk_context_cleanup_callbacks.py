import pytest
import click


# covers: R1, R5
def test_call_on_close_signature_and_default(runner):
    order = []
    with click.Context(click.Command("app")) as ctx:
        res1 = ctx.call_on_close(lambda: order.append("a"))
        res2 = ctx.call_on_close(lambda: order.append("b"), priority=0)
        assert res1 is not None
        assert res2 is not None

    assert order == ["b", "a"]


# covers: R2, R4
def test_priority_ordering(runner):
    order = []
    with click.Context(click.Command("app")) as ctx:
        ctx.call_on_close(lambda: order.append("zero"), priority=0)
        ctx.call_on_close(lambda: order.append("neg"), priority=-5)
        ctx.call_on_close(lambda: order.append("pos"), priority=10)
        ctx.call_on_close(lambda: order.append("float"), priority=1.5)

    assert order == ["pos", "float", "zero", "neg"]


# covers: R3
def test_equal_priority_lifo(runner):
    order = []
    with click.Context(click.Command("app")) as ctx:
        ctx.call_on_close(lambda: order.append("first"), priority=5)
        ctx.call_on_close(lambda: order.append("second"), priority=5)
        ctx.call_on_close(lambda: order.append("third"), priority=5)

    assert order == ["third", "second", "first"]


# covers: R6
def test_exception_propagation_and_cleanup_continuation(runner):
    order = []
    ctx = click.Context(click.Command("app"))
    ctx.call_on_close(lambda: order.append("after"), priority=1)
    ctx.call_on_close(lambda: (_ for _ in ()).throw(ValueError("boom")), priority=2)
    ctx.call_on_close(lambda: order.append("before"), priority=3)

    with pytest.raises(ValueError, match="boom"):
        ctx.close()

    assert order == ["before", "after"]
