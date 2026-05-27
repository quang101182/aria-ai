# -*- coding: utf-8 -*-
"""ProjetEduc — Tools pédagogiques (V0 : check_math).

Garde-fous backend pour empêcher le LLM de valider de fausses réponses (bug
14/05 ~21h45 : enfant dit "4" pour "2+3", LLM répond "Tu as raison, ça fait 5"
— sycophantie catastrophique pour l'apprentissage).

Le tool `check_math` force le LLM à passer par un fait dur (eval Python safe)
avant de juger la réponse de l'enfant. Le system prompt instruit explicitement
le LLM de l'appeler pour TOUT exercice arithmétique.

V1+ backlog : check_spelling, check_geography_fact, check_history_date.
"""
from __future__ import annotations

import ast
import operator
import re
from typing import Any

# Opérateurs autorisés (pas de **, pas de // exotiques, pas d'attr access)
_SAFE_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_SAFE_UN_OPS = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _eval_node(n) -> float:
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
        return float(n.value)
    # Python < 3.8 fallback (mais on est 3.11)
    if hasattr(ast, "Num") and isinstance(n, ast.Num):  # type: ignore
        return float(n.n)  # type: ignore
    if isinstance(n, ast.BinOp) and type(n.op) in _SAFE_BIN_OPS:
        return _SAFE_BIN_OPS[type(n.op)](_eval_node(n.left), _eval_node(n.right))
    if isinstance(n, ast.UnaryOp) and type(n.op) in _SAFE_UN_OPS:
        return _SAFE_UN_OPS[type(n.op)](_eval_node(n.operand))
    raise ValueError(f"Expression non autorisée: {ast.dump(n)}")


def _safe_eval_arithmetic(expr: str) -> float:
    """Évalue 'a + b * c' en sécurité. Refuse appels de fonction, attributs, ** etc."""
    if not expr or not isinstance(expr, str):
        raise ValueError("expression vide")
    # Normalise opérateurs courants : × → *, ÷ → /, virgule décimale → point
    expr = expr.replace("×", "*").replace("÷", "/").replace(",", ".")
    # Whitelist caractères (anti-injection paranoïaque)
    if not re.match(r"^[\d\s\.\+\-\*\/\%\(\)]+$", expr):
        raise ValueError("caractères non autorisés dans expression")
    tree = ast.parse(expr, mode="eval")
    return _eval_node(tree.body)


def _coerce_answer(ans: Any) -> float | None:
    """Convertit la réponse de l'enfant en float. None si impossible."""
    if ans is None:
        return None
    if isinstance(ans, (int, float)):
        return float(ans)
    if isinstance(ans, str):
        s = ans.strip().lower()
        # Mots-nombres FR/EN courants (1-20)
        word2num = {
            "zéro": 0, "zero": 0, "un": 1, "une": 1, "one": 1, "deux": 2, "two": 2,
            "trois": 3, "three": 3, "quatre": 4, "four": 4, "cinq": 5, "five": 5,
            "six": 6, "sept": 7, "seven": 7, "huit": 8, "eight": 8, "neuf": 9, "nine": 9,
            "dix": 10, "ten": 10, "onze": 11, "eleven": 11, "douze": 12, "twelve": 12,
            "treize": 13, "thirteen": 13, "quatorze": 14, "fourteen": 14,
            "quinze": 15, "fifteen": 15, "seize": 16, "sixteen": 16,
            "dix-sept": 17, "seventeen": 17, "dix-huit": 18, "eighteen": 18,
            "dix-neuf": 19, "nineteen": 19, "vingt": 20, "twenty": 20,
        }
        if s in word2num:
            return float(word2num[s])
        # Extrait le 1er nombre trouvé (ex: "4." / "c'est 4" / "4 je pense" → 4)
        m = re.search(r"-?\d+(?:[\.,]\d+)?", s.replace(",", "."))
        if m:
            try:
                return float(m.group(0).replace(",", "."))
            except ValueError:
                pass
    return None


