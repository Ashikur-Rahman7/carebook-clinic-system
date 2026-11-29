from abc import ABC, abstractmethod


# --- 1. CREATIONAL PATTERN: Factory Method ---
class Visit(ABC):
    @property
    @abstractmethod
    def visit_type(self) -> str:
        pass

    @property
    @abstractmethod
    def base_fee(self) -> float:
        pass


class StandardVisit(Visit):
    visit_type = "Standard"
    base_fee = 500.0


class FollowUpVisit(Visit):
    visit_type = "FollowUp"
    base_fee = 300.0


class EmergencyVisit(Visit):
    visit_type = "Emergency"
    base_fee = 1000.0


class VisitFactory:
    """Factory Method creating Visit objects by type."""

    _types = {
        "standard": StandardVisit,
        "followup": FollowUpVisit,
        "emergency": EmergencyVisit,
    }

    @classmethod
    def create_visit(cls, visit_type: str) -> Visit:
        key = (visit_type or "").strip().lower()
        visit_cls = cls._types.get(key)
        if visit_cls is None:
            raise ValueError(f"Unknown visit type: {visit_type}")
        return visit_cls()


# --- 2. BEHAVIORAL PATTERN: Strategy ---
class DiscountStrategy(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    def apply(self, amount: float) -> float:
        pass


class NoDiscount(DiscountStrategy):
    name = "None"

    def apply(self, amount: float) -> float:
        return round(amount, 2)


class StudentDiscount(DiscountStrategy):
    name = "Student"

    def apply(self, amount: float) -> float:
        return round(amount * 0.80, 2)  # 20% off


class SeniorDiscount(DiscountStrategy):
    name = "Senior"

    def apply(self, amount: float) -> float:
        return round(amount * 0.70, 2)  # 30% off


def get_discount_strategy(discount_type: str) -> DiscountStrategy:
    strategies = {
        "none": NoDiscount(),
        "student": StudentDiscount(),
        "senior": SeniorDiscount(),
    }
    key = (discount_type or "none").strip().lower()
    if key not in strategies:
        raise ValueError(f"Unknown discount type: {discount_type}")
    return strategies[key]
