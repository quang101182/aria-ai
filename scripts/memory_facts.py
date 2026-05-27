# -*- coding: utf-8 -*-
"""ProjetEduc — memory_facts multi-profil (port allégé de Jarvis v1.6.18+v1.24.0).

Adaptations vs Jarvis :
- Storage par profile_id : data/memory/{profile_id}.json (1 fichier par enfant).
- Pas de sentence-transformers (Jaccard pur pour V0, le port ST viendra Phase 3.5).
- Pas de temporal_anchors (skip pour V0 jeune public, à voir Phase 6+).
- 5 tools exposés au LLM via Ollama : remember/update/recall/forget/forget_facts.
- Le profile_id n'est JAMAIS exposé au LLM : injecté backend-side au dispatch.

Pattern (suivi à la lettre depuis jarvis/backend/memory_facts.py) :
- Dédup sémantique Jaccard 0.5 + préfixe 25 chars identique → UPDATE au lieu de doublon
- Cap 200 facts par profil
- Tags limités à 8, 30 chars chacun
- Fact max 1500 chars
- ID fact = f{ts_secondes}{4_hex} (anti-collision intra-seconde)
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta
from pathlib import Path

# v0.5.3 — Étape 3 refacto : stockage délégué à store.MemoryStore (ABC + LocalJson impl).
# Le métier ne touche plus aux paths/JSON — il consomme load(pid) / save(pid, mem).
from store import set_memory_root as _store_set_memory_root, get_default_memory_store as _store_get

_MAX_FACTS = 200

# ====================================================================
# Dédup Jaccard (identique Jarvis v1.6.18)
# ====================================================================
_FACTS_STOPWORDS = frozenset({
    "le", "la", "les", "de", "du", "des", "un", "une", "et", "ou", "à", "au",
    "aux", "en", "dans", "sur", "pour", "par", "avec", "sans", "sous", "que",
    "qui", "quoi", "ce", "cette", "ces", "se", "sa", "son", "ses", "il",
    "elle", "ils", "elles", "tu", "vous", "nous", "je", "ne", "pas", "est",
    "the", "of", "and", "to", "in", "is", "for", "on", "with", "as", "by",
    "be", "are", "was", "this", "that", "it", "or", "an", "but", "from",
    "puis", "alors", "donc", "car", "mais", "ainsi", "très", "plus", "moins",
    "utilisateur", "user", "enfant",
})
_FACTS_SIMILARITY_THRESHOLD = 0.5


def _significant_words(text: str) -> set[str]:
    if not text:
        return set()
    tokens = re.findall(r"[\wÀ-ÿ]+", text.lower(), flags=re.UNICODE)
    return {t for t in tokens if len(t) > 2 and t not in _FACTS_STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _is_similar(a: str, b: str) -> bool:
    if not a or not b:
        return False
    al, bl = a.strip().lower(), b.strip().lower()
    if len(al) > 8 and al[:25] == bl[:25]:
        return True
    return _jaccard(_significant_words(a), _significant_words(b)) >= _FACTS_SIMILARITY_THRESHOLD


def _score(query: str, fact: dict) -> float:
    """Score [0, 1] = Jaccard + substring boost + tag boost."""
    if not query or not fact:
        return 0.0
    fact_text = (fact.get("fact") or "").strip()
    if not fact_text:
        return 0.0
    q_lower = query.lower().strip()
    jaccard = _jaccard(_significant_words(query), _significant_words(fact_text))
    substr_boost = 0.3 if q_lower and q_lower in fact_text.lower() else 0.0
    tag_boost = 0.0
    for tag in (fact.get("tags") or []):
        if tag and str(tag).lower() in q_lower:
            tag_boost = min(0.4, tag_boost + 0.2)
    return min(1.0, jaccard + substr_boost + tag_boost)


# ====================================================================
# Storage par profil (délégué à store.MemoryStore depuis v0.5.3)
# ====================================================================
def set_memory_root(root: Path) -> None:
    """Initialise le MemoryStore par défaut avec ce root. Compat API v0.5.2."""
    _store_set_memory_root(Path(root))


# Pseudo-id utilisé par le front quand le profil actif = Invité/Guest.
# Aucune persistance pour cet ID : remember = no-op, recall = vide.
GUEST_PROFILE_ID = "__guest__"


def _is_guest(profile_id: str) -> bool:
    """True si on ne doit ni lire ni écrire de mémoire pour ce profil."""
    return (profile_id or "").strip() == GUEST_PROFILE_ID


def _load(profile_id: str) -> dict:
    return _store_get().load(profile_id)


def _save(profile_id: str, mem: dict) -> None:
    _store_get().save(profile_id, mem)


# ====================================================================
# 5 Tools LLM
# ====================================================================
# v0.8.21 — Auto-remember backend pour combler la limite Qwen 7B Q4
# (audit 18/05 : Qwen 7B ne déclenche jamais remember_fact proactivement même avec
# règle stricte dans le prompt). Détecte 4 patterns courants user et appelle
# tool_remember_fact directement avant le call LLM.
import re as _re_auto

_AUTO_REMEMBER_PATTERNS_FR = [
    # Prénom — "Je m'appelle X", "Mon nom c'est X" (PAS "je suis en CE2" → on exclut "en/le/la")
    (_re_auto.compile(r"(?:je\s+m['e\u2019]appelle|mon\s+(?:pr[ée]nom|nom)\s+(?:c['e\u2019]est|est))\s+([A-ZÉÈÊÀÂÔÎÛÇ][\wéèêàâôîûç\-]{1,30})\b", _re_auto.IGNORECASE),
     "prénom", lambda m: f"L'enfant s'appelle {m.group(1).strip().title()}"
                          if m.group(1).strip().lower() not in {"en", "le", "la", "l", "un", "une"}
                          else ""),
    # Âge — "J'ai N ans"
    (_re_auto.compile(r"\bj['e]?\s*ai\s+(\d{1,2})\s+ans?\b", _re_auto.IGNORECASE),
     "âge", lambda m: f"L'enfant a {m.group(1)} ans"),
    # Goût animal/objet — "J'adore/J'aime/J'kiff X" + capture la raison si presente.
    # v0.8.25 — Avant : {2,40} qui tronquait au milieu de la raison (bug observe :
    # "L'enfant aime beaucoup foot parce que mon papa m emmene voir de..." coupe a 40 chars).
    # Apres : capture jusqu'a ponctuation forte ou fin de phrase (non-greedy, max 180).
    (_re_auto.compile(r"\bj['e\u2019]?\s*(?:adore|aime\s+(?:beaucoup|trop)?|kiff[e]?|raffole\s+de)\s+(?:les?|la|l['e\u2019]\s*|des?)?\s*([\w\-'\u2019 ,àâäçéèêëîïôöùûüÿ]{2,180}?)(?:[.!?\n](?:\s|$)|$|\s+Et\s+je\b|\s+Mais\b|\s+Tu\s+peux\b)", _re_auto.IGNORECASE),
     "goût", lambda m: f"L'enfant aime beaucoup {m.group(1).strip().rstrip(' ,.;:')}"),
    # École — "Je suis en CE2 / CM1 / 6e", "Je vais à l'école X"
    (_re_auto.compile(r"\bje\s+suis\s+en\s+([CMP][PCEM][12]|6[eè]me|5[eè]me|4[eè]me|3[eè]me|seconde|premi[èe]re|terminale)\b", _re_auto.IGNORECASE),
     "école", lambda m: f"L'enfant est en {m.group(1).upper()}"),
]
_AUTO_REMEMBER_PATTERNS_EN = [
    (_re_auto.compile(r"\bmy\s+name\s+is\s+([A-Z][\w\-]{1,30})\b", _re_auto.IGNORECASE),
     "name", lambda m: f"Child's name is {m.group(1).strip().title()}"),
    (_re_auto.compile(r"\bi\s*['’]?\s*m\s+(\d{1,2})\s*(?:years?\s+old)?\b", _re_auto.IGNORECASE),
     "age", lambda m: f"Child is {m.group(1)} years old"),
    (_re_auto.compile(r"\bi\s+(?:love|like|adore|enjoy)\s+([\w\- ]{2,40})", _re_auto.IGNORECASE),
     "likes", lambda m: f"Child likes {m.group(1).strip()}"),
]


def auto_remember_from_user_text(profile_id: str, user_text: str, locale: str = "fr") -> list[dict]:
    """v0.8.21 — Auto-remember backend : appelle remember_fact pour les patterns
    courants que Qwen 7B Q4 rate. Retourne la liste des facts saved pour
    émission SSE optionnelle vers le frontend.

    Sécurité : skip si guest, max 3 facts/appel, fact trimé à 200 chars.
    """
    if _is_guest(profile_id) or not user_text:
        return []
    patterns = _AUTO_REMEMBER_PATTERNS_EN if locale == "en" else _AUTO_REMEMBER_PATTERNS_FR
    saved = []
    for rx, tag, builder in patterns:
        m = rx.search(user_text)
        if not m:
            continue
        try:
            fact_text = builder(m)[:200]
        except Exception:
            continue
        if not fact_text:
            continue
        result = tool_remember_fact(profile_id, fact_text, tags=[tag])
        if result.get("saved"):
            saved.append({"fact": fact_text, "tags": [tag], "via": "auto_backend"})
        if len(saved) >= 3:
            break
    return saved


def tool_remember_fact(profile_id: str, fact: str, tags=None) -> dict:
    if _is_guest(profile_id):
        return {"saved": False, "action": "skipped_guest",
                "msg": "Mode invité : la mémoire n'est pas conservée. Demande à l'enfant de créer un profil."}
    fact = (fact or "").strip()
    if not fact:
        return {"saved": False, "error": "fact vide"}
    if len(fact) > 1500:
        return {"saved": False, "error": "fact trop long (max 1500)"}
    if tags is None:
        tags = []
    if not isinstance(tags, list):
        tags = [str(tags)]
    tags = [str(t).lower().strip()[:30] for t in tags if str(t).strip()][:8]

    mem = _load(profile_id)
    facts = mem.get("facts", [])
    fact_lower = fact.lower()
    now_dt = datetime.now()
    now = now_dt.isoformat(timespec="seconds")
    # v0.6.1 — SRS Sprint 2B : next_review = J+1, interval=1, ease=2.5 (SM-2 init)
    next_review_init = (now_dt + timedelta(days=1)).isoformat(timespec="seconds")

    # 1. Doublon strict → bump ts + reschedule review
    for f in facts:
        if (f.get("fact") or "").lower() == fact_lower:
            f["ts"] = now
            f["tags"] = sorted(set(f.get("tags") or []) | set(tags))[:8]
            f["next_review"] = next_review_init
            f.setdefault("interval_days", 1)
            f.setdefault("ease_factor", 2.5)
            _save(profile_id, mem)
            return {"saved": False, "action": "duplicate", "id": f.get("id")}

    # 2. Dédup sémantique → UPDATE
    for f in facts:
        old = f.get("fact") or ""
        if _is_similar(old, fact):
            f["fact"] = fact
            f["ts"] = now
            f["tags"] = sorted(set(f.get("tags") or []) | set(tags))[:8]
            f["next_review"] = next_review_init
            f.setdefault("interval_days", 1)
            f.setdefault("ease_factor", 2.5)
            _save(profile_id, mem)
            return {"saved": True, "action": "updated", "id": f.get("id"), "previous": old}

    # 3. Nouveau fact (cap 200) — SRS initialisé
    if len(facts) >= _MAX_FACTS:
        facts = facts[1:]
    new_id = f"f{int(now_dt.timestamp())}{secrets.token_hex(2)}"
    existing = {f.get("id") for f in facts}
    while new_id in existing:
        new_id = f"f{int(now_dt.timestamp())}{secrets.token_hex(2)}"
    facts.append({
        "id": new_id, "fact": fact, "tags": tags, "ts": now,
        "next_review": next_review_init,
        "interval_days": 1,
        "ease_factor": 2.5,
        "review_count": 0,
    })
    mem["facts"] = facts
    _save(profile_id, mem)
    return {"saved": True, "action": "created", "id": new_id, "total": len(facts)}


def tool_update_fact(profile_id: str, fact_id: str, new_text: str, tags=None) -> dict:
    if _is_guest(profile_id):
        return {"ok": False, "action": "skipped_guest"}
    fact_id = (fact_id or "").strip()
    new_text = (new_text or "").strip()
    if not fact_id or not new_text:
        return {"ok": False, "error": "id ou texte vide"}
    if len(new_text) > 1500:
        return {"ok": False, "error": "texte trop long"}
    mem = _load(profile_id)
    for f in mem.get("facts", []):
        if f.get("id") == fact_id:
            prev = f.get("fact", "")
            f["fact"] = new_text
            f["ts"] = datetime.now().isoformat(timespec="seconds")
            if tags is not None:
                if not isinstance(tags, list):
                    tags = [str(tags)]
                new_tags = {str(t).lower().strip()[:30] for t in tags if str(t).strip()}
                f["tags"] = sorted(set(f.get("tags") or []) | new_tags)[:8]
            _save(profile_id, mem)
            return {"ok": True, "id": fact_id, "previous": prev, "current": new_text}
    return {"ok": False, "error": f"id '{fact_id}' introuvable"}


def _bump_srs(f: dict) -> None:
    """Mise à jour SM-2 simplifiée au rappel d'un fact (Sprint 2B v0.6.1).
    Pas de qualité de rappel exposée par le LLM → on traite comme "rappel correct moyen".
    """
    interval = float(f.get("interval_days", 1) or 1)
    ease = float(f.get("ease_factor", 2.5) or 2.5)
    review_count = int(f.get("review_count", 0) or 0) + 1
    # Étapes SM-2 : J+1 → J+6 → puis interval * ease
    if review_count == 1:
        next_interval = 1
    elif review_count == 2:
        next_interval = 6
    else:
        next_interval = max(1, min(180, int(interval * ease)))
    f["interval_days"] = next_interval
    f["review_count"] = review_count
    f["last_reviewed"] = datetime.now().isoformat(timespec="seconds")
    f["next_review"] = (datetime.now() + timedelta(days=next_interval)).isoformat(timespec="seconds")


def tool_recall_facts(profile_id: str, tags=None, query: str = "", k: int = 8,
                       min_score: float = 0.10) -> dict:
    if _is_guest(profile_id):
        return {"count": 0, "facts": [], "action": "skipped_guest"}
    mem = _load(profile_id)
    facts = mem.get("facts", [])
    if tags:
        if not isinstance(tags, list):
            tags = [tags]
        tag_set = {str(t).lower().strip() for t in tags}
        facts = [f for f in facts if any(t in tag_set for t in (f.get("tags") or []))]

    # v0.6.1 — Sprint 2B : boost SRS pour les facts dus à revoir
    now_iso = datetime.now().isoformat(timespec="seconds")
    def _srs_boost(f: dict) -> float:
        nr = f.get("next_review")
        if not nr:
            return 0.0
        return 0.25 if nr <= now_iso else 0.0  # +0.25 boost si dû

    if query and query.strip():
        scored = []
        for f in facts:
            s = _score(query, f) + _srs_boost(f)
            if s >= float(min_score):
                scored.append((s, f))
        scored.sort(key=lambda x: x[0], reverse=True)
        result = []
        for s, f in scored[:max(1, int(k))]:
            _bump_srs(f)  # planifie le prochain rappel
            fc = dict(f)
            fc["_score"] = round(float(s), 3)
            result.append(fc)
        if result:
            _save(profile_id, mem)
        return {"count": len(result), "facts": result, "mode": "lexical_srs",
                "total_scanned": len(facts)}
    return {"count": len(facts[-50:]), "facts": facts[-50:]}


def tool_forget_fact(profile_id: str, fact_id: str) -> dict:
    if _is_guest(profile_id):
        return {"forgot": False, "action": "skipped_guest"}
    fact_id = (fact_id or "").strip()
    if not fact_id:
        return {"forgot": False, "error": "id vide"}
    mem = _load(profile_id)
    before = len(mem.get("facts", []))
    mem["facts"] = [f for f in mem.get("facts", []) if f.get("id") != fact_id]
    after = len(mem["facts"])
    if before == after:
        return {"forgot": False, "error": f"id '{fact_id}' introuvable"}
    _save(profile_id, mem)
    return {"forgot": True, "id": fact_id, "remaining": after}


def tool_forget_facts(profile_id: str, tags=None, substr: str = "", ids=None) -> dict:
    if _is_guest(profile_id):
        return {"ok": False, "action": "skipped_guest"}
    if tags is None and not substr and ids is None:
        return {"ok": False, "error": "au moins 1 critère requis"}
    if tags is not None and not isinstance(tags, list):
        tags = [tags]
    if ids is not None and not isinstance(ids, list):
        ids = [ids]
    tag_set = {str(t).lower().strip() for t in (tags or [])}
    id_set = {str(i).strip() for i in (ids or [])}
    substr_lower = (substr or "").lower().strip()
    mem = _load(profile_id)
    removed, kept = [], []
    for f in mem.get("facts", []):
        match = (
            (id_set and f.get("id") in id_set) or
            (tag_set and any(t in tag_set for t in (f.get("tags") or []))) or
            (substr_lower and substr_lower in (f.get("fact") or "").lower())
        )
        if match:
            removed.append(f.get("id"))
        else:
            kept.append(f)
    mem["facts"] = kept
    _save(profile_id, mem)
    return {"ok": True, "removed": len(removed), "ids": removed, "remaining": len(kept)}


# ====================================================================
# Tools schema Ollama (sans profile_id — injecté backend-side)
# ====================================================================
TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "remember_fact",
            "description": (
                "Mémorise un fait important sur l'enfant pour les futures conversations "
                "(prénom, âge, école, intérêts, matières préférées, animal, frères/sœurs, "
                "objectifs). Utilise SEULEMENT si l'enfant te dit quelque chose qui mérite "
                "d'être retenu sur la longue durée. PAS pour des choses éphémères."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fact": {"type": "string", "description": "Le fait à mémoriser (1 phrase courte, max 1500 chars)"},
                    "tags": {"type": "array", "items": {"type": "string"},
                             "description": "2-4 mots-clés pour retrouver (ex: ['prénom'], ['école'], ['animal'])"},
                },
                "required": ["fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall_facts",
            "description": (
                "Recherche dans la mémoire de l'enfant ce que tu as déjà appris sur lui. "
                "Utilise quand tu as besoin de personnaliser une réponse (ex: si on parle "
                "d'animaux et que tu te souviens qu'il a un chat). N'appelle PAS systématiquement."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Mot ou phrase à chercher"},
                    "tags": {"type": "array", "items": {"type": "string"},
                             "description": "Filtre par tags"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "focus_planet",
            "description": (
                "OBLIGATOIRE : affiche et zoome sur une planète, la Lune ou le Soleil dans "
                "la scène cosmos. Appelle TOUJOURS ce tool dès qu'un enfant exprime l'envie de "
                "voir / découvrir / explorer un objet astronomique, AVANT toute réponse parlée. "
                "Verbes déclencheurs (non-exhaustifs) : montre, montre-moi, affiche, fais-voir, "
                "je veux voir, regarde, c'est quoi, parle-moi de, explique-moi, zoome sur, "
                "approche de, découvre, voyage vers, emmène-moi sur. Même 'et la Terre ?' suffit. "
                "Désambiguïsation : Terre/Moon/Sun = TOUJOURS focus_planet, JAMAIS focus_continent. "
                "Exemples : 'Montre la Terre' → name='earth'. 'Zoome sur la Lune' → name='moon'. "
                "'Je veux voir le Soleil' → name='sun'. N'attends pas que l'enfant précise."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": [
                        "mercury", "venus", "earth", "mars", "jupiter",
                        "saturn", "uranus", "neptune", "moon", "sun",
                    ], "description": "Nom anglais (planet ID)"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "focus_continent",
            "description": (
                "OBLIGATOIRE : affiche la mappemonde / carte du monde et zoome sur un continent. "
                "Appelle TOUJOURS ce tool dès qu'un enfant demande de voir / découvrir / explorer "
                "un continent, un pays, une région du monde, OU la carte/mappemonde/planisphère/"
                "globe terrestre en général. Verbes déclencheurs : montre, montre-moi, affiche, "
                "où se trouve, c'est où, parle-moi de, explique-moi, zoome sur, voyage vers. "
                "MAPPING PAYS → CONTINENT (obligatoire) : France/Espagne/Italie/Allemagne/UK/etc. "
                "→ 'europe' · Maroc/Sénégal/Égypte/Nigéria/Afrique du Sud/etc. → 'africa' · "
                "Chine/Japon/Inde/Vietnam/Russie/etc. → 'asia' · USA/Canada/Mexique/Brésil/etc. "
                "→ 'americas' · Australie/Nouvelle-Zélande/etc. → 'oceania'. "
                "POUR 'carte du monde' / 'mappemonde' / 'globe' / 'planisphère' SANS continent "
                "précis → utilise 'europe' par défaut (l'enfant pourra ensuite naviguer). "
                "DÉSAMBIGUÏSATION : 'Terre/Lune/Soleil' SANS mot 'carte/pays/continent/monde' = "
                "focus_planet. AVEC contexte géo ('carte de la Terre', 'globe terrestre') = "
                "focus_continent. Exemples : 'Montre l'Afrique' → name='africa'. 'Où est la "
                "France ?' → name='europe'. 'Carte du monde' → name='europe'. 'Globe terrestre' "
                "→ name='europe'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": [
                        "europe", "africa", "asia", "americas", "oceania",
                    ], "description": "Nom anglais du continent"},
                },
                "required": ["name"],
            },
        },
    },
]
