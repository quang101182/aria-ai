# -*- coding: utf-8 -*-
"""Cloud LLM stats — compteur appels + coût $ par profil (Sprint 6 v0.7.5).

Stockage append-only : `data/cloud_stats/{profile_id}.json`.
Schéma : { total: {calls, input_tokens, output_tokens, cost_usd}, daily: { "YYYY-MM-DD": {...} } }.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Optional

_ROOT: Optional[Path] = None


def set_root(path: Path) -> None:
    global _ROOT
    _ROOT = Path(path)
    _ROOT.mkdir(parents=True, exist_ok=True)


def _path(pid: str) -> Optional[Path]:
    if _ROOT is None: return None
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", (pid or "default").strip())[:64]
    return _ROOT / f"{safe}.json"


def _load(pid: str) -> dict:
    p = _path(pid)
    if not p or not p.exists():
        return {"total": {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
                "daily": {}, "by_provider": {}}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"total": {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
                "daily": {}, "by_provider": {}}


def _save(pid: str, data: dict) -> None:
    p = _path(pid)
    if not p: return
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def record_call(profile_id: str, provider: str, model: str,
                input_tokens: int, output_tokens: int, cost_usd: float) -> dict:
    """Ajoute un appel cloud aux stats du profil."""
    if not profile_id or profile_id == "__guest__":
        return {}
    data = _load(profile_id)
    today = date.today().isoformat()

    def _bump(d):
        d["calls"] = int(d.get("calls", 0)) + 1
        d["input_tokens"] = int(d.get("input_tokens", 0)) + max(0, int(input_tokens))
        d["output_tokens"] = int(d.get("output_tokens", 0)) + max(0, int(output_tokens))
        d["cost_usd"] = round(float(d.get("cost_usd", 0.0)) + float(cost_usd or 0.0), 6)

    _bump(data.setdefault("total", {}))
    daily = data.setdefault("daily", {}).setdefault(today, {})
    _bump(daily)
    bp = data.setdefault("by_provider", {}).setdefault(provider, {})
    bp["model"] = model
    _bump(bp)

    _save(profile_id, data)
    return data


def get_stats(profile_id: str) -> dict:
    return _load(profile_id)


def reset_profile(profile_id: str, mode: str = "all") -> dict:
    """v0.8.23 — reset des stats cloud d'un profil.
    mode="all" : efface total + daily + by_provider (compteur à zéro)
    mode="daily" : garde total mais efface daily (utile pour reset week/month)
    Retourne {ok: bool, before, after}."""
    if not profile_id or profile_id == "__guest__":
        return {"ok": False, "error": "profile_id requis (non guest)"}
    before = _load(profile_id)
    fresh = {"total": {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
             "daily": {}, "by_provider": {}}
    if mode == "daily":
        fresh["total"] = before.get("total") or fresh["total"]
        fresh["by_provider"] = before.get("by_provider") or {}
    _save(profile_id, fresh)
    return {"ok": True, "mode": mode,
            "before_cost": (before.get("total") or {}).get("cost_usd", 0.0),
            "after_cost": fresh["total"]["cost_usd"]}
