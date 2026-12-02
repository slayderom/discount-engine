import json
from datetime import date
from decimal import Decimal

from src.engine import PricingEngine
from src.factory import DiscountFactory
from src.models import CartItem, Customer, Order, Product
from src.strategies import LoggingDiscountDecorator

if __name__ == "__main__":
    config = [
        {"type": "threeForTwo", "category": "Книги", "name": "3 по цене 2"},
        {"type": "percent", "value": 10, "name": "Осенняя распродажа"},
        {"type": "promo", "code": "VIP15", "discountKind": "percent", "value": 15, "expiresAt": "2026-12-31"},
        {"type": "loyalty", "percent": 5, "days": 30, "name": "Лояльность"},
        {"type": "fixed", "value": 300, "threshold": 2500, "name": "300 рублей от 2500"},
        {"type": "freeDelivery", "threshold": 3000, "name": "Бесплатная доставка"},
    ]

    strategies = [LoggingDiscountDecorator(s) for s in DiscountFactory.create_many(config)]
    engine = PricingEngine(strategies)

    order = Order(
        id="ORD-1001",
        customer=Customer(id="CUST-1", last_purchase_date=date(2026, 11, 16), is_first_order=False),
        items=[
            CartItem(Product(1, "Книга по Python", Decimal("1500.00"), "Книги"), quantity=2),
            CartItem(Product(2, "Книга по ООП", Decimal("1000.00"), "Книги"), quantity=1),
        ],
        promo_code="vip15",
        created_at=date(2026, 11, 28),
        delivery_cost=Decimal("400.00"),
    )

    result = engine.calculate_price(order)
    output = {
        "baseTotal": f"{result.base_total:.2f}",
        "appliedDiscounts": [
            {"name": d.name, "amount": f"{d.amount:.2f}", "reason": d.reason} for d in result.applied_discounts
        ],
        "finalTotal": f"{result.final_total:.2f}",
    }
    print("\nРезультат расчёта:")
    print(json.dumps(output, ensure_ascii=False, indent=2))
