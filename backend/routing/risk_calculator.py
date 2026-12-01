"""
Weather + load risk rules.

This module has NO Django or network code, so every rule can be unit-tested
quickly and reused anywhere (views, services, tests).

Risk levels are ordered numbers so that "highest risk" is simply max():
    LOW=1  MODERATE=2  HIGH=3  SEVERE=4  NO_TRAVEL=5
"""
from enum import IntEnum


class Risk(IntEnum):
    LOW = 1
    MODERATE = 2
    HIGH = 3
    SEVERE = 4
    NO_TRAVEL = 5


RISK_LABELS = {
    Risk.LOW: "Low",
    Risk.MODERATE: "Moderate",
    Risk.HIGH: "High",
    Risk.SEVERE: "Severe",
    Risk.NO_TRAVEL: "No Travel",
}

# Numeric weights used for the distance-weighted average risk score.
RISK_WEIGHTS = {risk: int(risk) for risk in Risk}


def risk_label(level):
    """Human readable label. `None` means the forecast was unavailable."""
    return "Unknown" if level is None else RISK_LABELS[Risk(level)]


# --------------------------------------------------------------------------
# Single-variable classifiers. Boundaries follow the project specification
# exactly and never overlap (each value falls into exactly one class).
# --------------------------------------------------------------------------
def classify_wind(mph):
    """Wind speed in mph. 25 -> Moderate, 35 -> High, 45 -> Severe, 55 -> No Travel."""
    if mph < 25:
        return Risk.LOW
    if mph < 35:
        return Risk.MODERATE
    if mph < 45:
        return Risk.HIGH
    if mph < 55:
        return Risk.SEVERE
    return Risk.NO_TRAVEL


def classify_rain(inches_per_hour):
    """Rain in inches/hour. Upper bounds are inclusive: 0.25 -> Moderate, 1.00 -> Severe."""
    if inches_per_hour < 0.10:
        return Risk.LOW
    if inches_per_hour <= 0.25:
        return Risk.MODERATE
    if inches_per_hour <= 0.50:
        return Risk.HIGH
    if inches_per_hour <= 1.00:
        return Risk.SEVERE
    return Risk.NO_TRAVEL


def classify_snow(inches_per_hour):
    """Snow in inches/hour. Upper bounds are inclusive: 1.0 -> Moderate, 3.0 -> Severe."""
    if inches_per_hour < 0.5:
        return Risk.LOW
    if inches_per_hour <= 1.0:
        return Risk.MODERATE
    if inches_per_hour <= 2.0:
        return Risk.HIGH
    if inches_per_hour <= 3.0:
        return Risk.SEVERE
    return Risk.NO_TRAVEL


def apply_load_rules(wind_mph, load_lb, base_level):
    """
    Heavier trucks are more sensitive to wind. Returns (level, rule_text).

    - wind >= 55 mph                      -> No Travel for every load
    - 45 <= wind < 55 and load > 30,000   -> No Travel
    - 35 <= wind < 45 and load > 40,000   -> Severe

    The result is never lower than `base_level` (highest risk wins).
    `rule_text` is None when no load rule raised the risk.
    """
    rule_level, rule_text = None, None
    if wind_mph >= 55:
        rule_level, rule_text = Risk.NO_TRAVEL, "Wind of 55 mph or more is No Travel for every load."
    elif wind_mph >= 45 and load_lb > 30000:
        rule_level = Risk.NO_TRAVEL
        rule_text = f"Wind of 45-54 mph with a load over 30,000 lb ({load_lb:,.0f} lb) is No Travel."
    elif wind_mph >= 35 and load_lb > 40000:
        rule_level = Risk.SEVERE
        rule_text = f"Wind of 35-44 mph with a load over 40,000 lb ({load_lb:,.0f} lb) is Severe."

    if rule_level is not None and rule_level > base_level:
        return rule_level, rule_text
    return base_level, None


