"""
Route recommendation engine (deterministic, no Django or network code).

Rules, applied in this exact order:
  0. SAFETY EXCLUSION: a route with any No Travel segment is never recommended
     over a route without one. Routes with no forecast data at all cannot be
     assessed, so they are not recommended either.
  1. Fewest Severe miles
  2. Fewest High-risk miles
  3. Lowest average risk score
  4. Shortest travel time
  (final tie-break: original route order, so output is always repeatable)
"""

PRIORITIES = [
    "Fewest Severe-risk miles",
    "Fewest High-risk miles",
    "Lowest average risk score",
    "Shortest travel time",
]


def _round(value, digits):
    return float("inf") if value is None else round(value, digits)


def sort_key(index, route):
    """Tuple compared left-to-right: the priority order of the specification."""
    s = route["summary"]
    return (
        _round(s["severe_miles"], 2),
        _round(s["high_miles"], 2),
        _round(s["average_risk_score"], 3),
        round(route["duration_seconds"]),
        index,  # deterministic tie-break
    )


def _metrics(route):
    """(sentence fragment, value, format) in priority order - used to explain a decision."""
    s = route["summary"]
    return [
        ("fewer severe-risk miles", s["severe_miles"], "{:.1f}"),
        ("fewer high-risk miles", s["high_miles"], "{:.1f}"),
        ("a lower average risk score", s["average_risk_score"], "{:.2f}"),
    ]


def _fmt_duration(seconds):
    minutes = round(seconds / 60)
    return f"{minutes // 60}h {minutes % 60:02d}m"


def _deciding_reason(best, other):
    """Describe the first priority on which `best` beats `other`."""
    for (phrase, a, fmt), (_, b, _f) in zip(_metrics(best), _metrics(other)):
        if a is None or b is None:
            continue
        if round(a, 3) < round(b, 3):
            return f"it has {phrase} than {other['name']} ({fmt.format(a)} vs {fmt.format(b)})"
    if round(best["duration_seconds"]) < round(other["duration_seconds"]):
        return (
            f"its weather risk matches {other['name']} but its travel time is shorter "
            f"({_fmt_duration(best['duration_seconds'])} vs {_fmt_duration(other['duration_seconds'])})"
        )
    return f"it ties with {other['name']} on every criterion and was returned first by the routing service"


def _disadvantages(route, best):
    """What is worse about `route` compared with the recommended route."""
    notes = []
    s, b = route["summary"], best["summary"]
    if s["has_no_travel"]:
        notes.append(f"Contains {s['no_travel_miles']:.1f} No Travel miles")
    if round(s["severe_miles"], 2) > round(b["severe_miles"], 2):
        notes.append(f"{s['severe_miles'] - b['severe_miles']:.1f} more severe-risk miles")
    if round(s["high_miles"], 2) > round(b["high_miles"], 2):
        notes.append(f"{s['high_miles'] - b['high_miles']:.1f} more high-risk miles")
    sa, ba = s["average_risk_score"], b["average_risk_score"]
    if sa is not None and ba is not None and round(sa, 3) > round(ba, 3):
        notes.append(f"Higher average risk score ({sa:.2f} vs {ba:.2f})")
    if round(route["duration_seconds"]) > round(best["duration_seconds"]):
        notes.append(f"{_fmt_duration(route['duration_seconds'] - best['duration_seconds'])} longer")
    if s["unknown_pct"] > 0:
        notes.append(f"Forecast unavailable for {s['unknown_pct']:.0f}% of the route")
    return notes or ["No weather disadvantage versus the recommended route"]


def _standalone_notes(route):
    """Notes for a route when no route can be recommended."""
    s = route["summary"]
    notes = []
    if s["has_no_travel"]:
        notes.append(f"Contains {s['no_travel_miles']:.1f} No Travel miles")
    if s["known_miles"] <= 0:
        notes.append("Forecast unavailable: risk cannot be assessed")
    return notes or ["Not recommended: other routes could not be compared"]


def recommend(routes):
    """
    routes: list of dicts, each with keys "id", "name", "duration_seconds"
            and "summary" (output of risk_calculator.summarize_route).

    Returns a dict with the recommended route id (or None), an explanation,
    the full ranking, and per-route notes.
    """
    if not routes:
        return {
            "recommended_route_id": None, "no_safe_route": False, "forecast_unavailable": False,
            "ranking": [], "excluded_route_ids": [], "route_notes": {},
            "explanation": "No routes were available to compare.", "priorities": PRIORITIES,
        }

    indexed = list(enumerate(routes))
    no_travel_ids = [r["id"] for _, r in indexed if r["summary"]["has_no_travel"]]
    unassessable = [r for _, r in indexed if r["summary"]["known_miles"] <= 0]
    eligible = [(i, r) for i, r in indexed if not r["summary"]["has_no_travel"] and r["summary"]["known_miles"] > 0]

    # Full ranking: safe routes first (priority order), then the rest.
    ranked_ok = sorted(eligible, key=lambda pair: sort_key(*pair))
    ranked_rest = sorted([p for p in indexed if p not in eligible], key=lambda pair: sort_key(*pair))
    ranking = [r["id"] for _, r in ranked_ok + ranked_rest]

    base = {
        "ranking": ranking,
        "excluded_route_ids": no_travel_ids,
        "priorities": PRIORITIES,
        "no_safe_route": False,
        "forecast_unavailable": False,
    }

    # ---- Nothing can be recommended ----
    if not eligible:
        notes = {r["id"]: _standalone_notes(r) for _, r in indexed}
        if len(no_travel_ids) == len(routes):
            msg = (
                "WARNING: every available route contains No Travel weather segments. "
                "No safe route is available for this departure time and load. "
                "Consider delaying departure or reducing the load."
            )
            return {**base, "no_safe_route": True, "recommended_route_id": None, "explanation": msg, "route_notes": notes}
        msg = (
            "A route cannot be recommended because the weather forecast is unavailable "
            "for this departure time (or the remaining routes contain No Travel segments)."
        )
        return {**base, "forecast_unavailable": True, "recommended_route_id": None, "explanation": msg, "route_notes": notes}

    # ---- A recommendation exists ----
    best = ranked_ok[0][1]
    others = [r for _, r in indexed if r["id"] != best["id"]]
    route_notes = {r["id"]: _disadvantages(r, best) for r in others}
    route_notes[best["id"]] = ["Recommended: lowest assessed weather risk"]

    if len(routes) == 1:
        why = f"{best['name']} is the only route available. It has no No Travel segments."
    else:
        runner_up = next((r for _, r in ranked_ok[1:]), None)
        why = f"{best['name']} has the lowest assessed weather risk of {len(routes)} routes"
        if runner_up is not None:
            why += f": {_deciding_reason(best, runner_up)}"
        elif no_travel_ids:
            why += ": it is the only route without No Travel segments"
        why += "."
    if no_travel_ids and len(routes) > 1:
        names = ", ".join(r["name"] for _, r in indexed if r["id"] in no_travel_ids)
        why += f" {names} contain(s) No Travel segments and were excluded first."
    if any(r["summary"]["unknown_pct"] > 0 for r in routes) or unassessable:
        why += " Note: forecast data was missing for part of some routes, so their risk may be understated."
    why += " This is an assessment of forecast weather only, not a guarantee of safety."

    return {**base, "recommended_route_id": best["id"], "explanation": why, "route_notes": route_notes}
