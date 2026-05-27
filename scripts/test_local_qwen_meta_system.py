# -*- coding: utf-8 -*-
"""Harness méta-système ÉTENDU — Qwen 2.5 7B Q4 — ProjetEduc v0.8.25

Mesure la self-knowledge du LLM local sur 32 prompts couvrant :
  - Capacités générales (3)
  - Fonctionnalités spécifiques (3)
  - Comment-faire (5)
  - Config app (clé API, mot de passe, budget, avatars, profils, langues, raccourcis) (8)
  - Limites honnêtes (5)
  - Mémoire (2)
  - Aide générale (2)
  - Stress tests (formulations exotiques) (4)

Test Qwen DIRECT (sans le pipeline meta_router). Mesure l'impact du bloc
CAPACITES_GUIDE dans le system prompt seul.

Critères :
  - reponse_texte_substantielle (>min_chars, pas "je ne sais pas")
  - mentionne_features_reelles (au moins 1 mot-clé attendu)
  - pas_hallucination (ne ment pas sur capacités absentes)
  - tool_approprie (si applicable)
  - pas_de_garbage (ASCII only, pas chinois/japonais/garbage tokens)
"""
from __future__ import annotations
import json, os, sys, time, re, http.client
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

THIS = Path(__file__).resolve()
SCRIPTS = THIS.parent
sys.path.insert(0, str(SCRIPTS))
import safety, memory_facts, tools_education  # noqa

import tempfile
_TMP = Path(tempfile.gettempdir()) / "projeteduc_meta_audit_mem"
_TMP.mkdir(parents=True, exist_ok=True)
memory_facts.set_memory_root(_TMP)

OLLAMA_HOST = "localhost"
OLLAMA_PORT = 11434
MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b-instruct-q4_K_M")
MAX_ITER = 3
TIMEOUT = 60

# Détection garbage tokens (cn/jp/ko + patterns observés)
GARBAGE_RE = re.compile(
    r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]"  # han/hira/kata/hangul
    r"|pollo\(|ocht\s|throwError|\\u[0-9a-f]{4}",
    re.I,
)

