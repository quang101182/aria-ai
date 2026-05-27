# -*- coding: utf-8 -*-
"""ProjetEduc — Adaptation âge à partir de la DOB (Sprint 1, v0.6.0).

Variable pivot dont dépend toute la personnalisation pédagogique :
- Vocabulaire / longueur de phrase / type d'analogie (concrète vs abstraite)
- Tools LLM autorisés (gating)
- Vitesse TTS par défaut
- Matières actives (filtrage UI)
- Style d'encouragement (jeune public vs ado)

Convention : `age` = années révolues (entier). On utilise `effective_age` =
`mental_age_override` si défini, sinon `age` réel. L'override parent permet
d'ajuster pour avance/retard pédagogique (TSA, HPI, etc.).

Inspiré du vote 3-LLM 14/05 (Groq + DeepSeek + Kimi UNANIMES sur les 5 bandes).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional


# ====================================================================
# Bandes d'âge (5 paliers conformes Éducation nationale FR + cognition dev)
# ====================================================================
@dataclass
class AgeBand:
    """Configuration pédagogique d'une bande d'âge."""
    key: str                          # "early", "primary_low", "primary_high", "middle", "high"
    age_min: int
    age_max: int
    label_fr: str                     # libellé humain ("Maternelle 3-5 ans")
    vocab_level: str                  # "simple", "intermediate", "advanced"
    syntax_depth: str                 # "short", "medium", "complex"
    analogy_type: str                 # "concrete", "mixed", "abstract"
    voice_speed_default: float        # multiplicateur Piper (0.8 = lent pour petits)
    max_response_chars: int           # cap content LLM (les jeunes ont besoin de phrases courtes)
    allowed_tools: tuple              # tool names whitelistés pour cette bande
    suggested_subjects: tuple         # matières actives par défaut UI
    encouragement_style: str          # ton du LLM ("enthousiaste", "amical", "respect_ado")
    tool_difficulty_max: int          # niveau max d'opérations math (1=add 1-10, 2=add 1-100, etc.)


# Pool de tous les tools possibles (référence)
_ALL_TOOLS = (
    "remember_fact", "recall_facts", "update_fact", "forget_fact", "forget_facts",
    "check_math",
    "focus_planet", "focus_continent",
    "chalkboard_question", "chalkboard_show", "chalkboard_reveal", "chalkboard_clear",
    "chalkboard_count", "chalkboard_compare", "chalkboard_progress", "chalkboard_celebrate",
)


AGE_BANDS = (
    AgeBand(
        key="early",
        age_min=3, age_max=5,
        label_fr="Maternelle (3-5 ans)",
        vocab_level="simple",
        syntax_depth="short",
        analogy_type="concrete",
        voice_speed_default=0.85,    # plus lent pour laisser le temps
        max_response_chars=180,      # phrases ultra courtes
        allowed_tools=(
            "remember_fact", "recall_facts",  # mémoire simple OK
            "focus_planet", "focus_continent",  # visuel cosmos / monde
            "chalkboard_question", "chalkboard_show", "chalkboard_count",
            "chalkboard_celebrate",
            # PAS check_math, ni reveal/compare/progress (trop abstrait)
        ),
        suggested_subjects=("cosmos", "animaux", "couleurs", "comptines"),
        encouragement_style="enthousiaste_doux",
        tool_difficulty_max=1,       # comptage simple 1-10
    ),
    AgeBand(
        key="primary_low",
        age_min=6, age_max=8,
        label_fr="CP-CE1 (6-8 ans)",
        vocab_level="simple",
        syntax_depth="medium",
        analogy_type="concrete",
        voice_speed_default=0.95,
        max_response_chars=280,
        allowed_tools=(
            "remember_fact", "recall_facts",
            "check_math",
            "focus_planet", "focus_continent",
            "chalkboard_question", "chalkboard_show", "chalkboard_reveal",
            "chalkboard_clear", "chalkboard_count", "chalkboard_compare",
            "chalkboard_progress", "chalkboard_celebrate",
        ),
        suggested_subjects=("maths", "cosmos", "animaux", "geographie", "lecture"),
        encouragement_style="amical_jeune",
        tool_difficulty_max=2,       # additions 1-20, soustractions 1-20
    ),
    AgeBand(
        key="primary_high",
        age_min=9, age_max=11,
        label_fr="CE2-CM2 (9-11 ans)",
        vocab_level="intermediate",
        syntax_depth="medium",
        analogy_type="mixed",
        voice_speed_default=1.0,
        max_response_chars=380,
        allowed_tools=_ALL_TOOLS,    # tous les tools
        suggested_subjects=("maths", "cosmos", "geographie", "sciences", "histoire", "langues", "lecture"),
        encouragement_style="amical_curieux",
        tool_difficulty_max=3,       # tables × 1-10, divisions
    ),
    AgeBand(
        key="middle",
        age_min=12, age_max=14,
        label_fr="Collège (12-14 ans)",
        vocab_level="intermediate",
        syntax_depth="complex",
        analogy_type="abstract",
        voice_speed_default=1.05,
        max_response_chars=480,
        allowed_tools=_ALL_TOOLS,
        suggested_subjects=("maths", "cosmos", "geographie", "sciences", "histoire", "langues", "philosophie"),
        encouragement_style="respect_pre_ado",
        tool_difficulty_max=4,       # équations, fractions, géométrie
    ),
    AgeBand(
        key="high",
        age_min=15, age_max=17,
        label_fr="Lycée (15-17 ans)",
        vocab_level="advanced",
        syntax_depth="complex",
        analogy_type="abstract",
        voice_speed_default=1.1,
        max_response_chars=600,
        allowed_tools=_ALL_TOOLS,
        suggested_subjects=("maths", "cosmos", "sciences", "histoire", "philosophie", "langues", "litterature", "actu"),
        encouragement_style="respect_ado",
        tool_difficulty_max=5,       # algèbre, dérivées simples, équations 2nd degré
    ),
)


# ====================================================================
# API publique
# ====================================================================
def get_age(dob_iso: Optional[str], today: Optional[date] = None) -> Optional[int]:
    """Calcule l'âge en années révolues depuis une DOB ISO (YYYY-MM-DD).
    Retourne None si dob_iso invalide ou non fourni.
    """
    if not dob_iso:
        return None
    try:
        if isinstance(dob_iso, date):
            dob = dob_iso
        else:
            dob = datetime.fromisoformat(str(dob_iso)).date()
    except Exception:
        return None
    today = today or date.today()
    if dob > today:
        return None  # DOB future = invalide
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if age < 0 or age > 120:
        return None
    return age


def get_effective_age(dob_iso: Optional[str], mental_age_override: Optional[int] = None) -> Optional[int]:
    """Retourne l'âge utilisé pour TOUTE personnalisation pédagogique.
    Override parent (mental_age_override) prime sur l'âge réel.
    """
    if isinstance(mental_age_override, (int, float)):
        ma = int(mental_age_override)
        if 3 <= ma <= 17:
            return ma
    return get_age(dob_iso)


def get_band_for_age(age: Optional[int]) -> Optional[AgeBand]:
    """Retourne la bande d'âge correspondante. None si age None ou hors plage."""
    if age is None:
        return None
    age = max(0, min(120, int(age)))
    for band in AGE_BANDS:
        if band.age_min <= age <= band.age_max:
            return band
    # Hors plage : si <3 → early, si >17 → high (tolérance)
    if age < 3:
        return AGE_BANDS[0]
    return AGE_BANDS[-1]


