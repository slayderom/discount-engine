from datetime import date
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional

from src.strategies import (
    DiscountStrategy,
    FirstOrderDiscount,
    FixedDiscount,
    FreeDeliveryDiscount,
    LoyaltyDiscount,
    PercentDiscount,
    PromoCodeDiscount,
    ThreeForTwoDiscount,
)

CreatorFn = Callable[[Dict[str, Any]], DiscountStrategy]


class DiscountRegistry:
    """Singleton-реестр фабричных создателей стратегий (не хранит состояние заказов)."""

    _instance: Optional["DiscountRegistry"] = None

    def __new__(cls) -> "DiscountRegistry":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._creators: Dict[str, CreatorFn] = {}
            cls._instance._register_defaults()
        return cls._instance

    def register(self, discount_type: str, creator: CreatorFn) -> None:
        self._creators[discount_type] = creator

    def get_creator(self, discount_type: str) -> CreatorFn:
        if discount_type not in self._creators:
            raise ValueError(f"Неизвестный тип скидки в конфигурации: '{discount_type}'.")
        return self._creators[discount_type]

    def _register_defaults(self) -> None:
        self.register(
            "percent",
            lambda cfg: PercentDiscount(
                name=cfg.get("name", f"Скидка {cfg['value']}%"),
                value=Decimal(str(cfg["value"])),
            ),
        )
        self.register(
            "fixed",
            lambda cfg: FixedDiscount(
                name=cfg.get("name", f"Скидка {cfg['value']} руб."),
                value=Decimal(str(cfg["value"])),
                threshold=Decimal(str(cfg.get("threshold", 0))),
            ),
        )
        self.register(
            "threeForTwo",
            lambda cfg: ThreeForTwoDiscount(
                name=cfg.get("name", "3 по цене 2"),
                category=cfg["category"],
            ),
        )
        self.register(
            "loyalty",
            lambda cfg: LoyaltyDiscount(
                name=cfg.get("name", "Лояльность"),
                percent=Decimal(str(cfg.get("percent", 5))),
                days=int(cfg.get("days", 30)),
            ),
        )
        self.register(
            "freeDelivery",
            lambda cfg: FreeDeliveryDiscount(
                name=cfg.get("name", "Бесплатная доставка"),
                threshold=Decimal(str(cfg["threshold"])),
            ),
        )
        self.register(
            "firstOrder",
            lambda cfg: FirstOrderDiscount(
                name=cfg.get("name", "Первый заказ"),
                percent=Decimal(str(cfg.get("percent", 10))),
            ),
        )
        self.register(
            "promo",
            lambda cfg: PromoCodeDiscount(
                name=cfg.get("name", f"Промокод {cfg['code']}"),
                code=cfg["code"],
                discount_kind=cfg["discountKind"],
                value=Decimal(str(cfg["value"])),
                expires_at=date.fromisoformat(cfg["expiresAt"]) if cfg.get("expiresAt") else None,
                is_active=bool(cfg.get("isActive", True)),
            ),
        )


class DiscountFactory:
    """Фабрика создания стратегий скидок из внешней конфигурации."""

    @staticmethod
    def create(discount_type: str, config: Dict[str, Any]) -> DiscountStrategy:
        if not isinstance(config, dict) or not discount_type:
            raise ValueError("Некорректный формат конфигурации скидки.")
        creator = DiscountRegistry().get_creator(discount_type)
        try:
            return creator(config)
        except KeyError as exc:
            raise ValueError(f"Отсутствует обязательное поле конфигурации {exc} для типа '{discount_type}'.") from exc

    @classmethod
    def create_many(cls, configs: List[Dict[str, Any]]) -> List[DiscountStrategy]:
        return [cls.create(cfg.get("type", ""), cfg) for cfg in configs]
