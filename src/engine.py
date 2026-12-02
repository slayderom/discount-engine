from decimal import Decimal
from typing import List, Optional

from src.models import DiscountContext, DiscountStage, Order, PricingResult, round_money
from src.strategies import DiscountStrategy


class PricingEngine:
    """Движок расчёта стоимости заказа. Работает только с абстракцией DiscountStrategy."""

    def __init__(self, strategies: List[DiscountStrategy]):
        self._strategies = list(strategies)

    def calculate_price(self, order: Order) -> PricingResult:
        context = DiscountContext(order)
        base_total = round_money(context.base_items_total + context.current_delivery_cost)

        for stage in (DiscountStage.QUANTITY, DiscountStage.PERCENTAGE, DiscountStage.FIXED, DiscountStage.DELIVERY):
            self._apply_stage(context, stage)

        final_total = round_money(context.current_items_total + context.current_delivery_cost)
        return PricingResult(
            base_total=base_total,
            applied_discounts=context.applied_discounts,
            final_total=final_total,
        )

    def _apply_stage(self, context: DiscountContext, stage: DiscountStage) -> None:
        stage_strategies = [s for s in self._strategies if s.stage == stage]
        grouped = [s for s in stage_strategies if s.conflict_group == "promo_vs_percent"]

        winner: Optional[DiscountStrategy] = None
        best_gain = Decimal("0.00")
        for s in grouped:
            gain = s.preview_items_discount(context)
            # При равенстве выгоды более поздняя в паре или промокод (с промокодом >=) выигрывает
            if gain > best_gain or (gain == best_gain and gain > Decimal("0") and s.name.startswith("Промокод")):
                winner = s
                best_gain = gain

        for s in stage_strategies:
            if s.conflict_group == "promo_vs_percent":
                if s is winner:
                    s.apply(context)
            else:
                s.apply(context)
