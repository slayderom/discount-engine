from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from enum import Enum
from typing import List, Optional


class DiscountStage(int, Enum):
    """Стадии применения скидок (определяют строгий порядок расчёта)."""
    QUANTITY = 1        # 1. «3 по цене 2»
    PERCENTAGE = 2      # 2. Процентные (победитель пары промокод/процент, лояльность, первый заказ)
    FIXED = 3           # 3. Фиксированные скидки и фиксированный промокод
    DELIVERY = 4        # 4. Бесплатная доставка


def round_money(value: Decimal) -> Decimal:
    """Банковское округление до копеек (round half to even)."""
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


@dataclass(frozen=True)
class Product:
    id: str | int
    name: str
    base_price: Decimal
    category: str

    def __post_init__(self):
        if self.base_price < Decimal("0"):
            raise ValueError("basePrice не может быть отрицательным.")


@dataclass(frozen=True)
class CartItem:
    product: Product
    quantity: int

    def __post_init__(self):
        if self.quantity <= 0:
            raise ValueError("quantity должен быть больше 0.")


@dataclass(frozen=True)
class Customer:
    id: str
    last_purchase_date: Optional[date]
    is_first_order: bool


@dataclass(frozen=True)
class Order:
    id: str
    customer: Customer
    items: List[CartItem]
    promo_code: Optional[str]
    created_at: date
    delivery_cost: Decimal

    def __post_init__(self):
        if self.delivery_cost < Decimal("0"):
            raise ValueError("deliveryCost не может быть отрицательным.")


@dataclass(frozen=True)
class AppliedDiscount:
    name: str
    amount: Decimal
    reason: str


@dataclass(frozen=True)
class PricingResult:
    base_total: Decimal
    applied_discounts: List[AppliedDiscount]
    final_total: Decimal


class DiscountContext:
    """Единственный изменяемый объект одного расчёта заказа."""

    def __init__(self, order: Order):
        self.order: Order = order
        items_sum = sum((item.product.base_price * item.quantity for item in order.items), Decimal("0.00"))
        self.base_items_total: Decimal = round_money(items_sum)
        self.current_items_total: Decimal = self.base_items_total
        self.current_delivery_cost: Decimal = round_money(order.delivery_cost)
        self.applied_discounts: List[AppliedDiscount] = []
        self.applied_promo_code: Optional[str] = None

    def apply_items_discount(self, name: str, raw_amount: Decimal, reason: str, promo_code: Optional[str] = None) -> None:
        """Уменьшает сумму товаров с защитой от ухода ниже 0 и добавляет запись в breakdown."""
        if raw_amount <= Decimal("0") or self.current_items_total <= Decimal("0"):
            return
        actual_amount = min(round_money(raw_amount), self.current_items_total)
        if actual_amount <= Decimal("0"):
            return
        self.current_items_total = round_money(self.current_items_total - actual_amount)
        self.applied_discounts.append(AppliedDiscount(name=name, amount=actual_amount, reason=reason))
        if promo_code:
            self.applied_promo_code = promo_code

    def apply_free_delivery(self, name: str, reason: str) -> None:
        """Обнуляет доставку и записывает прежнюю стоимость в breakdown."""
        if self.current_delivery_cost <= Decimal("0"):
            return
        saved = self.current_delivery_cost
        self.current_delivery_cost = Decimal("0.00")
        self.applied_discounts.append(AppliedDiscount(name=name, amount=saved, reason=reason))
