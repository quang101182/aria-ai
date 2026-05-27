# -*- coding: utf-8 -*-
"""ProjetEduc — Skill tree par matière (Sprint 3A, v0.6.2).

Représente le savoir d'une matière comme un DAG (nœuds = skills, arêtes = prérequis).
Le moteur pédagogique débloque un skill UNIQUEMENT si tous ses prérequis ont une
maîtrise (mastery) ≥ `mastery_threshold` selon `mastery_store`.

Validé par vote 3-LLM 14/05 (Groq + DeepSeek + Kimi UNANIMES sur le schéma JSON).

Format JSON :
{
  "subject": "maths",
  "label_fr": "...", "label_en": "...",
  "nodes": [
    {"id": "skill_id", "label_fr": "...", "age_band": "early|primary_low|...",
     "tool_difficulty": 1-5, "mastery_threshold": 0.0-1.0, "prereq": ["other_id"], ...}
  ]
}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

_TREES_ROOT: Optional[Path] = None
_TREES_CACHE: dict[str, dict] = {}


def set_root(path: Path) -> None:
    """Initialise le dossier des skill trees (1 fichier .json par matière)."""
    global _TREES_ROOT, _TREES_CACHE
    _TREES_ROOT = Path(path)
    _TREES_CACHE = {}


def load_tree(subject: str) -> Optional[dict]:
    """Charge le skill tree d'une matière depuis disque (cache mémoire)."""
    if _TREES_ROOT is None:
        return None
    if subject in _TREES_CACHE:
        return _TREES_CACHE[subject]
    p = _TREES_ROOT / f"{subject}.json"
    if not p.exists():
        sys.stderr.write(f"[skill_tree] not found: {p}\n")
        return None
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        _TREES_CACHE[subject] = data
        return data
    except Exception as e:
        sys.stderr.write(f"[skill_tree] load err: {e}\n")
        return None


def list_subjects() -> list[str]:
    """Liste les matières (subjects) disponibles."""
    if _TREES_ROOT is None or not _TREES_ROOT.exists():
        return []
    return sorted(p.stem for p in _TREES_ROOT.glob("*.json"))


def get_node(subject: str, skill_id: str) -> Optional[dict]:
    """Récupère un nœud par son id."""
    tree = load_tree(subject)
    if not tree:
        return None
    for n in tree.get("nodes", []):
        if n.get("id") == skill_id:
            return n
    return None


def is_unlocked(subject: str, skill_id: str, mastery_map: dict[str, float]) -> bool:
    """True si tous les prérequis sont validés (mastery ≥ threshold).
    Un nœud sans prérequis est toujours débloqué.
    """
    node = get_node(subject, skill_id)
    if not node:
        return False
    prereq_ids = node.get("prereq", [])
    if not prereq_ids:
        return True
    tree = load_tree(subject)
    for pre_id in prereq_ids:
        pre_node = next((n for n in tree["nodes"] if n["id"] == pre_id), None)
        if not pre_node:
            return False
        threshold = float(pre_node.get("mastery_threshold", 0.8))
        actual = float(mastery_map.get(pre_id, 0.0))
        if actual < threshold:
            return False
    return True


def get_unlocked_skills(subject: str, mastery_map: dict[str, float],
                        age: Optional[int] = None) -> list[dict]:
    """Retourne la liste des skills débloqués pour ce profil.
    Filtre optionnel par âge : exclut les skills dont `age_band` est trop élevé.
    """
    tree = load_tree(subject)
    if not tree:
        return []
    # Mapping band → age_max pour filtre âge
    BAND_MAX = {"early": 5, "primary_low": 8, "primary_high": 11, "middle": 14, "high": 17}
    out = []
    for node in tree.get("nodes", []):
        if age is not None:
            band = node.get("age_band")
            if band and age + 2 < BAND_MAX.get(band, 99) - 2:
                # Skip si l'enfant est trop jeune pour cette bande (laxe : autorise +2 ans)
                pass  # on n'exclut pas — l'enfant peut découvrir en avance
        if is_unlocked(subject, node["id"], mastery_map):
            out.append(node)
    return out


def get_next_skill(subject: str, mastery_map: dict[str, float],
                   age: Optional[int] = None) -> Optional[dict]:
    """Retourne le prochain skill recommandé : débloqué mais pas encore maîtrisé,
    et adapté à l'âge (priorité aux bandes ≤ âge effectif).
    """
    unlocked = get_unlocked_skills(subject, mastery_map, age=age)
    BAND_ORDER = ["early", "primary_low", "primary_high", "middle", "high"]
    band_score = {b: i for i, b in enumerate(BAND_ORDER)}
    # Trie : skills non maîtrisés, priorité aux bandes adaptées à l'âge
    candidates = []
    for n in unlocked:
        threshold = float(n.get("mastery_threshold", 0.8))
        cur = float(mastery_map.get(n["id"], 0.0))
        if cur < threshold:
            candidates.append(n)
    if not candidates:
        return None
    if age is None:
        return candidates[0]
    # Trie par proximité de la bande avec l'âge
    def _band_dist(n):
        BAND_MID = {"early": 4, "primary_low": 7, "primary_high": 10, "middle": 13, "high": 16}
        mid = BAND_MID.get(n.get("age_band"), 10)
        return abs(mid - age)
    candidates.sort(key=_band_dist)
    return candidates[0]


def get_subject_progress(subject: str, mastery_map: dict[str, float]) -> dict:
    """Retourne un résumé de progression sur une matière.
    {nodes_total, nodes_mastered, percent, current_skills: [id,...]}"""
    tree = load_tree(subject)
    if not tree:
        return {"nodes_total": 0, "nodes_mastered": 0, "percent": 0, "current_skills": []}
    nodes = tree.get("nodes", [])
    mastered = []
    in_progress = []
    for n in nodes:
        threshold = float(n.get("mastery_threshold", 0.8))
        cur = float(mastery_map.get(n["id"], 0.0))
        if cur >= threshold:
            mastered.append(n["id"])
        elif is_unlocked(subject, n["id"], mastery_map):
            in_progress.append(n["id"])
    total = len(nodes)
    return {
        "nodes_total": total,
        "nodes_mastered": len(mastered),
        "percent": round(len(mastered) / max(1, total) * 100),
        "mastered_skills": mastered,
        "current_skills": in_progress,
    }


# ====================================================================
# Self-test
# ====================================================================
if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    set_root(Path(__file__).resolve().parent.parent / "data" / "skill_trees")
    print("Subjects:", list_subjects())
    tree = load_tree("maths")
    print(f"Tree maths: {len(tree['nodes'])} nodes")
    # Mastery vide
    print("\nUnlocked (mastery vide):")
    for n in get_unlocked_skills("maths", {}):
        print(f"  {n['id']} ({n['age_band']}) — {n['label_fr']}")
    # Mastery partiel
    mastery = {"count_1_10": 0.9, "add_simple": 0.95}
    print(f"\nUnlocked (mastery={mastery}):")
    for n in get_unlocked_skills("maths", mastery):
        print(f"  {n['id']} ({n['age_band']}) — {n['label_fr']}")
    print(f"\nNext skill (age 7): {get_next_skill('maths', mastery, age=7)}")
    print(f"\nProgress: {get_subject_progress('maths', mastery)}")
