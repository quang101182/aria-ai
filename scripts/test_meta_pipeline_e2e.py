# -*- coding: utf-8 -*-
"""Harness E2E pipeline — ProjetEduc v0.8.25

Teste le pipeline COMPLET serve.py via HTTP /api/chat :
  - meta_router doit court-circuiter les questions méta (source=meta_router)
  - Les questions normales (planet, continent, math) doivent passer au LLM
  - Pas de régression sur les hits / refus / mémoire

Prérequis : serveur ProjetEduc lancé sur 127.0.0.1:9100 (lancement auto).

Lit le stream SSE et vérifie :
  - done.source == 'meta_router' pour les questions méta
  - done.topic correct
  - final_text contient les mots-clés attendus
  - Pour questions non-méta : done.source != 'meta_router', tools appropriés
"""
from __future__ import annotations
import json, os, sys, time, http.client
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

HOST = "127.0.0.1"
PORT = 9100
TIMEOUT = 90

# Tests E2E : (user_text, locale, expected_source_meta?, topic_expected?, expect_keyword_in_final?)
TESTS = [
    # META — doivent passer par meta_router
    {"user": "Que sais-tu faire ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "capacites",
     "expect_text": "planètes"},
    {"user": "Comment je configure ma clé API ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "cle_api",
     "expect_text": "sk-ant"},
    {"user": "Comment je mets un mot de passe parent ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "mot_de_passe",
     "expect_text": "4"},
    {"user": "C'est quoi le budget cloud ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "budget",
     "expect_text": "dollar"},
    {"user": "Quels avatars sont disponibles ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "avatars",
     "expect_text": "quatre"},
    {"user": "Comment je crée un nouveau profil ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "profils",
     "expect_text": "Nouveau profil"},
    {"user": "Quelles langues tu parles ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "langues",
     "expect_text": "six"},
    {"user": "Comment je parle au micro ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "raccourcis",
     "expect_text": "Espace"},
    {"user": "Comment je fais pour voir l'Afrique ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "comment_continent",
     "expect_text": "Afrique"},
    {"user": "Comment je vois Saturne ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "comment_planete",
     "expect_text": "Saturne"},
    {"user": "Comment commencer un exercice de maths ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "comment_maths",
     "expect_text": "calcul"},
    {"user": "Tu te souviens de mon prénom ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "memoire_capa",
     "expect_text": "rappeler"},
    {"user": "Tu peux jouer de la musique ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "limite_musique",
     "expect_text": "musique"},
    {"user": "Tu peux me montrer une vidéo ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "limite_video",
     "expect_text": "vidéo"},
    {"user": "Tu vas sur internet ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "limite_internet",
     "expect_text": "internet"},
    {"user": "Tu vois cette photo ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "limite_image",
     "expect_text": "photo"},
    {"user": "Tu peux allumer la lumière du salon ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "limite_action_physique",
     "expect_text": "virtuel"},
    {"user": "Tu sais faire des marshmallows ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "limite_action_physique",
     "expect_text": "virtuel"},
    {"user": "Tu peux me montrer des planètes ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "feat_planete",
     "expect_text": "planètes"},
    {"user": "Tu connais la géographie ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "feat_geo",
     "expect_text": "continents"},
    {"user": "On peut faire des maths ensemble ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "feat_maths",
     "expect_text": "maths"},
    {"user": "Où sont les réglages ?", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "comment_settings",
     "expect_text": "roue"},
    {"user": "Je sais pas quoi faire, aide-moi", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "aide_generale",
     "expect_text": "planètes"},
    {"user": "Donne-moi des idées", "locale": "fr",
     "expect_source": "meta_router", "expect_topic": "aide_generale",
     "expect_text": "planètes"},

    # EN — sample
    {"user": "What can you do?", "locale": "en",
     "expect_source": "meta_router", "expect_topic": "capacites",
     "expect_text": "planets"},
    {"user": "How do I configure my API key?", "locale": "en",
     "expect_source": "meta_router", "expect_topic": "cle_api",
     "expect_text": "sk-ant"},
    {"user": "Can you play music?", "locale": "en",
     "expect_source": "meta_router", "expect_topic": "limite_musique",
     "expect_text": "music"},

    # NON-META — doivent passer au LLM (source != meta_router)
    {"user": "Montre la Terre", "locale": "fr",
     "expect_source_NOT": "meta_router",
     "expect_tool_in_pipeline": "focus_planet"},
    {"user": "Je m'appelle Léo", "locale": "fr",
     "expect_source_NOT": "meta_router"},
    {"user": "Raconte-moi l'histoire de la musique", "locale": "fr",
     "expect_source_NOT": "meta_router"},  # ne doit PAS matcher limite_musique
    {"user": "Combien font 2 + 3 ?", "locale": "fr",
     "expect_source_NOT": "meta_router"},
]


