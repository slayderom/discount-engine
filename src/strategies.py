from abc import ABC, abstractmethod
from datetime import date
from decimal import Decimal
from typing import Callable, List, Optional

from src.models import DiscountContext, DiscountStage, round_money


class DiscountStrategy(ABC):
    """Общий контракт для всех стратегий скидок."""

    def __init__(self, name: str, stage: DiscountStage):
        self._name = name
        self._stage = stage

    @property
    def name(self) -> str:
        return self._name

    @property
    def stage(self) -> DiscountStage:
        return self._stage

    @property
    def conflict_group(self) -> Optional[str]:
        return None

    def preview_items_discount(self, context: DiscountContext) -> Decimal:
        """Предрасчёт выгоды на текущей сумме товаров (нужен для выбора лучшей скидки)."""
        return Decimal("0.00")

    @abstractmethod
    def apply(self, context: DiscountContext) -> None:
        """Применяет скидку к контексту расчёта."""


# 1. Процентная скидка
class PercentDiscount(DiscountStrategy):
    @property
    def conflict_group(self) -> Optional[str]:
        return "promo_vs_percent"
    def __init__(self, name: str, value: Decimal):
        if value < Decimal("0"):
            raise ValueError("Процент скидки не может быть отрицательным.")
        super().__init__(name, DiscountStage.PERCENTAGE)
        self.value = value

    def preview_items_discount(self, context: DiscountContext) -> Decimal:
        if context.current_items_total <= Decimal("0") or self.value <= Decimal("0"):
            return Decimal("0.00")
        return min(round_money(context.current_items_total * self.value / Decimal("100")), context.current_items_total)

    def apply(self, context: DiscountContext) -> None:
        amount = self.preview_items_discount(context)
        context.apply_items_discount(self.name, amount, f"Скидка {self.value}% на товары")


# 2. Фиксированная скидка от порога
class FixedDiscount(DiscountStrategy):
    def __init__(self, name: str, value: Decimal, threshold: Decimal):
        if value < Decimal("0") or threshold < Decimal("0"):
            raise ValueError("Значения фиксированной скидки и порога должны быть >= 0.")
        super().__init__(name, DiscountStage.FIXED)
        self.value = value
        self.threshold = threshold

    def apply(self, context: DiscountContext) -> None:
        if context.current_items_total >= self.threshold and self.value > Decimal("0"):
            context.apply_items_discount(
                self.name,
                self.value,
                f"Фиксированная скидка {self.value} руб. при сумме товаров от {self.threshold} руб.",
            )


# 3. «3 по цене 2» в выбранной категории
class ThreeForTwoDiscount(DiscountStrategy):
    def __init__(self, name: str, category: str):
        super().__init__(name, DiscountStage.QUANTITY)
        self.category = category

    def apply(self, context: DiscountContext) -> None:
        unit_prices: List[Decimal] = []
        for item in context.order.items:
            if item.product.category == self.category:
                unit_prices.extend([item.product.base_price] * item.quantity)

        total_qty = len(unit_prices)
        free_count = total_qty // 3
        if free_count <= 0:
            return

        # Самые дешёвые единицы в каждой полной тройке становятся бесплатными
        unit_prices.sort()
        discount_amount = sum(unit_prices[:free_count], Decimal("0.00"))
        context.apply_items_discount(
            self.name,
            discount_amount,
            f"Категория {self.category}: {total_qty} единиц, {free_count} бесплатно",
        )