def classify_checkpoint(wind_mph, rain_in_hr, snow_in_hr, load_lb):
    """
    Classify one checkpoint. If ANY of the three forecast values is missing the
    checkpoint is 'unknown' (level None) - we never treat missing data as Low.
    """
    if wind_mph is None or rain_in_hr is None or snow_in_hr is None:
        return {
            "level": None,
            "label": "Unknown",
            "wind_level": None,
            "rain_level": None,
            "snow_level": None,
            "load_rule_applied": False,
            "explanation": "Forecast unavailable for this time and place, so risk cannot be assessed.",
        }

    wind_level = classify_wind(wind_mph)
    rain_level = classify_rain(rain_in_hr)
    snow_level = classify_snow(snow_in_hr)
    weather_level = max(wind_level, rain_level, snow_level)
    final_level, rule_text = apply_load_rules(wind_mph, load_lb, weather_level)

    explanation = (
        f"Wind {wind_mph:.1f} mph = {risk_label(wind_level)}; "
        f"rain {rain_in_hr:.2f} in/h = {risk_label(rain_level)}; "
        f"snow {snow_in_hr:.2f} in/h = {risk_label(snow_level)}. "
        f"Highest weather risk: {risk_label(weather_level)}."
    )
    if rule_text:
        explanation += f" Load rule: {rule_text}"

    return {
        "level": int(final_level),
        "label": risk_label(final_level),
        "wind_level": int(wind_level),
        "rain_level": int(rain_level),
        "snow_level": int(snow_level),
        "load_rule_applied": rule_text is not None,
        "explanation": explanation,
    }


# --------------------------------------------------------------------------
# Route-level calculations
# --------------------------------------------------------------------------
def segment_lengths(distances, total):
    """
    Split the route into one segment per checkpoint WITHOUT overlaps.

    Each checkpoint "owns" the stretch of road halfway to its neighbours:
        [ (prev + this) / 2 ,  (this + next) / 2 ]
    The first segment starts at 0 and the last ends at `total`, so the
    segment lengths always add up to exactly the route distance.
    Returns a list of (start, end) tuples in miles.
    """
    segments = []
    for i, d in enumerate(distances):
        start = 0.0 if i == 0 else (distances[i - 1] + d) / 2
        end = total if i == len(distances) - 1 else (d + distances[i + 1]) / 2
        segments.append((start, end))
    return segments


def summarize_route(levels, segments, total_miles):
    """
    Build the route risk summary.

    levels   : risk level (1-5) per checkpoint, or None if forecast missing
    segments : (start, end) miles per checkpoint from segment_lengths()
    """
    miles = {risk: 0.0 for risk in Risk}
    unknown_miles = 0.0
    weighted_total = 0.0
    known_miles = 0.0

    for level, (start, end) in zip(levels, segments):
        length = max(end - start, 0.0)
        if level is None:
            unknown_miles += length
            continue
        miles[Risk(level)] += length
        known_miles += length
        weighted_total += RISK_WEIGHTS[Risk(level)] * length

    # Distance-weighted average over the stretches where we HAVE a forecast.
    average = round(weighted_total / known_miles, 3) if known_miles > 0 else None
    worst = max((risk for risk in Risk if miles[risk] > 0), default=None)

    return {
        "low_miles": round(miles[Risk.LOW], 2),
        "moderate_miles": round(miles[Risk.MODERATE], 2),
        "high_miles": round(miles[Risk.HIGH], 2),
        "severe_miles": round(miles[Risk.SEVERE], 2),
        "no_travel_miles": round(miles[Risk.NO_TRAVEL], 2),
        "unknown_miles": round(unknown_miles, 2),
        "known_miles": round(known_miles, 2),
        "unknown_pct": round(100 * unknown_miles / total_miles, 1) if total_miles > 0 else 0.0,
        "average_risk_score": average,
        "overall_risk": risk_label(worst) if worst is not None else "Unknown",
        "has_no_travel": miles[Risk.NO_TRAVEL] > 0,
    }
