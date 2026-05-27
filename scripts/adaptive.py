# -*- coding: utf-8 -*-
"""Adaptive learning rules (Sprint 3C v0.6.6).

Validé par vote 3-LLM UNANIME 14/05 (Groq + DeepSeek + Kimi) :
- Règle 1 : 3 erreurs consécutives → suggérer step_down (revenir au prérequis le plus faible).
- Règle 2 : taux d'erreur > 40% sur les 5 dernières → review_prereq (rappel notion).
- Règle 3 : 5 succès consécutifs en temps rapide → step_up (saute au skill suivant).

L'analyse se base sur le ring buffer `recent` stocké dans mastery_store (10 dernières tentatives
par skill, chaque entrée {c: bool, ms: int|None, ts: iso}).

Output : `analyze(profile_id, subject, skill_id, store)` → {action, reason, target_skill?}
"""
from __future__ import annotations

from typing import Optional


# Constantes seuils — alignés sur la convergence du vote 3-LLM
CONSECUTIVE_ERRORS_TO_STEP_DOWN = 3
ERROR_RATE_THRESHOLD_REVIEW = 0.40  # > 40% d'erreurs sur 5 dernières
ERROR_RATE_WINDOW = 5
CONSECUTIVE_SUCCESS_TO_STEP_UP = 5
FAST_RESPONSE_THRESHOLD_MS = 5000   # < 5s = rapide pour un enfant


def _last_n_correct(recent: list[dict], n: int) -> list[bool]:
    return [bool(e.get("c")) for e in recent[-n:]] if recent else []


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    return v[len(v) // 2]


def analyze(profile_id: str, subject: str, skill_id: str, mastery_store,
            skill_tree_mod=None) -> dict:
    """Retourne une recommandation adaptive selon l'historique récent.

    Format retour :
    {
      "action": "continue" | "step_down" | "review_prereq" | "step_up",
      "reason": "...",
      "target_skill": "skill_id" (optional, pour step_down/step_up/review_prereq),
      "stats": {n_recent, errors, success_rate, avg_ms},
    }
    """
    if not mastery_store:
        return {"action": "continue", "reason": "no_store"}
    full = mastery_store.get_full(profile_id) or {}
    rec = (full.get(subject) or {}).get(skill_id)
    if not rec:
        return {"action": "continue", "reason": "no_record"}

    recent = rec.get("recent", []) or []
    n = len(recent)
    if n == 0:
        return {"action": "continue", "reason": "no_attempts"}

    last = _last_n_correct(recent, n)
    success_rate = sum(1 for c in last if c) / n
    avg_ms_vals = [e.get("ms") for e in recent if e.get("ms")]
    avg_ms = (sum(avg_ms_vals) / len(avg_ms_vals)) if avg_ms_vals else None

    stats = {
        "n_recent": n,
        "errors": sum(1 for c in last if not c),
        "success_rate": round(success_rate, 3),
        "avg_ms": int(avg_ms) if avg_ms else None,
    }

    # ── Règle 1 : N erreurs consécutives → step_down ──
    last_consec_errors = 0
    for c in reversed(last):
        if c is False:
            last_consec_errors += 1
        else:
            break
    if last_consec_errors >= CONSECUTIVE_ERRORS_TO_STEP_DOWN:
        target = None
        if skill_tree_mod:
            node = skill_tree_mod.get_node(subject, skill_id)
            if node and node.get("prereq"):
                # Choisit le prérequis avec la mastery la plus faible
                worst = None
                worst_m = 2.0
                for pre_id in node["prereq"]:
                    pre_rec = (full.get(subject) or {}).get(pre_id, {})
                    m = float(pre_rec.get("mastery", 0.0))
                    if m < worst_m:
                        worst_m = m
                        worst = pre_id
                target = worst
        return {
            "action": "step_down",
            "reason": f"{last_consec_errors} erreurs consécutives — l'enfant bloque sur ce skill",
            "target_skill": target,
            "stats": stats,
        }

    # ── Règle 2 : taux d'erreur > 40% sur les 5 dernières → review_prereq ──
    if n >= ERROR_RATE_WINDOW:
        window = last[-ERROR_RATE_WINDOW:]
        err_rate = sum(1 for c in window if not c) / len(window)
        if err_rate > ERROR_RATE_THRESHOLD_REVIEW:
            target = None
            if skill_tree_mod:
                node = skill_tree_mod.get_node(subject, skill_id)
                if node and node.get("prereq"):
                    target = node["prereq"][0]  # premier prérequis pour rappel
            return {
                "action": "review_prereq",
                "reason": f"taux d'erreur {err_rate:.0%} sur 5 dernières — rappel notion prérequise",
                "target_skill": target,
                "stats": stats,
            }

    # ── Règle 3 : N succès consécutifs rapides → step_up ──
    last_consec_success = 0
    for c in reversed(last):
        if c is True:
            last_consec_success += 1
        else:
            break
    if last_consec_success >= CONSECUTIVE_SUCCESS_TO_STEP_UP:
        # Vérifie aussi temps rapide (si dispo)
        fast = True
        if avg_ms:
            fast = avg_ms < FAST_RESPONSE_THRESHOLD_MS
        if fast:
            # Trouve un skill suivant (next dans skill_tree)
            target = None
            if skill_tree_mod:
                mastery_map = {k: float(v.get("mastery", 0.0))
                               for k, v in (full.get(subject) or {}).items()}
                # Cherche un skill qui a ce skill_id comme prérequis ET pas encore maîtrisé
                tree = skill_tree_mod.load_tree(subject)
                if tree:
                    for n_node in tree.get("nodes", []):
                        if skill_id in (n_node.get("prereq") or []):
                            th = float(n_node.get("mastery_threshold", 0.85))
                            cur = mastery_map.get(n_node["id"], 0.0)
                            if cur < th:
                                target = n_node["id"]
                                break
            return {
                "action": "step_up",
                "reason": f"{last_consec_success} succès consécutifs rapides — l'enfant est prêt à monter",
                "target_skill": target,
                "stats": stats,
            }

    return {"action": "continue", "reason": "performance dans la norme", "stats": stats}


# ====================================================================
# Self-test
# ====================================================================
if __name__ == "__main__":
    import sys
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass

    # Mock store pour le test
    class MockStore:
        def __init__(self, data): self.data = data
        def get_full(self, pid): return self.data

    print("== Règle 1 (3 erreurs consécutives) ==")
    recent = [{"c": True}, {"c": True}, {"c": False}, {"c": False}, {"c": False}]
    store = MockStore({"maths": {"add_simple": {"recent": recent, "mastery": 0.4}}})
    print(analyze("p1", "maths", "add_simple", store))

    print("\n== Règle 2 (40% erreur sur 5 dernières) ==")
    recent = [{"c": True}, {"c": False}, {"c": True}, {"c": False}, {"c": False}]
    store = MockStore({"maths": {"add_simple": {"recent": recent}}})
    print(analyze("p1", "maths", "add_simple", store))

    print("\n== Règle 3 (5 succès rapides consécutifs) ==")
    recent = [{"c": True, "ms": 2000}] * 5
    store = MockStore({"maths": {"add_simple": {"recent": recent}}})
    print(analyze("p1", "maths", "add_simple", store))

    print("\n== Continue (rien à signaler) ==")
    recent = [{"c": True}, {"c": False}, {"c": True}, {"c": True}]
    store = MockStore({"maths": {"add_simple": {"recent": recent}}})
    print(analyze("p1", "maths", "add_simple", store))