# 4. Промокод (процентный или фиксированный, со сроком действия и флагом активности)
class PromoCodeDiscount(DiscountStrategy):
    @property
    def conflict_group(self) -> Optional[str]:
        return "promo_vs_percent" if self.discount_kind == "percent" else None
    def __init__(
        self,
        name: str,
        code: str,
        discount_kind: str,  # "percent" или "fixed"
        value: Decimal,
        expires_at: Optional[date] = None,
        is_active: bool = True,
    ):
        if value < Decimal("0"):
            raise ValueError("Размер промокода не может быть отрицательным.")
        if discount_kind not in ("percent", "fixed"):
            raise ValueError("discount_kind промокода должен быть 'percent' или 'fixed'.")

        stage = DiscountStage.PERCENTAGE if discount_kind == "percent" else DiscountStage.FIXED
        super().__init__(name, stage)
        self.code = code.strip().upper()
        self.discount_kind = discount_kind
        self.value = value
        self.expires_at = expires_at
        self.is_active = is_active

    def is_applicable(self, context: DiscountContext) -> bool:
        if not self.is_active or context.applied_promo_code is not None:
            return False
        raw_code = context.order.promo_code
        if not raw_code or raw_code.strip().upper() != self.code:
            return False
        if self.expires_at is not None and context.order.created_at > self.expires_at:
            return False
        return True

    def preview_items_discount(self, context: DiscountContext) -> Decimal:
        if not self.is_applicable(context) or context.current_items_total <= Decimal("0"):
            return Decimal("0.00")
        if self.discount_kind == "percent":
            raw = context.current_items_total * self.value / Decimal("100")
        else:
            raw = self.value
        return min(round_money(raw), context.current_items_total)

    def apply(self, context: DiscountContext) -> None:
        if not self.is_applicable(context):
            return
        amount = self.preview_items_discount(context)
        context.apply_items_discount(
            self.name,
            amount,
            f"Применён промокод {self.code}",
            promo_code=self.code,
        )


# 5. Лояльность (5% если покупка была <= 30 дней назад включительно)
class LoyaltyDiscount(DiscountStrategy):
    def __init__(self, name: str, percent: Decimal = Decimal("5"), days: int = 30):
        if percent < Decimal("0") or days < 0:
            raise ValueError("Процент и дни лояльности должны быть >= 0.")
        super().__init__(name, DiscountStage.PERCENTAGE)
        self.percent = percent
        self.days = days

    def apply(self, context: DiscountContext) -> None:
        last_date = context.order.customer.last_purchase_date
        if last_date is None:
            return
        delta_days = (context.order.created_at - last_date).days
        # Граница 0..30 дней включительно; будущая дата (delta_days < 0) некорректна и скидку не даёт
        if 0 <= delta_days <= self.days and context.current_items_total > Decimal("0"):
            raw = context.current_items_total * self.percent / Decimal("100")
            context.apply_items_discount(
                self.name,
                raw,
                f"Последняя покупка была {delta_days} дней назад",
            )


# 6. Бесплатная доставка (если текущая сумма товаров строго больше N)
class FreeDeliveryDiscount(DiscountStrategy):
    def __init__(self, name: str, threshold: Decimal):
        if threshold < Decimal("0"):
            raise ValueError("Порог бесплатной доставки должен быть >= 0.")
        super().__init__(name, DiscountStage.DELIVERY)
        self.threshold = threshold

    def apply(self, context: DiscountContext) -> None:
        if context.current_items_total > self.threshold:
            context.apply_free_delivery(
                self.name,
                f"Бесплатная доставка при сумме товаров свыше {self.threshold} руб.",
            )


# 7. Первый заказ (10% если customer.is_first_order == True)
class FirstOrderDiscount(DiscountStrategy):
    def __init__(self, name: str, percent: Decimal = Decimal("10")):
        if percent < Decimal("0"):
            raise ValueError("Процент скидки первого заказа должен быть >= 0.")
        super().__init__(name, DiscountStage.PERCENTAGE)
        self.percent = percent

    def apply(self, context: DiscountContext) -> None:
        if context.order.customer.is_first_order and context.current_items_total > Decimal("0"):
            raw = context.current_items_total * self.percent / Decimal("100")
            context.apply_items_discount(
                self.name,
                raw,
                f"Скидка {self.percent}% на первый заказ",
            )


# Бонус: Декоратор для логирования вызова стратегии без изменения её класса
class LoggingDiscountDecorator(DiscountStrategy):
    def __init__(self, wrapped: DiscountStrategy, logger: Callable[[str], None] = print):
        super().__init__(wrapped.name, wrapped.stage)
        self._wrapped = wrapped
        self._logger = logger

    @property
    def conflict_group(self) -> Optional[str]:
        return self._wrapped.conflict_group

    def preview_items_discount(self, context: DiscountContext) -> Decimal:
        return self._wrapped.preview_items_discount(context)

    def apply(self, context: DiscountContext) -> None:
        before = len(context.applied_discounts)
        self._wrapped.apply(context)
        after = len(context.applied_discounts)
        status = "применена" if after > before else "не применилась"
        self._logger(f"[DiscountLog] Стратегия '{self._wrapped.name}': {status}")
