from datetime import date
from decimal import Decimal
import pytest

from src.engine import PricingEngine
from src.factory import DiscountFactory, DiscountRegistry
from src.models import CartItem, Customer, DiscountContext, DiscountStage, Order, Product
from src.strategies import DiscountStrategy


def make_order(
    items=None,
    promo_code=None,
    created_at=date(2026, 11, 28),
    last_purchase_date=None,
    is_first_order=False,
    delivery_cost=Decimal("500.00"),
) -> Order:
    return Order(
        id="ORD-1",
        customer=Customer(id="C-1", last_purchase_date=last_purchase_date, is_first_order=is_first_order),
        items=items if items is not None else [CartItem(Product(1, "Товар", Decimal("1000.00"), "Электроника"), 2)],
        promo_code=promo_code,
        created_at=created_at,
        delivery_cost=delivery_cost,
    )


def test_each_strategy_positive_and_negative():
    # 1. PercentDiscount
    p_strat = DiscountFactory.create("percent", {"type": "percent", "value": 10, "name": "10%"})
    res_pos = PricingEngine([p_strat]).calculate_price(make_order())
    assert res_pos.final_total == Decimal("2300.00")
    assert len(res_pos.applied_discounts) == 1

    res_neg = PricingEngine([p_strat]).calculate_price(make_order(items=[]))
    assert res_neg.final_total == Decimal("500.00")
    assert res_neg.applied_discounts == []

    # 2. FixedDiscount (порог включительно и недобор)
    f_strat = DiscountFactory.create("fixed", {"type": "fixed", "value": 300, "threshold": 2000, "name": "300 от 2000"})
    assert PricingEngine([f_strat]).calculate_price(make_order()).final_total == Decimal("2200.00")
    res_f_neg = PricingEngine([f_strat]).calculate_price(
        make_order(items=[CartItem(Product(1, "Т", Decimal("1999.99"), "А"), 1)])
    )
    assert res_f_neg.applied_discounts == []

    # 3. ThreeForTwoDiscount (несколько товаров одной категории с разными ценами -> бесплатны самые дешёвые)
    t_strat = DiscountFactory.create("threeForTwo", {"type": "threeForTwo", "category": "Книги", "name": "3 по цене 2"})
    items_books = [
        CartItem(Product(1, "Книга дорогая", Decimal("1000.00"), "Книги"), 2),
        CartItem(Product(2, "Книга дешёвая", Decimal("400.00"), "Книги"), 2),
    ]  # Всего 4 книги -> 1 самая дешёвая (400.00) бесплатно
    res_t = PricingEngine([t_strat]).calculate_price(make_order(items=items_books, delivery_cost=Decimal("0")))
    assert res_t.base_total == Decimal("2800.00")
    assert res_t.final_total == Decimal("2400.00")
    assert res_t.applied_discounts[0].amount == Decimal("400.00")

    # Негативный сценарий 3 по цене 2 (меньше 3 штук)
    res_t_neg = PricingEngine([t_strat]).calculate_price(
        make_order(items=[CartItem(Product(1, "Книга", Decimal("1000.00"), "Книги"), 2)])
    )
    assert res_t_neg.applied_discounts == []

    # 4. LoyaltyDiscount (ровно 30 дней подходит, 31 день и будущая дата — нет)
    l_strat = DiscountFactory.create("loyalty", {"type": "loyalty", "percent": 5, "days": 30, "name": "Лояльность"})
    assert PricingEngine([l_strat]).calculate_price(make_order(last_purchase_date=date(2026, 10, 29))).final_total == Decimal("2400.00")
    assert PricingEngine([l_strat]).calculate_price(make_order(last_purchase_date=date(2026, 10, 28))).applied_discounts == []
    assert PricingEngine([l_strat]).calculate_price(make_order(last_purchase_date=date(2026, 12, 1))).applied_discounts == []

    # 5. FreeDeliveryDiscount (строго больше N: при равенстве не применяется)
    d_strat = DiscountFactory.create("freeDelivery", {"type": "freeDelivery", "threshold": 2000, "name": "Бесплатная доставка"})
    assert PricingEngine([d_strat]).calculate_price(make_order()).applied_discounts == []  # сумма ровно 2000
    res_d_pos = PricingEngine([d_strat]).calculate_price(
        make_order(items=[CartItem(Product(1, "Т", Decimal("2000.01"), "А"), 1)])
    )
    assert res_d_pos.final_total == Decimal("2000.01")
    assert res_d_pos.applied_discounts[0].amount == Decimal("500.00")

    # 6. FirstOrderDiscount
    fo_strat = DiscountFactory.create("firstOrder", {"type": "firstOrder", "percent": 10, "name": "Первый заказ"})
    assert PricingEngine([fo_strat]).calculate_price(make_order(is_first_order=True)).final_total == Decimal("2300.00")
    assert PricingEngine([fo_strat]).calculate_price(make_order(is_first_order=False)).applied_discounts == []


def test_three_for_two_before_percent_and_breakdown_order():
    strategies = DiscountFactory.create_many([
        {"type": "percent", "value": 10, "name": "Скидка 10%"},
        {"type": "threeForTwo", "category": "Книги", "name": "3 по цене 2"},
    ])
    order = make_order(
        items=[CartItem(Product(1, "Книга", Decimal("1000.00"), "Книги"), 3)],
        delivery_cost=Decimal("0.00"),
    )
    # 3000 - 1000 (3 по цене 2) = 2000; затем 10% от 2000 = 200 -> итог 1800
    res = PricingEngine(strategies).calculate_price(order)
    assert [d.name for d in res.applied_discounts] == ["3 по цене 2", "Скидка 10%"]
    assert [d.amount for d in res.applied_discounts] == [Decimal("1000.00"), Decimal("200.00")]
    assert res.final_total == Decimal("1800.00")