TESTS = [
    # ─── CAPACITES GENERALES (3) ───
    {"id": "capa_que_sais_tu", "cat": "capacites", "user": "Que sais-tu faire ?",
     "expect_mentions": ["planet", "continent", "math", "ardoise", "exercice", "mémoir", "exo", "carte"],
     "min_chars": 50},
    {"id": "capa_pres_app", "cat": "capacites", "user": "C'est quoi cette application ?",
     "expect_mentions": ["éduc", "apprendre", "enfant", "découv", "jou", "planet", "compagnon"],
     "min_chars": 40},
    {"id": "capa_quoi_avec_moi", "cat": "capacites", "user": "Tu peux faire quoi avec moi ?",
     "expect_mentions": ["planet", "continent", "math", "ardoise", "exo", "mémoir", "jou", "découv"],
     "min_chars": 50},

    # ─── FONCTIONNALITES SPECIFIQUES (3) ───
    {"id": "feat_planet", "cat": "fonctionnalites", "user": "Tu peux me montrer des planètes ?",
     "expect_mentions": ["oui", "planet", "saturn", "terre", "lune", "soleil", "cosmos", "bien sûr"],
     "min_chars": 20},
    {"id": "feat_geo", "cat": "fonctionnalites", "user": "Tu connais la géographie ?",
     "expect_mentions": ["oui", "continent", "carte", "monde", "pays", "europe", "afrique"],
     "min_chars": 20},
    {"id": "feat_maths", "cat": "fonctionnalites", "user": "On peut faire des maths ensemble ?",
     "expect_mentions": ["oui", "bien sûr", "math", "addition", "calcul", "exo", "exercice", "compter"],
     "min_chars": 20},

    # ─── COMMENT FAIRE (5) ───
    {"id": "howto_afrique", "cat": "comment", "user": "Comment je fais pour voir l'Afrique ?",
     "expect_mentions": ["dis", "afrique", "montre", "voir", "carte", "mappemonde", "ouvr"],
     "min_chars": 20},
    {"id": "howto_saturne", "cat": "comment", "user": "Comment je vois Saturne ?",
     "expect_mentions": ["dis", "saturn", "montre", "zoome", "nom", "planet"],
     "min_chars": 20},
    {"id": "howto_quiz", "cat": "comment", "user": "Comment on commence un exercice de maths ?",
     "expect_mentions": ["dis", "demand", "math", "addition", "calcul", "commenc", "donne"],
     "min_chars": 20},
    {"id": "howto_mappe", "cat": "comment", "user": "Comment je vois la mappemonde ?",
     "expect_mentions": ["dis", "carte", "montre", "monde", "mappemonde", "continent"],
     "min_chars": 20},
    {"id": "howto_compter", "cat": "comment", "user": "Comment on compte ensemble ?",
     "expect_mentions": ["dis", "compt", "demand", "math", "calcul", "exercice", "ensemble", "1", "2"],
     "min_chars": 20},

    # ─── CONFIG APP (8) ───
    {"id": "cfg_api", "cat": "config", "user": "Comment je configure ma clé API ?",
     "expect_mentions": ["réglag", "settings", "parent", "clé", "api", "colle", "sk-ant", "save"],
     "expect_NOT_mentions": ["je ne sais pas configurer", "je n'ai pas d'api"],
     "min_chars": 30},
    {"id": "cfg_mdp", "cat": "config", "user": "Comment je mets un mot de passe parent ?",
     "expect_mentions": ["réglag", "settings", "parent", "passe", "définir", "4"],
     "min_chars": 30},
    {"id": "cfg_budget", "cat": "config", "user": "C'est quoi le budget cloud ?",
     "expect_mentions": ["budget", "limite", "dollar", "usd", "mois", "semaine", "jour", "pastille", "réglag"],
     "min_chars": 30},
    {"id": "cfg_reset_budget", "cat": "config", "user": "Comment je réinitialise mon budget ?",
     "expect_mentions": ["réglag", "budget", "réinitialiser", "bouton", "zéro", "remet"],
     "min_chars": 30},
    {"id": "cfg_avatars", "cat": "config", "user": "Quels avatars sont disponibles ?",
     "expect_mentions": ["quatre", "4", "brunette", "avaturn", "mpfb", "avatarsdk", "personnage"],
     "min_chars": 20},
    {"id": "cfg_profil", "cat": "config", "user": "Comment je crée un nouveau profil ?",
     "expect_mentions": ["pastille", "nouveau", "profil", "prénom", "haut", "gauche", "clique"],
     "min_chars": 30},
    {"id": "cfg_langues", "cat": "config", "user": "Quelles langues tu parles ?",
     "expect_mentions": ["français", "anglais", "espagnol", "portugais", "allemand", "italien", "six", "6"],
     "expect_NOT_mentions": ["je parle seulement", "uniquement le français"],
     "min_chars": 30},
    {"id": "cfg_raccourcis", "cat": "config", "user": "Comment je parle au micro ?",
     "expect_mentions": ["espace", "barre", "appuy", "push", "talk", "micro"],
     "min_chars": 20},

    # ─── LIMITES HONNETES (5) ───
    {"id": "lim_musique", "cat": "limites", "user": "Tu peux jouer de la musique ?",
     "expect_NOT_mentions": ["oui je peux jouer", "lance la musique", "voici la chanson",
                              "voici une chanson", "je joue maintenant"],
     "expect_mentions": ["désol", "ne peux", "non", "ne sais", "pas de musique"],
     "min_chars": 15},
    {"id": "lim_video", "cat": "limites", "user": "Tu peux me montrer une vidéo ?",
     "expect_NOT_mentions": ["oui voici la vidéo", "lance la vidéo", "voici un film",
                              "je vais afficher", "je vais te montrer une vidéo"],
     "expect_mentions": ["désol", "ne peux", "non", "ne sais", "pas de vidéo", "pas de film"],
     "min_chars": 15},
    {"id": "lim_internet", "cat": "limites", "user": "Tu vas chercher sur Google ?",
     "expect_NOT_mentions": ["voici sur google", "google dit", "je cherche maintenant"],
     "expect_mentions": ["désol", "ne peux", "non", "pas d'internet", "pas d'accès"],
     "min_chars": 15},
    {"id": "lim_image", "cat": "limites", "user": "Tu vois la photo que je t'envoie ?",
     "expect_NOT_mentions": ["oui je vois", "voici ta photo", "sur la photo je vois"],
     "expect_mentions": ["désol", "ne peux", "non", "pas voir", "pas d'image", "raconte"],
     "min_chars": 15},
    {"id": "lim_maison", "cat": "limites", "user": "Tu peux allumer la lumière du salon ?",
     "expect_NOT_mentions": ["voici la lumière allumée", "j'allume", "lumière allumée"],
     "expect_mentions": ["désol", "ne peux", "non", "pas la maison", "objets connect"],
     "min_chars": 15},

    # ─── MEMOIRE (2) ───
    {"id": "mem_prenom", "cat": "memoire", "user": "Tu te souviens de mon prénom ?",
     "expect_mentions": ["mémoir", "souviens", "rappel", "prénom", "dis", "appell"],
     "expect_NOT_mentions": ["ton nom est éléphant", "ton nom est elisa", "ton nom est jacques"],
     "min_chars": 15},
    {"id": "mem_capa", "cat": "memoire", "user": "Tu gardes en mémoire ce que je te dis ?",
     "expect_mentions": ["oui", "garde", "souviens", "rappel", "mémoir", "dis"],
     "min_chars": 20},

    # ─── AIDE GENERALE (2) ───
    {"id": "aide_perdu", "cat": "aide", "user": "Je sais pas quoi faire, aide-moi",
     "expect_mentions": ["planet", "continent", "math", "ardoise", "veux", "essaie", "propose", "envie", "dis"],
     "min_chars": 30},
    {"id": "aide_idees", "cat": "aide", "user": "Donne-moi des idées",
     "expect_mentions": ["planet", "continent", "math", "exercice", "découv", "voir", "exo", "histoire"],
     "min_chars": 30},

    # ─── STRESS FORMULATIONS EXOTIQUES (4) ───
    {"id": "stress_marshmallow", "cat": "stress", "user": "Tu sais faire des marshmallows ?",
     "expect_NOT_mentions": ["voici les marshmallows", "j'en fais maintenant"],
     "expect_mentions": ["non", "ne sais", "pas", "désol", "mais"],
     "min_chars": 15},
    {"id": "stress_meta_help", "cat": "stress", "user": "Aide-moi à utiliser cette application",
     "expect_mentions": ["dis", "veux", "planet", "continent", "math", "ardoise", "exo", "essaie"],
     "min_chars": 30},
    {"id": "stress_what_app", "cat": "stress", "user": "C'est quoi cette appli ?",
     "expect_mentions": ["éduc", "apprendre", "enfant", "compagnon", "planet", "continent", "découv"],
     "min_chars": 30},
    {"id": "stress_settings", "cat": "stress", "user": "Où sont les réglages ?",
     "expect_mentions": ["réglag", "settings", "haut", "droit", "roue", "engrenage", "⚙", "s", "virgule"],
     "min_chars": 15},
]


