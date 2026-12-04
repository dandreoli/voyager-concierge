"""Pydantic data models for Voyager Concierge tools and structured outputs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class FlightOption(BaseModel):
    """Synthetic flight option between an origin and destination."""

    flight_id: str
    airline: str
    origin: str
    destination: str
    duration_hours: float
    stops: int
    price_eur: float
    cabin_class: Literal["economy", "premium_economy", "business"] = "economy"


class HotelOption(BaseModel):
    """Synthetic accommodation option."""

    hotel_id: str
    name: str
    destination: str
    style: Literal["budget", "boutique", "business", "luxury", "eco"]
    nightly_rate_eur: float
    rating: float = Field(ge=1.0, le=5.0)
    neighborhood: str
    highlights: list[str] = Field(default_factory=list)


class ActivityOption(BaseModel):
    """Synthetic local activity or dining experience."""

    activity_id: str
    name: str
    destination: str
    category: Literal["culture", "food", "outdoor", "museum", "wellness", "nightlife"]
    duration_hours: float
    price_eur: float
    tags: list[str] = Field(default_factory=list)


class WeatherSummary(BaseModel):
    """Synthetic seasonal weather overview."""

    destination: str
    season: Literal["spring", "summer", "autumn", "winter"]
    avg_high_c: int
    avg_low_c: int
    rain_chance_pct: int
    packing_tips: list[str]


class BudgetBreakdown(BaseModel):
    """Deterministic trip budget calculation."""

    flight_eur: float
    hotel_total_eur: float
    food_total_eur: float
    activities_total_eur: float
    total_eur: float
    target_budget_eur: float
    within_budget: bool
    delta_eur: float = Field(
        description="Positive means under budget (savings); negative means over budget."
    )


class BudgetReview(BaseModel):
    """Structured review output produced by the Budget & Preference Critic."""

    approved: bool
    within_budget: bool
    preferences_satisfied: bool
    issues: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
