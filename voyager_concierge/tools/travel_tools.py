"""Custom research tools for querying the synthetic travel catalog.

Every tool follows strict Tool & Interface Design best practices:
- Explicit type annotations for accurate LLM tool-call schema generation.
- Clear Google-style docstrings describing arguments and return structure.
- Graceful validation errors returned as structured dicts (never raw tracebacks).
"""

from __future__ import annotations

from typing import Any

from voyager_concierge.data.mock_catalog import (
    ACTIVITIES_CATALOG,
    FLIGHTS_CATALOG,
    HOTELS_CATALOG,
    SUPPORTED_DESTINATIONS,
    WEATHER_CATALOG,
)

VALID_SEASONS = ("spring", "summer", "autumn", "winter")


def _normalize_destination(destination: str) -> str:
    return destination.strip().lower()


def _unsupported_destination_error(destination: str) -> dict[str, Any]:
    return {
        "status": "error",
        "error_code": "UNSUPPORTED_DESTINATION",
        "message": (
            f"Destination '{destination}' is not in the synthetic catalog. "
            f"Supported destinations: {', '.join(SUPPORTED_DESTINATIONS)}."
        ),
        "supported_destinations": list(SUPPORTED_DESTINATIONS),
    }


def search_flights(
    destination: str,
    origin: str = "MIL",
    max_price_eur: float | None = None,
    direct_only: bool = False,
) -> dict[str, Any]:
    """Search synthetic round-trip flights to a destination.

    Args:
        destination: Target city name (e.g. 'lisbon', 'kyoto', 'reykjavik', 'barcelona').
        origin: 3-letter departure airport/city code (default 'MIL'). If no exact origin
            matches, returns all catalog flights to that destination as fallback options.
        max_price_eur: Optional maximum ticket price in EUR.
        direct_only: When True, return only non-stop (0 stops) flights.

    Returns:
        Dictionary with 'status', 'count', and 'flights' list (or structured error info).
    """
    dest = _normalize_destination(destination)
    if dest not in SUPPORTED_DESTINATIONS:
        return _unsupported_destination_error(destination)

    if max_price_eur is not None and max_price_eur <= 0:
        return {
            "status": "error",
            "error_code": "INVALID_PARAMETER",
            "message": "max_price_eur must be a positive number.",
        }

    origin_norm = origin.strip().upper()
    candidates = [f for f in FLIGHTS_CATALOG if f.destination == dest]
    origin_matches = [f for f in candidates if f.origin == origin_norm]
    if origin_matches:
        candidates = origin_matches

    if direct_only:
        candidates = [f for f in candidates if f.stops == 0]
    if max_price_eur is not None:
        candidates = [f for f in candidates if f.price_eur <= max_price_eur]

    candidates.sort(key=lambda f: f.price_eur)
    return {
        "status": "ok",
        "destination": dest,
        "origin_requested": origin_norm,
        "count": len(candidates),
        "flights": [f.model_dump() for f in candidates],
    }


def search_hotels(
    destination: str,
    nights: int = 3,
    max_nightly_eur: float | None = None,
    style: str | None = None,
) -> dict[str, Any]:
    """Search synthetic hotels for a destination and compute total stay cost.

    Args:
        destination: Target city name ('lisbon', 'kyoto', 'reykjavik', 'barcelona').
        nights: Number of nights for the stay (must be between 1 and 30).
        max_nightly_eur: Optional cap on price per night in EUR.
        style: Optional hotel style filter ('budget', 'boutique', 'business', 'luxury', 'eco').

    Returns:
        Dictionary with 'status', 'count', and 'hotels' (each including total_stay_eur).
    """
    dest = _normalize_destination(destination)
    if dest not in SUPPORTED_DESTINATIONS:
        return _unsupported_destination_error(destination)

    if nights < 1 or nights > 30:
        return {
            "status": "error",
            "error_code": "INVALID_PARAMETER",
            "message": "nights must be between 1 and 30.",
        }

    if max_nightly_eur is not None and max_nightly_eur <= 0:
        return {
            "status": "error",
            "error_code": "INVALID_PARAMETER",
            "message": "max_nightly_eur must be a positive number.",
        }

    candidates = [h for h in HOTELS_CATALOG if h.destination == dest]
    if style:
        style_norm = style.strip().lower()
        filtered = [h for h in candidates if h.style == style_norm]
        if filtered:
            candidates = filtered

    if max_nightly_eur is not None:
        candidates = [h for h in candidates if h.nightly_rate_eur <= max_nightly_eur]

    candidates.sort(key=lambda h: h.nightly_rate_eur)
    results = []
    for hotel in candidates:
        entry = hotel.model_dump()
        entry["nights"] = nights
        entry["total_stay_eur"] = round(hotel.nightly_rate_eur * nights, 2)
        results.append(entry)

    return {
        "status": "ok",
        "destination": dest,
        "nights": nights,
        "count": len(results),
        "hotels": results,
    }


