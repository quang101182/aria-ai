# -*- coding: utf-8 -*-
"""Plan de leçon — template 5 étapes (Sprint 3D v0.6.7).

Validé par vote 3-LLM UNANIME 14/05 (Groq + DeepSeek + Kimi) :
1. Hook sensoriel — accroche 30s sur un contexte concret
2. Exemple concret — démo visuelle avec objet du quotidien
3. Exercice guidé — avec indices progressifs + feedback immédiat
4. Autonomie — sans aide, timer optionnel
5. Bilan — résumé 1 phrase + question bonus / badge si réussi

Le LLM enseignant reçoit ce canevas + le skill_tree node + bande d'âge,
et remplit chaque étape pour l'enfant. Le backend log les étapes franchies.

API :
- `get_template(skill_id, age_band)` → dict template avec placeholders résolus
- `render_for_llm(skill_node, age_band, profile_name=...)` → string à injecter en system prompt
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional


# ====================================================================
# Canevas générique (5 étapes)
# ====================================================================
LESSON_TEMPLATE = {
    "version": "1.0",
    "steps": [
        {
            "step": 1,
            "type": "hook",
            "label_fr": "Accroche",
            "duration_s": 30,
            "guidance_fr": (
                "Accroche l'attention de l'enfant avec une mini-histoire ou une question "
                "intrigante autour de {skill_label}. Utilise un des contextes concrets : {hooks}. "
                "MAX 2 phrases."
            ),
        },
        {
            "step": 2,
            "type": "demo",
            "label_fr": "Exemple concret",
            "duration_s": 45,
            "guidance_fr": (
                "Démontre {skill_label} avec un exemple VISUEL concret. "
                "Si maths : utilise chalkboard_count ou chalkboard_show pour matérialiser. "
                "Adapté à un enfant {band_label}. Donne le résultat clairement."
            ),
        },
        {
            "step": 3,
            "type": "guided",
            "label_fr": "Exercice guidé",
            "duration_s": 90,
            "guidance_fr": (
                "Pose UNE question similaire à l'exemple. Aide l'enfant avec des indices "
                "progressifs SI il bloque (ne donne pas la réponse directement). "
                "Utilise chalkboard_question + chalkboard_show pour afficher le calcul. "
                "Quand il répond, appelle check_math puis chalkboard_reveal."
            ),
        },
        {
            "step": 4,
            "type": "solo",
            "label_fr": "Autonomie",
            "duration_s": 120,
            "guidance_fr": (
                "Pose 2-3 questions plus difficiles (sans aller au-dessus du niveau {tool_difficulty}/5). "
                "L'enfant répond seul, sans indices. Feedback bref après chaque réponse."
            ),
        },
        {
            "step": 5,
            "type": "check",
            "label_fr": "Bilan",
            "duration_s": 30,
            "guidance_fr": (
                "Résume en UNE phrase ce que l'enfant a appris sur {skill_label}. "
                "Si ≥80% de bonnes réponses : appelle chalkboard_celebrate et félicite. "
                "Sinon : propose une révision douce du prérequis."
            ),
        },
    ],
}


# Mapping band → libellé humain
BAND_LABELS = {
    "early": "3-5 ans (maternelle)",
    "primary_low": "6-8 ans (CP-CE1)",
    "primary_high": "9-11 ans (CE2-CM2)",
    "middle": "12-14 ans (Collège)",
    "high": "15-17 ans (Lycée)",
}


def get_template() -> dict:
    """Retourne le canevas brut (sans placeholders résolus)."""
    return json.loads(json.dumps(LESSON_TEMPLATE))


def render_template(skill_node: dict, age_band: str = "primary_high") -> dict:
    """Résout les placeholders {skill_label} / {hooks} / {band_label} / {tool_difficulty}.
    Retourne un template prêt à logger ou afficher."""
    skill_label = skill_node.get("label_fr") or skill_node.get("id", "skill")
    hooks = skill_node.get("lesson_hooks_fr") or []
    hooks_str = ", ".join(hooks) if hooks else "objets simples"
    band_label = BAND_LABELS.get(age_band, "enfant")
    tool_diff = skill_node.get("tool_difficulty", 3)
    rendered = json.loads(json.dumps(LESSON_TEMPLATE))
    for s in rendered["steps"]:
        s["guidance_fr"] = s["guidance_fr"].format(
            skill_label=skill_label,
            hooks=hooks_str,
            band_label=band_label,
            tool_difficulty=tool_diff,
        )
    rendered["skill_id"] = skill_node.get("id")
    rendered["skill_label"] = skill_label
    rendered["age_band"] = age_band
    rendered["mastery_threshold"] = skill_node.get("mastery_threshold", 0.85)
    return rendered


def render_for_llm(skill_node: dict, age_band: str = "primary_high",
                   profile_name: str = "") -> str:
    """Génère le bloc à injecter dans le system prompt LLM.
    Donne la structure pédagogique à suivre pour enseigner ce skill."""
    if not skill_node:
        return ""
    rendered = render_template(skill_node, age_band)
    name_part = f" pour {profile_name}" if profile_name else ""
    lines = [
        f"\n[PLAN DE LEÇON — {rendered['skill_label']}{name_part}]",
        f"Bande d'âge : {BAND_LABELS.get(age_band, age_band)}.",
        f"Seuil de maîtrise : {int(rendered['mastery_threshold']*100)}% de réussite.",
        "",
        "Suis ce canevas en 5 étapes (concentre-toi sur l'étape courante, ne fais pas tout en 1 message) :",
    ]
    for s in rendered["steps"]:
        lines.append(f"{s['step']}. {s['label_fr'].upper()} (~{s['duration_s']}s) : {s['guidance_fr']}")
    lines.append("\n[FIN PLAN DE LEÇON]")
    return "\n".join(lines)


# ====================================================================
# Self-test
# ====================================================================
if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    # Test avec un skill_node fictif (similaire à add_simple)
    skill = {
        "id": "add_simple",
        "label_fr": "Additions simples (résultat ≤ 10)",
        "mastery_threshold": 0.85,
        "tool_difficulty": 1,
        "lesson_hooks_fr": ["pommes", "doigts", "jouets"],
    }
    print(render_for_llm(skill, age_band="primary_low", profile_name="Léo"))
    print("\n----- JSON brut -----")
    rendered = render_template(skill, age_band="primary_low")
    print(json.dumps(rendered, ensure_ascii=False, indent=2))