def is_tool_allowed(tool_name: str, age: Optional[int]) -> bool:
    """True si le tool est autorisé pour cet âge. Si age inconnu → tolérant (True)."""
    if age is None:
        return True
    band = get_band_for_age(age)
    if band is None:
        return True
    return tool_name in band.allowed_tools


def default_voice_speed_for_age(age: Optional[int]) -> float:
    """Vitesse TTS par défaut pour cet âge (multiplicateur Piper, clamp 0.6-1.6)."""
    band = get_band_for_age(age)
    if band is None:
        return 1.0
    return max(0.6, min(1.6, band.voice_speed_default))


def is_birthday_today(dob_iso: Optional[str], today: Optional[date] = None) -> bool:
    """True si aujourd'hui = anniversaire."""
    if not dob_iso:
        return False
    try:
        dob = datetime.fromisoformat(str(dob_iso)).date()
    except Exception:
        return False
    today = today or date.today()
    return (dob.month, dob.day) == (today.month, today.day) and dob != today


def get_system_prompt_addition(age: Optional[int], mental_age_override: Optional[int] = None,
                                child_name: str = "") -> str:
    """Bloc à injecter dans le system prompt LLM pour adapter au profil enfant.
    Vide si pas de DOB (le LLM reste neutre)."""
    effective = get_effective_age(None, mental_age_override) if age is None \
                else (mental_age_override if (mental_age_override and 3 <= mental_age_override <= 17) else age)
    band = get_band_for_age(effective)
    if band is None or effective is None:
        return ""

    # Style par bande — concret, pas philosophique
    style_map = {
        "enthousiaste_doux": "Sois ENTHOUSIASTE, doux et patient. Utilise des onomatopées joyeuses (ouah !, oh !, super !). Phrases TRÈS courtes (max 8-10 mots).",
        "amical_jeune": "Sois AMICAL, encourageant, ludique. Phrases courtes (max 15 mots). Donne des exemples concrets (animaux, jouets, nourriture).",
        "amical_curieux": "Sois AMICAL et CURIEUX. Pose des questions pour pousser l'enfant à raisonner. Phrases de longueur moyenne. Mélange exemples concrets et idées abstraites.",
        "respect_pre_ado": "Traite l'enfant comme un PRÉ-ADO intelligent. Pas de mièvrerie. Vocabulaire riche, raisonnement structuré. Encourage l'esprit critique.",
        "respect_ado": "Traite l'enfant comme un ADO ou JEUNE ADULTE. Vocabulaire avancé. Discute idées, débats, raisonnement abstrait. PAS condescendant.",
    }
    style = style_map.get(band.encouragement_style, "Sois adapté à l'âge.")

    name_part = f" Tu parles à {child_name}." if child_name and child_name != "Invité" else ""

    return (
        f"\n[ADAPTATION ÂGE — IMPORTANT]\n"
        f"L'enfant a {effective} ans ({band.label_fr}).{name_part}\n"
        f"• Vocabulaire : {band.vocab_level}\n"
        f"• Longueur des phrases : {band.syntax_depth}\n"
        f"• Type d'analogies : {band.analogy_type}\n"
        f"• Ton : {style}\n"
        f"• Cap réponse : ~{band.max_response_chars} caractères max (privilégie la concision).\n"
        f"• Si tu pose un exercice maths, niveau max = {band.tool_difficulty_max} (1=comptage simple, 5=lycée).\n"
        f"[FIN ADAPTATION ÂGE]\n"
    )