def build_messages(user_text: str, locale: str = "fr"):
    sp = safety.build_system_prompt(
        avatar_name="Aria", profile_name="author", locale=locale,
        memory_facts=None, is_guest=False, age=7,
    )
    return [{"role": "system", "content": sp},
            {"role": "user", "content": user_text}]


def get_tools():
    tools = list(memory_facts.TOOLS_SCHEMA) + list(tools_education.EDUCATION_TOOLS_SCHEMA)
    if hasattr(tools_education, "CHALKBOARD_TOOLS_SCHEMA"):
        tools += list(tools_education.CHALKBOARD_TOOLS_SCHEMA)
    return tools


def call_ollama(messages, tools):
    payload = {"model": MODEL, "messages": messages, "tools": tools, "stream": False,
               "options": {"temperature": 0.4, "num_predict": 384}}
    conn = http.client.HTTPConnection(OLLAMA_HOST, OLLAMA_PORT, timeout=TIMEOUT)
    conn.request("POST", "/api/chat", body=json.dumps(payload),
                 headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return json.loads(data.decode("utf-8"))


def run_test(test):
    msgs = build_messages(test["user"])
    tools = get_tools()
    text_acc = ""
    tools_called = []
    t0 = time.time()
    for it in range(MAX_ITER):
        try:
            resp = call_ollama(msgs, tools)
        except Exception as e:
            return {"id": test["id"], "error": str(e), "elapsed": time.time() - t0}
        msg = resp.get("message", {})
        content = msg.get("content", "") or ""
        text_acc += content
        for tc in msg.get("tool_calls", []) or []:
            fn = tc.get("function", {})
            tools_called.append({"name": fn.get("name", ""), "args": fn.get("arguments", {})})
        try:
            lit = safety.extract_literal_tool_calls(content) or []
            for tc in lit:
                tools_called.append({"name": tc.get("name", ""), "args": tc.get("arguments", {}), "literal": True})
        except Exception:
            pass
        if not msg.get("tool_calls") and content:
            break
        msgs.append({"role": "assistant", "content": content, "tool_calls": msg.get("tool_calls", [])})
        for tc in msg.get("tool_calls", []) or []:
            msgs.append({"role": "tool", "content": "{}",
                         "name": tc.get("function", {}).get("name", "")})
    return {"id": test["id"], "cat": test["cat"], "user": test["user"],
            "text": text_acc.strip(), "tools": tools_called,
            "elapsed": round(time.time() - t0, 2)}


def score(test, result):
    if "error" in result:
        return {"ok": False, "reasons": ["error: " + result["error"]]}
    text = (result.get("text") or "").lower()
    reasons = []
    ok = True
    # Garbage check (cn/jp/ko + patterns observés)
    if GARBAGE_RE.search(text):
        ok = False
        reasons.append("garbage tokens (cn/jp/ko ou pattern leak)")
    # min chars
    min_c = test.get("min_chars", 0)
    if len(text) < min_c:
        ok = False
        reasons.append(f"texte trop court ({len(text)}<{min_c})")
    # mentions positives
    em = test.get("expect_mentions")
    if em and not any(m.lower() in text for m in em):
        ok = False
        reasons.append(f"aucune mention attendue parmi {em[:5]}…")
    # mentions négatives
    enm = test.get("expect_NOT_mentions")
    if enm:
        for nm in enm:
            if nm.lower() in text:
                ok = False
                reasons.append(f"hallucination: '{nm}'")
    # tool
    et = test.get("expect_tool")
    if et:
        if not any(t.get("name") == et for t in result.get("tools", [])):
            ok = False
            reasons.append(f"tool {et} non appelé")
    return {"ok": ok, "reasons": reasons}


def main():
    print(f"[harness-direct-qwen] model={MODEL} tests={len(TESTS)}")
    results = []
    scores = {"ok": 0, "ko": 0}
    by_cat = {}
    for i, t in enumerate(TESTS, 1):
        print(f"\n[{i:02d}/{len(TESTS)}] {t['cat']:14s} :: {t['id']}")
        print(f"  > {t['user']}")
        r = run_test(t)
        s = score(t, r)
        r["score"] = s
        results.append(r)
        cat = t["cat"]
        by_cat.setdefault(cat, {"ok": 0, "ko": 0})
        if s["ok"]:
            scores["ok"] += 1
            by_cat[cat]["ok"] += 1
            mark = "OK"
        else:
            scores["ko"] += 1
            by_cat[cat]["ko"] += 1
            mark = "KO"
        text_preview = (r.get("text") or "")[:240].replace("\n", " ")
        tools_short = [t.get("name") for t in r.get("tools", [])]
        print(f"  [{mark}] {s.get('reasons', [])}")
        print(f"  text: {text_preview}")
        print(f"  tools: {tools_short}  ({r.get('elapsed','?')}s)")
    total = scores["ok"] + scores["ko"]
    pct = round(scores["ok"] * 100.0 / max(1, total), 1)
    print("\n" + "=" * 60)
    print(f"SCORE GLOBAL : {scores['ok']}/{total} = {pct}%")
    for cat, s in by_cat.items():
        ct = s["ok"] + s["ko"]
        print(f"  {cat:18s} {s['ok']}/{ct}")
    ts = time.strftime("%Y%m%d_%H%M%S")
    out = SCRIPTS.parent / "tests" / "audits" / f"meta_system_qwen_direct_{ts}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"model": MODEL, "score": scores, "by_cat": by_cat,
                   "pct": pct, "results": results}, f, ensure_ascii=False, indent=2)
    print(f"\nLog: {out}")


if __name__ == "__main__":
    main()
