# -*- coding: utf-8 -*-
"""Cloud budget — check limite dépenses cloud API par profil (Sprint 6 v0.7.6).

Schéma profil enrichi côté front (cloudBudget) :
  { amount_usd: 5.0, period: 'month'|'week'|'day'|'one_shot',
    on_exceeded: 'fallback_local'|'block_cloud',
    reset_anchor: 'YYYY-MM-DD' (optional, for custom periods) }

API :
  - get_period_cost(profile_id, period) → cost USD cumulé sur la période active
  - check_budget(profile_id, cloud_budget_dict) → {allowed, current_cost, limit, pct, on_exceeded}
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

import cloud_stats


def _period_start(period: str, today: Optional[date] = None) -> date:
    today = today or date.today()
    if period == "day":
        return today
    if period == "week":
        # Début lundi de la semaine courante
        return today - timedelta(days=today.weekday())
    if period == "month":
        return today.replace(day=1)
    if period == "one_shot":
        # Depuis "le début des temps" (compteur total)
        return date(2020, 1, 1)
    return today


def get_period_cost(profile_id: str, period: str) -> float:
    """Somme du coût cloud sur la période courante."""
    if not profile_id or profile_id == "__guest__":
        return 0.0
    stats = cloud_stats.get_stats(profile_id)
    if period == "one_shot":
        return float((stats.get("total") or {}).get("cost_usd", 0.0))
    daily = stats.get("daily") or {}
    start = _period_start(period)
    total = 0.0
    for day_iso, d in daily.items():
        try:
            day = datetime.fromisoformat(day_iso).date() if "T" in day_iso else date.fromisoformat(day_iso)
        except Exception:
            continue
        if day >= start:
            total += float(d.get("cost_usd", 0.0))
    return round(total, 6)


def check_budget(profile_id: str, cloud_budget: Optional[dict]) -> dict:
    """Vérifie si le profil a encore du budget.
    `cloud_budget` est le dict du profil côté front (None = pas de limite).
    Retourne {allowed: bool, current_cost, limit, pct, on_exceeded, period}.
    """
    if not cloud_budget or not isinstance(cloud_budget, dict):
        return {"allowed": True, "current_cost": 0.0, "limit": None, "pct": 0,
                "on_exceeded": None, "period": None, "reason": "no_budget"}
    try:
        limit = float(cloud_budget.get("amount_usd", 0))
    except Exception:
        limit = 0.0
    if limit <= 0:
        return {"allowed": True, "current_cost": 0.0, "limit": None, "pct": 0,
                "on_exceeded": None, "period": None, "reason": "unlimited"}
    period = cloud_budget.get("period") or "month"
    on_exceeded = cloud_budget.get("on_exceeded") or "fallback_local"
    cost = get_period_cost(profile_id, period)
    pct = round(min(100, (cost / limit) * 100), 1) if limit > 0 else 0
    return {
        "allowed": cost < limit,
        "current_cost": cost,
        "limit": limit,
        "pct": pct,
        "on_exceeded": on_exceeded,
        "period": period,
        "reason": "ok" if cost < limit else "exceeded",
    }