def tool_check_math(expression: str, child_answer: Any, tolerance: float = 0.001,
                     locale: str = "fr") -> dict:
    """Vérifie si la réponse de l'enfant est correcte pour l'expression donnée.

    Args:
        expression: expression arithmétique (ex "2+3", "5*4", "10-7")
        child_answer: réponse donnée par l'enfant (int, float, str, mots-nombres)
        tolerance: marge pour comparaison flottante (ex 0.001)
        locale: 'fr' ou 'en' pour le hint

    Retourne dict :
        {
          "correct": bool,
          "expected": float (valeur attendue),
          "given": float|None (réponse parsée, None si inintelligible),
          "expression": str (expression telle quelle),
          "hint": str — phrase explicative à intégrer dans la réponse LLM,
          "error": str optionnel si l'éval expression échoue
        }
    """
    locale = "en" if locale == "en" else "fr"
    result = {
        "correct": False,
        "expected": None,
        "given": None,
        "expression": expression,
        "hint": "",
    }
    try:
        expected = _safe_eval_arithmetic(expression)
    except Exception as e:
        result["error"] = f"expression invalide: {e}"
        result["hint"] = (
            f"Je n'ai pas pu vérifier '{expression}' (expression mal formée)."
            if locale == "fr"
            else f"I couldn't verify '{expression}' (malformed expression)."
        )
        return result
    given = _coerce_answer(child_answer)
    result["expected"] = expected
    result["given"] = given
    if given is None:
        result["hint"] = (
            f"Je n'ai pas compris la réponse '{child_answer}'. La bonne réponse à {expression} est {expected:g}."
            if locale == "fr"
            else f"I didn't understand '{child_answer}'. The correct answer to {expression} is {expected:g}."
        )
        return result
    correct = abs(given - expected) <= tolerance
    result["correct"] = correct
    if correct:
        result["hint"] = (
            f"Réponse de l'enfant ({given:g}) = correcte. {expression} = {expected:g}. Tu peux féliciter sincèrement."
            if locale == "fr"
            else f"Child's answer ({given:g}) is correct. {expression} = {expected:g}. You can congratulate sincerely."
        )
    else:
        result["hint"] = (
            f"Réponse de l'enfant ({given:g}) = INCORRECTE. La vraie valeur de {expression} est {expected:g}. "
            f"Tu DOIS corriger gentiment et NE PAS valider sa réponse. Ex: 'Oh presque ! {expression} = {expected:g}.'"
            if locale == "fr"
            else f"Child's answer ({given:g}) is INCORRECT. The true value of {expression} is {expected:g}. "
            f"You MUST correct gently and NOT validate their answer."
        )
    return result


