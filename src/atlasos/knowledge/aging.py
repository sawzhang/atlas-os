"""Fact age weighting — newer facts carry more weight."""
from datetime import datetime
import math


def compute_weight(asserted_at: datetime, half_life_days: float = 30.0) -> float:
    """Exponential decay: weight = e^(-lambda * age_days), where lambda = ln(2)/half_life_days."""
    age_days = (datetime.utcnow() - asserted_at).total_seconds() / 86400
    lam = math.log(2) / half_life_days
    return round(math.exp(-lam * age_days), 4)