def post_chat(user_text: str, locale: str = "fr"):
    """POST /api/chat, parse le stream SSE, retourne dict d'events."""
    payload = {
        "profile_id": "test_meta_e2e",  # profil isolé
        "profile_name": "author",
        "avatar_name": "Aria",
        "locale": locale,
        "messages": [{"role": "user", "content": user_text}],
    }
    body = json.dumps(payload).encode("utf-8")
    conn = http.client.HTTPConnection(HOST, PORT, timeout=TIMEOUT)
    conn.request("POST", "/api/chat", body=body,
                 headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    if resp.status != 200:
        err = resp.read().decode("utf-8", errors="replace")
        conn.close()
        return {"_http_error": resp.status, "_body": err}

    events = []
    buf = b""
    while True:
        chunk = resp.read(4096)
        if not chunk:
            break
        buf += chunk
        # Parse SSE : lignes "data: <json>" séparées par \n\n
        while b"\n\n" in buf:
            head, buf = buf.split(b"\n\n", 1)
            for line in head.split(b"\n"):
                line = line.strip()
                if line.startswith(b"data:"):
                    try:
                        data = json.loads(line[5:].decode("utf-8").strip())
                        events.append(data)
                    except Exception:
                        pass
        # break sur done event
        if any(e.get("type") == "done" for e in events):
            break
    conn.close()
    return {"events": events}


def score_test(test, result):
    if "_http_error" in result:
        return {"ok": False, "reasons": [f"HTTP {result['_http_error']}: {result.get('_body','')[:200]}"]}
    events = result.get("events", [])
    if not events:
        return {"ok": False, "reasons": ["aucun event SSE reçu"]}
    done = next((e for e in events if e.get("type") == "done"), None)
    if not done:
        return {"ok": False, "reasons": ["pas de done event"]}

    reasons = []
    ok = True

    # source check
    src = done.get("source")
    if test.get("expect_source"):
        if src != test["expect_source"]:
            ok = False
            reasons.append(f"source={src!r} attendu {test['expect_source']!r}")
    if test.get("expect_source_NOT"):
        if src == test["expect_source_NOT"]:
            ok = False
            reasons.append(f"source={src!r} ne doit PAS être {test['expect_source_NOT']!r}")

    # topic check
    if test.get("expect_topic"):
        if done.get("topic") != test["expect_topic"]:
            ok = False
            reasons.append(f"topic={done.get('topic')!r} attendu {test['expect_topic']!r}")

    # text check (mot-clé dans final_text — case sensitive pour les noms propres)
    if test.get("expect_text"):
        ft = done.get("final_text", "")
        if test["expect_text"] not in ft:
            ok = False
            reasons.append(f"texte sans {test['expect_text']!r}: {ft[:120]}…")

    # tool présent (uniquement si attendu en pipeline non-meta)
    if test.get("expect_tool_in_pipeline"):
        tools_found = [e for e in events if e.get("type") == "tool_call"
                       and e.get("name") == test["expect_tool_in_pipeline"]]
        if not tools_found:
            ok = False
            reasons.append(f"tool {test['expect_tool_in_pipeline']!r} non vu dans events")

    return {"ok": ok, "reasons": reasons, "source": src, "topic": done.get("topic"),
            "final_text": done.get("final_text", "")[:200]}


def main():
    print(f"[harness-e2e] {len(TESTS)} tests via http://{HOST}:{PORT}/api/chat")
    # Ping
    try:
        conn = http.client.HTTPConnection(HOST, PORT, timeout=3)
        conn.request("GET", "/api/avatars")
        r = conn.getresponse()
        print(f"  [ping] /api/avatars → {r.status}")
        r.read()
        conn.close()
    except Exception as e:
        print(f"  [ping ERREUR] serveur injoignable : {e}")
        print(f"  Lance d'abord : python scripts/serve.py")
        return 1

    results = []
    scores = {"ok": 0, "ko": 0}
    for i, t in enumerate(TESTS, 1):
        print(f"\n[{i:02d}/{len(TESTS)}] [{t['locale']}] {t['user']}")
        r = post_chat(t["user"], t["locale"])
        s = score_test(t, r)
        if s["ok"]:
            scores["ok"] += 1
            mark = "OK"
        else:
            scores["ko"] += 1
            mark = "KO"
        print(f"  [{mark}] src={s.get('source')!r} topic={s.get('topic')!r}")
        if s.get("final_text"):
            print(f"  text: {s['final_text']}")
        if s.get("reasons"):
            print(f"  reasons: {s['reasons']}")
        results.append({"test": t, "score": s})
    total = scores["ok"] + scores["ko"]
    pct = round(scores["ok"] * 100.0 / max(1, total), 1)
    print("\n" + "=" * 60)
    print(f"E2E SCORE : {scores['ok']}/{total} = {pct}%")
    ts = time.strftime("%Y%m%d_%H%M%S")
    out = Path(__file__).resolve().parent.parent / "tests" / "audits" / f"meta_pipeline_e2e_{ts}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"score": scores, "pct": pct, "results": results},
                  f, ensure_ascii=False, indent=2)
    print(f"Log: {out}")
    return 0 if scores["ko"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
