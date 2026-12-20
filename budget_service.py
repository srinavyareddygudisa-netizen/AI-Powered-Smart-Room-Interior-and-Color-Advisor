import math

DEFAULT_ESTIMATES = {
    "Wall painting": 0.24,
    "Furniture": 0.38,
    "Lighting": 0.10,
    "Decor & textiles": 0.08,
    "Plants & accessories": 0.05,
}


def calculate_budget(available_budget, suggestions=None):
    if not math.isfinite(available_budget) or available_budget < 0:
        raise ValueError("Budget must be a finite non-negative number.")
    factors = suggestions or DEFAULT_ESTIMATES
    estimates = {
        category: round(available_budget * share, 2)
        for category, share in factors.items()
    }
    total = round(sum(estimates.values()), 2)
    return {
        "available_budget": round(available_budget, 2),
        "estimates": estimates,
        "total_estimate": total,
        "remaining_budget": round(available_budget - total, 2),
    }