# Tools "Chalkboard" — affichage pédagogique visuel piloté par le LLM.
# Le LLM ne sait PAS afficher lui-même : il APPELLE ces tools, qui sont émis au front
# (serve.py les route comme tool_call, dispatchSceneTool les exécute via window.__chalkboard).
CHALKBOARD_TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "chalkboard_question",
            "description": (
                "Affiche la question que tu poses à l'enfant dans une grosse bulle visuelle "
                "AU-DESSUS de l'avatar. À appeler AVANT de prononcer la question vocale, pour "
                "que l'enfant puisse aussi LIRE la question (et ne pas oublier ce que tu as dit). "
                "À utiliser pour toute question pédagogique : exercice maths, devinette, défi vocabulaire. "
                "Max ~80 caractères pour la lisibilité jeune public."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string",
                              "description": "Question courte et claire (ex: 'Combien font 2 + 3 ?')"},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "chalkboard_show",
            "description": (
                "Affiche une suite de tokens visuels en ligne (style ardoise). Idéal pour les calculs "
                "(`['1', '+', '1', '=', '?']`) ou pour épeler un mot. Pour une opération maths, "
                "utilise '?' comme placeholder pour le résultat attendu — il deviendra animé doré pulsant. "
                "Tu pourras ensuite appeler `chalkboard_reveal` pour le remplir."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "parts": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Tokens à afficher (ex: ['2', '+', '3', '=', '?']). "
                                       "Opérateurs reconnus : + - × * ÷ / = < > ≤ ≥ ≠"
                    },
                },
                "required": ["parts"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "chalkboard_reveal",
            "description": (
                "Remplace le placeholder '?' affiché par la vraie valeur, AVEC animation : halo vert "
                "doux si `correct=true` (félicitations), halo ambré + petit shake si `correct=false` "
                "(douce indication d'erreur, JAMAIS de croix rouge — non agressif pour l'enfant). "
                "À appeler APRÈS `check_math` pour révéler le résultat conformément au verdict du tool."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "value": {"type": ["string", "number"],
                               "description": "La valeur à afficher (ex: 5)"},
                    "correct": {"type": "boolean",
                                 "description": "true = anim verte succès, false = anim ambrée erreur (doux)"},
                },
                "required": ["value", "correct"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "chalkboard_clear",
            "description": (
                "Efface le tableau (question + tokens) avec animation de sortie. "
                "À appeler entre 2 questions ou quand on change de sujet."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    # ── Extensions Phase 2.8 (15/05) ──
    {
        "type": "function",
        "function": {
            "name": "chalkboard_count",
            "description": (
                "Affiche N objets visuels identiques (pommes, étoiles, billes...) "
                "pour MATÉRIALISER un calcul. Ex: avant de poser '2+3', affiche "
                "count(n=2, symbol='🍎') puis count(n=3, symbol='🍎'). Aide concrète "
                "pour les jeunes enfants qui visualisent mieux 5 objets que '5'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "n": {"type": "integer",
                           "description": "Nombre d'objets à afficher (1-20)"},
                    "symbol": {"type": "string",
                                "description": "Emoji ou caractère à dupliquer (ex: '🍎', '⭐', '🐟')"},
                },
                "required": ["n"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "chalkboard_compare",
            "description": (
                "Affiche 2 valeurs côte à côte pour comparaison (2 planètes, 2 nombres, "
                "2 mots, 2 pays). Utile pour: 'Saturne 95 lunes / Terre 1 lune', "
                "'Paris capitale France / Londres capitale Angleterre'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "left": {"type": ["string", "number"],
                              "description": "Valeur de gauche"},
                    "right": {"type": ["string", "number"],
                               "description": "Valeur de droite"},
                    "label_left": {"type": "string",
                                    "description": "Étiquette de la colonne gauche (optionnel)"},
                    "label_right": {"type": "string",
                                     "description": "Étiquette de la colonne droite (optionnel)"},
                },
                "required": ["left", "right"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "chalkboard_progress",
            "description": (
                "Affiche une barre de progression d'exercice (ex: 'Question 2/5'). "
                "À appeler entre les questions d'une session quiz pour motiver l'enfant."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "current": {"type": "integer", "description": "Numéro de question actuel"},
                    "total": {"type": "integer", "description": "Nombre total de questions"},
                    "label": {"type": "string", "description": "Libellé optionnel (ex: 'Quiz maths')"},
                },
                "required": ["current", "total"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "chalkboard_celebrate",
            "description": (
                "Lance une animation confetti de fête (étoiles, paillettes) à l'écran. "
                "À appeler UNIQUEMENT après une vraie réussite (bonne réponse confirmée par check_math, "
                "fin de quiz, défi accompli). PAS pour décorer."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]


# Schema Ollama-compatible
EDUCATION_TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "check_math",
            "description": (
                "Vérifie la réponse de l'enfant à un calcul arithmétique. "
                "OBLIGATOIRE pour toute question d'addition/soustraction/multiplication/division "
                "que tu as posée à l'enfant. Tu DOIS appeler ce tool AVANT de juger la réponse, "
                "pour ne JAMAIS valider une fausse réponse. Retourne `correct: bool` + `expected` "
                "(vraie valeur) + `hint` (consigne pour ta réponse). Suis le `hint` à la lettre."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "Expression mathématique à vérifier (ex: '2+3', '7*8', '15-9'). "
                                       "Pas de variables, pas de fonctions, juste les opérateurs + - * /."
                    },
                    "child_answer": {
                        "type": ["string", "number"],
                        "description": "La réponse donnée par l'enfant (int, float, ou texte comme '5' ou 'cinq')"
                    },
                },
                "required": ["expression", "child_answer"],
            },
        },
    },
]