def search_activities(
    destination: str,
    interests: list[str] | None = None,
    dietary_preference: str | None = None,
    max_price_eur: float | None = None,
) -> dict[str, Any]:
    """Search synthetic local activities and dining experiences.

    Args:
        destination: Target city name ('lisbon', 'kyoto', 'reykjavik', 'barcelona').
        interests: Optional list of interest keywords
            (e.g. ['culture', 'food', 'outdoor', 'museum']).
        dietary_preference: Optional dietary tag (e.g. 'vegetarian', 'vegan') used to
            prioritize compatible food experiences.
        max_price_eur: Optional maximum price per activity in EUR.

    Returns:
        Dictionary with 'status', 'count', and ranked 'activities' list.
    """
    dest = _normalize_destination(destination)
    if dest not in SUPPORTED_DESTINATIONS:
        return _unsupported_destination_error(destination)

    candidates = [a for a in ACTIVITIES_CATALOG if a.destination == dest]
    if max_price_eur is not None:
        if max_price_eur < 0:
            return {
                "status": "error",
                "error_code": "INVALID_PARAMETER",
                "message": "max_price_eur cannot be negative.",
            }
        candidates = [a for a in candidates if a.price_eur <= max_price_eur]

    interest_terms = {i.strip().lower() for i in (interests or []) if i.strip()}
    diet_term = dietary_preference.strip().lower() if dietary_preference else None

    def _score(act_dict: dict[str, Any]) -> int:
        score = 0
        tags = {t.lower() for t in act_dict["tags"]}
        if act_dict["category"].lower() in interest_terms:
            score += 3
        score += len(tags & interest_terms) * 2
        if diet_term and diet_term in tags:
            score += 4
        return score

    ranked = sorted(
        (a.model_dump() for a in candidates),
        key=lambda item: (-_score(item), item["price_eur"]),
    )

    return {
        "status": "ok",
        "destination": dest,
        "count": len(ranked),
        "activities": ranked,
    }


def get_weather_forecast(
    destination: str,
    season: str = "spring",
) -> dict[str, Any]:
    """Retrieve synthetic seasonal weather summary and packing advice.

    Args:
        destination: Target city name ('lisbon', 'kyoto', 'reykjavik', 'barcelona').
        season: Season of travel ('spring', 'summer', 'autumn', 'winter').

    Returns:
        Dictionary with temperature averages, rain chance, and packing tips.
    """
    dest = _normalize_destination(destination)
    if dest not in SUPPORTED_DESTINATIONS:
        return _unsupported_destination_error(destination)

    season_norm = season.strip().lower()
    if season_norm not in VALID_SEASONS:
        return {
            "status": "error",
            "error_code": "INVALID_SEASON",
            "message": f"Season must be one of: {', '.join(VALID_SEASONS)}.",
        }

    summary = WEATHER_CATALOG.get((dest, season_norm))
    if summary is None:
        # Fallback to first available season for this destination with a note
        for (d, _s), item in WEATHER_CATALOG.items():
            if d == dest:
                return {
                    "status": "ok",
                    "note": (
                        f"Exact '{season_norm}' record unavailable; returning '{item.season}' "
                        "synthetic baseline."
                    ),
                    "weather": item.model_dump(),
                }

    return {
        "status": "ok",
        "weather": summary.model_dump(),  # type: ignore[union-attr]
    }
