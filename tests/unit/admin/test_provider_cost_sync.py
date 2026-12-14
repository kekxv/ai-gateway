from decimal import Decimal

from ai_gateway.admin.provider_pricing import _quantize_multiplier, _selected_group_ratio


def test_selected_free_group_produces_zero_cost_multiplier() -> None:
    ratio = _selected_group_ratio({"charity": Decimal("0")}, "charity")

    assert ratio == Decimal("0")
    assert _quantize_multiplier(ratio) == Decimal("0.00")