def get_suggested_subjects(age: Optional[int]) -> tuple:
    """Liste des matières actives par défaut pour cet âge."""
    band = get_band_for_age(age)
    return band.suggested_subjects if band else ()


def get_max_response_chars(age: Optional[int]) -> int:
    """Cap longueur réponse LLM selon âge (utilisé pour `num_predict` Ollama)."""
    band = get_band_for_age(age)
    return band.max_response_chars if band else 400


# ====================================================================
# Self-test (lance via : python age_bands.py)
# ====================================================================
if __name__ == "__main__":
    import sys
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    from datetime import timedelta
    today = date.today()
    cases = [
        ("4-year-old", (today - timedelta(days=4*365 - 10)).isoformat(), 4),
        ("7-year-old", (today - timedelta(days=7*365 + 5)).isoformat(), 7),
        ("10-year-old", (today - timedelta(days=10*365)).isoformat(), 10),
        ("13-year-old", (today - timedelta(days=13*365 + 10)).isoformat(), 13),
        ("16-year-old", (today - timedelta(days=16*365 - 5)).isoformat(), 16),
    ]
    print(f"Today: {today}")
    for label, dob, expected in cases:
        age = get_age(dob)
        band = get_band_for_age(age)
        speed = default_voice_speed_for_age(age)
        bday = is_birthday_today(dob)
        sp_addition = get_system_prompt_addition(age, child_name="Léo")
        print(f"\n{label}: DOB={dob} → age={age} (expected ~{expected})")
        print(f"  Band: {band.key} '{band.label_fr}'")
        print(f"  Vitesse voix défaut: {speed}")
        print(f"  Anniversaire aujourd'hui: {bday}")
        print(f"  Tools allowed: {len(band.allowed_tools)} / {len(_ALL_TOOLS)}")
        print(f"  System prompt addition (extrait): {sp_addition[:200].replace(chr(10), ' | ')}...")
