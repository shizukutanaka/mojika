import pytest

from moji.pricing import cloud_equivalent_cost, format_cost_usd_jpy


def test_cloud_equivalent_rev_benchmark():
    cost = cloud_equivalent_cost(120)
    assert cost["minutes"] == 2.0
    assert cost["usd"] == pytest.approx(0.50)
    assert cost["jpy"] == pytest.approx(75.0)
    assert format_cost_usd_jpy(cost) == "$0.50 / ¥75"


def test_cloud_equivalent_fractional_minute():
    cost = cloud_equivalent_cost(30, rate_usd_per_minute=0.25, usd_jpy_rate=150)
    assert cost["usd"] == pytest.approx(0.125)
    assert cost["jpy"] == pytest.approx(18.75)


@pytest.mark.parametrize("duration", [-1, float("nan"), float("inf")])
def test_cloud_equivalent_rejects_invalid_duration(duration):
    with pytest.raises(ValueError):
        cloud_equivalent_cost(duration)