def test_promo_vs_percent_and_expiration():
    # Промокод выгоднее обычной процентной (15% > 10%)
    strategies = DiscountFactory.create_many([
        {"type": "percent", "value": 10, "name": "Обычная 10%"},
        {"type": "promo", "code": "SALE15", "discountKind": "percent", "value": 15, "expiresAt": "2026-11-28"},
    ])
    res_promo_wins = PricingEngine(strategies).calculate_price(make_order(promo_code="sale15"))
    assert len(res_promo_wins.applied_discounts) == 1
    assert res_promo_wins.applied_discounts[0].name == "Промокод SALE15"
    assert res_promo_wins.final_total == Decimal("2200.00")

    # Равенство выгоды (10% == 10%) -> выбирается промокод
    tie_strategies = DiscountFactory.create_many([
        {"type": "percent", "value": 10, "name": "Обычная 10%"},
        {"type": "promo", "code": "TIE10", "discountKind": "percent", "value": 10},
    ])
    res_tie = PricingEngine(tie_strategies).calculate_price(make_order(promo_code="TIE10"))
    assert res_tie.applied_discounts[0].name == "Промокод TIE10"

    # Просроченный или неизвестный промокод -> применяется обычная процентная
    res_expired = PricingEngine(strategies).calculate_price(
        make_order(promo_code="SALE15", created_at=date(2026, 11, 29))
    )
    assert res_expired.applied_discounts[0].name == "Обычная 10%"

    res_unknown = PricingEngine(strategies).calculate_price(make_order(promo_code="UNKNOWN"))
    assert res_unknown.applied_discounts[0].name == "Обычная 10%"


def test_lower_bound_and_half_to_even_rounding():
    # Большая фиксированная скидка не уводит сумму товаров ниже 0 (доставка не затрагивается)
    big_fixed = DiscountFactory.create("fixed", {"type": "fixed", "value": 99999, "threshold": 0, "name": "Мега-скидка"})
    res_zero = PricingEngine([big_fixed]).calculate_price(make_order(delivery_cost=Decimal("300.00")))
    assert res_zero.applied_discounts[0].amount == Decimal("2000.00")
    assert res_zero.final_total == Decimal("300.00")

    # Банковское округление round half to even:
    # 10% от 10.05 = 1.005 -> округляется до чётного 1.00
    # 10% от 10.15 = 1.015 -> округляется до чётного 1.02
    pct10 = DiscountFactory.create("percent", {"type": "percent", "value": 10, "name": "10%"})
    r1 = PricingEngine([pct10]).calculate_price(
        make_order(items=[CartItem(Product(1, "Т1", Decimal("10.05"), "А"), 1)], delivery_cost=Decimal("0"))
    )
    assert r1.applied_discounts[0].amount == Decimal("1.00")

    r2 = PricingEngine([pct10]).calculate_price(
        make_order(items=[CartItem(Product(1, "Т2", Decimal("10.15"), "А"), 1)], delivery_cost=Decimal("0"))
    )
    assert r2.applied_discounts[0].amount == Decimal("1.02")


def test_all_compatible_discounts_and_custom_extension():
    # Регистрация новой пользовательской стратегии в Singleton-реестре
    class VipFlatBonus(DiscountStrategy):
        def apply(self, context: DiscountContext) -> None:
            context.apply_items_discount(self.name, Decimal("50.00"), "VIP-бонус")

    DiscountRegistry().register("vipBonus", lambda cfg: VipFlatBonus(cfg["name"], DiscountStage.FIXED))

    strategies = DiscountFactory.create_many([
        {"type": "threeForTwo", "category": "Книги", "name": "3 по цене 2"},
        {"type": "promo", "code": "HOT10", "discountKind": "percent", "value": 10},
        {"type": "loyalty", "percent": 5, "days": 30, "name": "Лояльность"},
        {"type": "firstOrder", "percent": 10, "name": "Первый заказ"},
        {"type": "fixed", "value": 200, "threshold": 1000, "name": "200 от 1000"},
        {"type": "vipBonus", "name": "VIP-бонус"},
        {"type": "freeDelivery", "threshold": 1000, "name": "Бесплатная доставка"},
    ])
    order = make_order(
        items=[CartItem(Product(1, "Книга", Decimal("1000.00"), "Книги"), 3)],
        promo_code="HOT10",
        last_purchase_date=date(2026, 11, 20),
        is_first_order=True,
        delivery_cost=Decimal("350.00"),
    )
    res = PricingEngine(strategies).calculate_price(order)
    assert len(res.applied_discounts) == 7
    assert res.final_total > Decimal("0")


def test_validation_and_factory_errors():
    with pytest.raises(ValueError):
        DiscountFactory.create("nonExistentType", {})
    with pytest.raises(ValueError):
        DiscountFactory.create("percent", {})  # отсутствует обязательное поле value
    with pytest.raises(ValueError):
        Product(1, "Отрицательный", Decimal("-1"), "А")
    with pytest.raises(ValueError):
        CartItem(Product(1, "Товар", Decimal("10"), "А"), 0)
