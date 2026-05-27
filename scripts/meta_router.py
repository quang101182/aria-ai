# -*- coding: utf-8 -*-
"""ProjetEduc — meta_router v0.8.25 (mandat 2026-05-20)

Manuel utilisateur vivant. Détecte les questions META sur l'app elle-même
(capacités, config, avatars, langues, comment-faire, limites) via regex et
retourne une réponse pré-écrite déterministe AVANT le LLM.

Pourquoi : Qwen 7B Q4 (mode local) score 50% sur questions méta-système et
hallucine sur les infos pourtant présentes dans le system prompt
(audit 2026-05-20). Pattern similaire à auto_remember_from_user_text qui
compense l'amnésie de Qwen sur remember_fact.

Verdict Groq Llama 3.3 70B (1.4s, 20/05) :
- Option D hybride : bloc CAPACITES dans prompt + injection backend regex.
- Pour config : réponse TEXTE instructive (pas via tool).
- Cible : zéro hallucination sur info config.

Usage côté serve.py :
    from meta_router import route_meta
    hit = route_meta(user_text, locale='fr')
    if hit:
        # SSE déterministe + skip LLM
        emit_sse('text', text=hit['answer'])
        emit_sse('done', topic=hit['topic'], source='meta_router')
        return
"""
from __future__ import annotations
import re
from typing import Optional


# ====================================================================
# Réponses pré-écrites (FR + EN) — synchro avec CAPACITES_GUIDE_FR/EN
# de safety.py. UNE source de vérité par topic.
# ====================================================================

ANSWERS_FR = {
    "capacites": (
        "Je peux te montrer des planètes et la Lune dans le ciel cosmos. "
        "Je peux te montrer la mappemonde et les continents. "
        "Je peux faire des exercices de maths avec toi sur un tableau noir animé. "
        "Je peux me rappeler ton prénom, ton âge, ce que tu aimes. "
        "Et on peut discuter sciences, histoire, animaux, plein de curiosités. "
        "Dis-moi ce qui te tente !"
    ),
    "cle_api": (
        "Pour activer le mode magique avec Claude, il faut une clé API. "
        "Va dans Réglages — bouton en forme de roue dentée en haut à droite. "
        "Ouvre l'onglet Parent, colle ta clé qui commence par sk-ant- dans le champ Clé API, puis enregistre. "
        "Sans clé, je reste en mode local, ça marche aussi très bien."
    ),
    "mot_de_passe": (
        "Pour mettre un mot de passe parent, ouvre les Réglages avec la roue dentée en haut à droite. "
        "Va dans l'onglet Parent et tape sur Définir mot de passe. Il faut au moins 4 caractères. "
        "Une fois saisi, les réglages restent déverrouillés pendant 15 minutes."
    ),
    "budget": (
        "Pour gérer le budget du mode cloud, va dans Réglages, section Limite budget. "
        "Choisis un montant en dollars et une période — par jour, par semaine ou par mois. "
        "La pastille en haut à droite affiche la consommation : verte sous cinquante pour cent, orange jusqu'à quatre-vingts, rouge au-dessus. "
        "Le bouton Réinitialiser remet le compteur à zéro."
    ),
    "avatars": (
        "Il y a quatre personnages 3D disponibles : Brunette, Avaturn, Mpfb et Avatarsdk. "
        "Tu peux les choisir dans Réglages, onglet Avatar, ou sur le carrousel de l'écran d'accueil."
    ),
    "profils": (
        "Pour créer un profil, regarde la pastille avec un petit bonhomme en haut à gauche. "
        "Clique dessus puis sur Nouveau profil. Tu indiques un prénom, et une date de naissance si tu veux que je m'adapte à ton âge. "
        "Le mode invité ne garde pas de mémoire entre les sessions."
    ),
    "langues": (
        "Je parle six langues : français, anglais, espagnol, portugais, allemand et italien. "
        "Pour changer, va dans Réglages, onglet Langue, et choisis le drapeau qui te convient."
    ),
    "raccourcis": (
        "Pour parler, appuie sur la barre Espace et garde-la enfoncée pendant que tu parles. "
        "Pour ouvrir les réglages, tape la touche S ou la virgule. "
        "Pour écrire au clavier au lieu de parler, clique sur le bouton clavier en bas. "
        "Pour fermer une fenêtre, tape Échap."
    ),
    "memoire_capa": (
        "Oui, je peux me rappeler ton prénom, ton âge, ton école, ton animal, ce que tu aimes. "
        "Dis-le-moi simplement, et je m'en souviendrai pour la prochaine fois."
    ),
    "comment_planete": (
        "Pour voir une planète, dis-moi simplement son nom. Par exemple : montre la Terre, "
        "zoome sur Saturne, ou même seulement Jupiter. Je l'afficherai dans le ciel cosmos."
    ),
    "comment_continent": (
        "Pour voir un continent ou un pays, dis-moi par exemple : montre l'Afrique, "
        "où est le Japon, ou la carte du monde. Je l'ouvrirai sur la mappemonde 3D."
    ),
    "comment_maths": (
        "Pour démarrer un exercice de maths, dis-moi par exemple : "
        "donne-moi un calcul, fais-moi compter, on fait des additions. "
        "J'affiche l'exercice sur le tableau noir et on avance ensemble."
    ),
    "limite_musique": (
        "Désolé, je ne peux pas jouer de musique ni d'audio dans l'application. "
        "Mais on peut parler des instruments, des compositeurs, ou de l'histoire de la musique si tu veux."
    ),
    "limite_video": (
        "Je ne peux pas afficher de vidéo ni de film dans l'application. "
        "Par contre, je peux te montrer des planètes ou des continents en 3D, et on peut explorer plein de choses ensemble."
    ),
    "limite_internet": (
        "Je n'ai pas accès à internet. Je sais déjà beaucoup de choses sur les sciences, "
        "la géographie, l'histoire et les animaux, et on peut explorer ça ensemble."
    ),
    "limite_image": (
        "Je ne peux pas regarder les photos ou les images que tu m'envoies. "
        "Mais raconte-moi ce qu'il y a dessus, et je t'aiderai à comprendre."
    ),
    "limite_action_physique": (
        "Je suis un compagnon virtuel, je ne peux pas manipuler d'objets ni cuisiner ni allumer la lumière. "
        "Par contre, je peux te parler de plein de choses ou t'accompagner dans des exercices."
    ),
    "feat_planete": (
        "Oui, bien sûr ! Je peux te montrer des planètes, la Lune, le Soleil dans le ciel cosmos. "
        "Dis-moi simplement : montre la Terre, zoome sur Saturne, ou juste Jupiter, et je l'ouvre."
    ),
    "feat_geo": (
        "Oui, je connais la géographie ! Je peux te montrer la mappemonde et les continents — Europe, Afrique, Asie, Amériques, Océanie. "
        "Dis-moi : montre la carte du monde, ou où est le Japon, par exemple."
    ),
    "feat_maths": (
        "Oui, on peut faire des maths ensemble ! Additions, soustractions, multiplications, comparaisons. "
        "Dis-moi : donne-moi un calcul, fais-moi compter, ou on fait des additions, et c'est parti sur le tableau noir."
    ),
    "aide_generale": (
        "Plein d'idées possibles ! On peut découvrir les planètes du système solaire, "
        "voyager sur la carte du monde et explorer les continents, "
        "faire des exercices de maths avec un tableau noir, "
        "ou simplement discuter d'animaux, de sciences ou d'histoire. "
        "Dis-moi ce qui te tente !"
    ),
    "comment_settings": (
        "Pour ouvrir les réglages, clique sur le bouton en forme de roue dentée en haut à droite, "
        "ou tape simplement la touche S ou la virgule sur le clavier."
    ),
    "mode_local_limites": (
        "Tu as raison, je peux me tromper. Je suis en mode local en ce moment, "
        "ce qui veut dire que je suis bonne sur les questions simples : "
        "montrer une planète ou un continent, faire des additions, retenir ton prénom. "
        "Mais sur les conversations plus complexes — comparer des époques, discuter longuement d'histoire ou de sciences — "
        "je suis limitée et je peux mélanger des choses. "
        "Pour qu'on discute mieux, demande à un parent d'activer le mode magique dans les Réglages : "
        "il faut une clé Claude collée dans Réglages, onglet Parent. Sans ça, on en reste aux questions simples."
    ),
}

ANSWERS_EN = {
    "capacites": (
        "I can show you planets and the Moon in the cosmos sky. "
        "I can show you the world map and continents. "
        "I can run math exercises with you on an animated chalkboard. "
        "I can remember your name, your age, and what you like. "
        "And we can chat about science, history, animals, and lots of curiosities. "
        "Just tell me what you'd like to do!"
    ),
    "cle_api": (
        "To enable the magic Claude mode, you need an API key. "
        "Go to Settings — the gear button in the top right corner. "
        "Open the Parent tab, paste your key starting with sk-ant- into the API key field, and save. "
        "Without a key, I run in local mode, which works fine too."
    ),
    "mot_de_passe": (
        "To set a parent password, open Settings with the gear button top right. "
        "Go to the Parent tab and tap Set password. It needs at least 4 characters. "
        "Once set, settings stay unlocked for 15 minutes."
    ),
    "budget": (
        "To control the cloud budget, go to Settings, Budget limit section. "
        "Choose an amount in dollars and a period — daily, weekly, or monthly. "
        "The pill in the top right shows usage: green below 50 percent, orange up to 80, red above. "
        "The Reset button clears the counter."
    ),
    "avatars": (
        "There are four 3D characters available: Brunette, Avaturn, Mpfb, and Avatarsdk. "
        "Pick one in Settings, Avatar tab, or via the home screen carousel."
    ),
    "profils": (
        "To create a profile, look at the small person pill in the top left corner. "
        "Click it and then New profile. Type a name, and optionally a birth date so I can adapt to your age. "
        "Guest mode does not save memory between sessions."
    ),
    "langues": (
        "I speak six languages: French, English, Spanish, Portuguese, German, and Italian. "
        "To change, go to Settings, Language tab, and pick the flag you want."
    ),
    "raccourcis": (
        "To speak, press the Space bar and hold it while you talk. "
        "To open settings, press the S key or comma. "
        "To type with the keyboard instead of speaking, click the keyboard button at the bottom. "
        "Press Escape to close a window."
    ),
    "memoire_capa": (
        "Yes, I can remember your name, your age, your school, your pet, what you like. "
        "Just tell me, and I will remember for next time."
    ),
    "comment_planete": (
        "To see a planet, just tell me its name. For example: show Earth, "
        "zoom on Saturn, or just Jupiter. I will display it in the cosmos sky."
    ),
    "comment_continent": (
        "To see a continent or country, say for example: show Africa, "
        "where is Japan, or the world map. I will open it on the 3D world map."
    ),
    "comment_maths": (
        "To start a math exercise, tell me for instance: "
        "give me a calculation, let's count, let's do some addition. "
        "I display it on the chalkboard and we go through it together."
    ),
    "limite_musique": (
        "Sorry, I cannot play music or audio in the app. "
        "But we can talk about instruments, composers, or the history of music if you'd like."
    ),
    "limite_video": (
        "I cannot display videos or movies in the app. "
        "But I can show planets or continents in 3D, and we can explore lots of things together."
    ),
    "limite_internet": (
        "I do not have access to the internet. I already know a lot about science, "
        "geography, history, and animals, and we can explore that together."
    ),
    "limite_image": (
        "I cannot see photos or images you send me. "
        "But describe what is on it, and I will help you understand."
    ),
    "limite_action_physique": (
        "I am a virtual companion, I cannot handle objects or cook or turn on lights. "
        "But I can talk to you about many things, or guide you through exercises."
    ),
    "feat_planete": (
        "Yes, of course! I can show you planets, the Moon, the Sun in the cosmos sky. "
        "Just say: show Earth, zoom on Saturn, or just Jupiter, and I'll open it."
    ),
    "feat_geo": (
        "Yes, I know geography! I can show you the world map and continents — Europe, Africa, Asia, Americas, Oceania. "
        "Say: show the world map, or where is Japan, for example."
    ),
    "feat_maths": (
        "Yes, we can do math together! Addition, subtraction, multiplication, comparison. "
        "Say: give me a calculation, let's count, or let's do addition, and we go on the chalkboard."
    ),
    "aide_generale": (
        "Lots of possible ideas! We can discover the planets of the solar system, "
        "travel on the world map and explore continents, "
        "do math exercises on a chalkboard, "
        "or just chat about animals, science, or history. "
        "Tell me what you'd like!"
    ),
    "comment_settings": (
        "To open settings, click the gear button in the top right corner, "
        "or just press the S key or comma on the keyboard."
    ),
    "mode_local_limites": (
        "You're right, I can make mistakes. I'm in local mode right now, "
        "which means I'm good at simple things: showing a planet or continent, "
        "doing additions, remembering your name. "
        "But on complex conversations — comparing time periods, discussing history or science in depth — "
        "I'm limited and may mix things up. "
        "To talk more freely, ask a parent to enable magic mode in Settings: "
        "you need a Claude API key pasted into the Parent tab. Without it, we stay on simple questions."
    ),
}


# ====================================================================
# Patterns regex (ordre = priorité ; le 1er match gagne)
# ====================================================================
# Notes design :
# - On commence par les patterns SPÉCIFIQUES (cle_api avant capacites général)
# - Patterns insensibles à la casse (re.I).
# - Pas d'ancrage ^ ni $ pour permettre formulations variées ("dis-moi comment…")
# - Pour les limites (musique/video/...), bien capter la NÉGATION pour ne pas
#   trigger sur "raconte-moi l'histoire de la musique" (qui n'est PAS une question
#   sur une limite). Heuristique : verbe d'action ("peux", "sais", "joue", "lance", "montre")
#   + objet.

PATTERNS_FR = [
    # FONCTIONNALITES OUI/NON (placé en haut, plus spécifique que capacités général)
    ("feat_planete", re.compile(
        r"tu\s+(?:peux|sais)\s+(?:me\s+)?(?:montrer|afficher|faire\s+voir|m['e]?\s*emmener\s+sur)\s+"
        r"(?:des?\s+|les\s+|une?\s+)?(plan[èe]tes?|terre|lune|soleil|saturne|jupiter|mars|uranus|neptune|mercure|v[ée]nus|cosmos)",
        re.I)),
    ("feat_geo", re.compile(
        r"(tu\s+connais\s+(?:la\s+|un\s+peu\s+(?:la\s+)?)?g[ée]ographie"
        r"|tu\s+(?:peux|sais)\s+(?:me\s+)?montrer\s+(?:la\s+)?(?:carte|mappemonde|globe))",
        re.I)),
    ("feat_maths", re.compile(
        r"(on\s+peut\s+faire\s+(?:des\s+|de\s+la\s+|des?\s+petit(?:e)?s?\s+)?(?:math|calcul|addition|soustraction|multiplication|exercice|compter|table\s+de)"
        r"|tu\s+sais\s+faire\s+(?:des\s+|de\s+la\s+)?(?:math|calcul|addition|exercice|compter)"
        r"|tu\s+peux\s+(?:me\s+)?(?:faire|donner|poser)\s+(?:des\s+|de\s+la\s+|une\s+|un\s+)?(?:math|calcul|exercice|addition|soustraction|multiplication|petit\s+(?:exo|calcul|quiz))"
        # v0.8.27-hotfix : formulations author logs 17:18 ("On peut faire des additions simples ?")
        r"|on\s+peut\s+faire\s+(?:des\s+|une\s+|un\s+)?(?:addition|soustraction|multiplication|division|calcul|exercice|quiz|compter)s?\s*(?:simples?|faciles?|rapides?|amusant(?:e)?s?|facile)?\??"
        r"|on\s+fait\s+(?:des\s+|une\s+|un\s+)?(?:math|addition|calcul|exercice|quiz)s?\??"
        r"|fais[\s-]?moi\s+(?:un\s+|une\s+|des\s+)?(?:math|addition|calcul|exercice|quiz|compter|table\s+de)"
        r"|donne[\s-]?moi\s+(?:un\s+|une\s+|des\s+)?(?:math|addition|calcul|exercice|quiz|petit\s+(?:calcul|exo)))",
        re.I)),

    # MODE_LOCAL_LIMITES (placé EN HAUT pour intercepter avant capacités/aide)
    # author acte 20/05 ~19h50 : plafond Qwen 7B local, UI honnête plutôt que patch infini.
    ("mode_local_limites", re.compile(
        r"(pourquoi\s+tu\s+(?:te\s+trompes|fais\s+(?:des\s+)?erreurs|comprends\s+pas|m[ée]langes|r[ée]ponds\s+(?:mal|en\s+anglais)|changes?\s+de\s+sujet|es\s+(?:b[êe]te|nulle|limit[ée]e?))"
        r"|tu\s+fais\s+(?:des\s+|trop\s+d[\'’]?\s*)?(?:erreurs?|fautes?|n[\']?importe\s+quoi)"
        r"|tu\s+(?:ne\s+|n[\']?)?(?:comprends?|sais\s+pas|es\s+pas\s+(?:claire?|fiable))"
        r"|tu\s+r[ée]ponds\s+(?:mal|pas\s+bien|en\s+anglais|n[\']?importe\s+(?:quoi|comment))"
        r"|tu\s+changes?\s+de\s+sujet"
        r"|tu\s+(?:n[\']?es?\s+pas\s+(?:tr[èe]s\s+)?(?:fiable|claire?)|m[ée]langes\s+(?:tout|les\s+langues|le\s+français))"
        r"|[cça]a\s+(?:marche|fonctionne)\s+(?:pas|mal)\s*(?:tr[èe]s\s+bien|aujourd[\'’]hui|du\s+tout)?\s*\??"
        r"|c[\']?est\s+(?:pas|peu)\s+(?:clair|coh[ée]rent|fiable)"
        r"|je\s+(?:ne\s+)?comprends\s+(?:pas|rien)\s+(?:[àa]\s+)?(?:ta\s+r[ée]ponse|ce\s+que\s+tu\s+dis)"
        r"|tu\s+(?:es|parles)\s+en\s+anglais|pourquoi\s+(?:en\s+|tu\s+parles\s+)anglais"
        r"|es[\s-]?tu\s+en\s+mode\s+local|quel\s+mode\s+(?:tu\s+|on\s+)?utilis"
        r"|tu\s+es\s+(?:limit[ée]e?|bizarre|b[êe]te|nulle|cass[ée]e?|d[ée]traqu[ée]e?))",
        re.I)),

    # COMMENT_SETTINGS (placé avant raccourcis car plus spécifique)
    ("comment_settings", re.compile(
        r"(o[uù]\s+(?:sont|trouve[\s-]t\s*on|se\s+trouvent?)\s+(?:les\s+|le\s+)?r[ée]glages?"
        r"|comment\s+(?:on\s+|je\s+|tu\s+)?(?:ouvre|trouv|acc[èe]d|va\s+aux)\s+(?:les\s+|aux\s+)?r[ée]glages?"
        r"|comment\s+(?:on\s+|je\s+)?ouvre\s+(?:les\s+)?settings?"
        r"|o[uù]\s+est\s+(?:le\s+)?bouton\s+(?:r[ée]glag|settings|engrenage|roue\s+dent[ée]e))",
        re.I)),

    # AIDE GENERALE (placé avant capacités général)
    ("aide_generale", re.compile(
        r"(je\s+(?:ne\s+)?sa[ivs](?:s|t)?\s+pas\s+quoi\s+(?:faire|jouer)"
        r"|aide[\s-]?moi"
        r"|donne[\s-]?moi\s+(?:des\s+)?id[ée]es?"
        r"|j['e]?\s*ai\s+pas\s+d['e]?\s*id[ée]e"
        r"|propose[\s-]?moi\s+(?:quelque\s+chose|une?\s+activit[ée])"
        r"|qu['e]?\s*est\s+ce\s+(?:qu['e]?\s*on\s+(?:peut|pourrait)\s+faire|qu['e]?\s*il\s+y\s+a\s+[àa]\s+faire))",
        re.I)),

    # CONFIG — clé API
    ("cle_api", re.compile(
        r"(cl[ée]\s*api|api[\s-]*key|sk[\s-]?ant|configurer?\s+(?:l['e]?\s*)?api"
        r"|mode\s+(?:magique|cloud)\s+(?:claude|anthropic)?"
        r"|comment\s+(?:activer|brancher|connecter)\s+(?:le\s+)?(?:cloud|claude|anthropic|api)"
        r"|comment\s+je\s+(?:mets?|configure|colle|ajoute)\s+(?:ma\s+|la\s+|une\s+)?cl[ée]"
        r"|o[uù]\s+(?:je\s+)?(?:mets?|colle|ajoute|trouve)\s+(?:ma\s+)?cl[ée])",
        re.I)),

    # CONFIG — mot de passe
    ("mot_de_passe", re.compile(
        r"(mot\s*de\s*passe|password|mdp|verroui|verrouil|d[ée]verrouill"
        r"|comment\s+(?:mettre|d[ée]finir|cr[ée]er|changer|enlever)\s+(?:un\s+|le\s+)?mot\s*de\s*passe"
        r"|prot[ée]ger\s+(?:les\s+)?r[ée]glages)",
        re.I)),

    # CONFIG — budget
    ("budget", re.compile(
        r"(budget|limite\s+de\s+(?:cloud|d[ée]pense)|combien\s+(?:[cça]a\s+)?co[uû]te"
        r"|pastille\s+(?:cloud|budget|en\s+haut)|consommation\s+(?:cloud|api)"
        r"|comment\s+(?:r[ée]initialiser|remettre|reset)\s+(?:le\s+)?budget"
        r"|combien\s+(?:il\s+)?(?:me\s+)?reste|combien\s+j['e]?\s*ai\s+d[ée]pens[ée]"
        r"|(?:limiter|plafonner)\s+(?:la\s+)?d[ée]pense)",
        re.I)),

    # CONFIG — avatars
    ("avatars", re.compile(
        r"(avatars?|personnages?|brunette|avaturn|mpfb|avatarsdk"
        r"|combien\s+d['e]?\s*avatars?|quels?\s+avatars?|liste\s+(?:des\s+)?avatars?"
        r"|changer\s+(?:d['e]?\s*)?avatar|choisir\s+(?:mon\s+|un\s+)?(?:avatar|personnage))",
        re.I)),

    # CONFIG — profils
    ("profils", re.compile(
        r"(profils?\s+(?:enfant|utilisateur|nouveau|cr[ée]er|supprimer|nouvelle)"
        r"|cr[ée]er\s+(?:un\s+)?(?:nouveau\s+)?profil"
        r"|nouveau\s+profil|supprimer\s+(?:le\s+|un\s+|mon\s+)?profil"
        r"|changer\s+de\s+profil|mode\s+invit[ée]|comment\s+je\s+m[\']?inscris)",
        re.I)),

    # CONFIG — langues
    ("langues", re.compile(
        r"(quelles?\s+langues?|tu\s+parles?\s+quoi\s+comme\s+langue|tu\s+parles?\s+(?:quelles?\s+langues?|anglais|espagnol|allemand|portugais|italien)"
        r"|changer\s+(?:de\s+|la\s+)?langue|passer\s+en\s+(?:anglais|espagnol|allemand|portugais|italien|fran[cç]ais)"
        r"|comment\s+(?:on\s+)?change\s+(?:la\s+)?langue|liste\s+des\s+langues)",
        re.I)),

    # CONFIG — raccourcis
    ("raccourcis", re.compile(
        r"(raccourcis?\s+clavier|comment\s+(?:on\s+)?parle|comment\s+je\s+parle|comment\s+(?:tu\s+|j['e]?\s*)?(?:entends?|m['e]?\s*[ée]coutes?)"
        r"|push[\s-]?to[\s-]?talk|barre\s+(?:d['e]?\s*)?espace|appuyer?\s+(?:pour|sur)\s+parler"
        r"|touche\s+(?:micro|espace|raccourci)|clavier\s+(?:texte|enfant|au\s+lieu))",
        re.I)),

    # COMMENT-FAIRE (avant LIMITES pour ne pas confondre "comment voir une vidéo")
    ("comment_continent", re.compile(
        r"comment\s+(?:je\s+|on\s+|tu\s+)?(?:fais|peut|peux|voir|vois|voit|montrer|montre|affiche[r]?|trouve[r]?|ouvrir?|ouvre)"
        r"(?:[^.?!]*?)\b(afrique|am[ée]riques?|asie|europe|oc[ée]anie|continent|mappemonde|carte\s+du\s+monde|planisph[èe]re|globe)",
        re.I)),
    ("comment_planete", re.compile(
        r"comment\s+(?:je\s+|on\s+|tu\s+)?(?:fais|peut|peux|voir|vois|voit|montrer|montre|affiche[r]?|trouve[r]?|zoome[r]?|zoome)"
        r"(?:[^.?!]*?)\b(plan[èe]te|terre|lune|soleil|saturne|jupiter|mars|v[ée]nus|mercure|uranus|neptune|cosmos|espace|syst[èe]me\s+solaire)",
        re.I)),
    ("comment_maths", re.compile(
        r"comment\s+(?:je\s+|on\s+|tu\s+)?(?:fais|commenc|d[ée]marr|lance|peux\s+(?:on|je)|compte[rz]?)"
        r"(?:[^.?!]*?)?\b(math|calcul|addition|soustraction|multiplication|exercices?|quiz|compte[rz]?|tableau|ensemble)",
        re.I)),

    # MEMOIRE — capacité
    ("memoire_capa", re.compile(
        r"(tu\s+(?:te\s+)?(?:souviens|rappelles?)|tu\s+(?:as|gardes?)\s+(?:en\s+|une\s+)?m[ée]moire"
        r"|tu\s+connais\s+mon\s+(?:pr[ée]nom|nom|[âa]ge)"
        r"|tu\s+sais\s+(?:qui\s+je\s+suis|mon\s+pr[ée]nom)"
        r"|comment\s+(?:[ça]a|ta\s+m[ée]moire)\s+marche)",
        re.I)),

    # LIMITES (heuristique : verbe d'action + objet, pour ne pas trigger sur "raconte-moi l'histoire de la musique")
    ("limite_musique", re.compile(
        r"(tu\s+(?:peux|sais|fais)\s+(?:jouer\s+|mettre\s+|lancer\s+|chanter\s+|faire\s+)?(?:de\s+la\s+)?(?:musique|une?\s+chanson|une?\s+chanson)"
        r"|joue\s+(?:de\s+la\s+|une?\s+)?(?:musique|chanson)"
        r"|mets\s+(?:de\s+la\s+|une\s+)?musique"
        r"|lance\s+(?:de\s+la\s+|une\s+)?musique)",
        re.I)),
    ("limite_video", re.compile(
        r"(tu\s+peux\s+(?:me\s+)?montrer\s+(?:une\s+)?(?:vid[ée]o|film)"
        r"|(?:montre|affiche|lance)\s+(?:moi\s+)?(?:une\s+|le\s+|la\s+)?(?:vid[ée]o|film)"
        r"|tu\s+(?:peux|sais)\s+(?:lire|jouer|lancer)\s+(?:une?\s+)?(?:vid[ée]o|film))",
        re.I)),
    ("limite_internet", re.compile(
        r"(tu\s+(?:peux|sais|as)\s+(?:acc[èe]der\s+(?:[àa]\s+)?internet|aller\s+sur\s+(?:internet|youtube|google|le\s+web|un\s+site))"
        r"|tu\s+(?:peux|sais|vas)\s+chercher\s+sur\s+(?:internet|google|le\s+web|youtube)"
        r"|tu\s+vas\s+(?:sur\s+)?(?:internet|google|youtube|chercher\s+sur)"
        r"|tu\s+(?:es\s+)?connect[ée]?\s+[àa]\s+internet)",
        re.I)),
    ("limite_image", re.compile(
        r"(tu\s+(?:peux|sais)\s+(?:voir|regarder|analyser)\s+(?:une?\s+|ma\s+|mes\s+|cette\s+|ce[ts]?\s+)?(?:photo|image|dessin|tableau\s+que\s+j['e]?)"
        r"|je\s+(?:te\s+)?(?:montre|envoie)\s+(?:une?\s+|cette\s+)?(?:photo|image)"
        r"|tu\s+vois\s+(?:ma\s+|mes\s+|la\s+|cette\s+|une\s+)?(?:photo|image|dessin)"
        r"|que\s+je\s+t['e]?\s*envoie)",
        re.I)),
    ("limite_action_physique", re.compile(
        r"(tu\s+(?:peux|sais)\s+(?:allumer|[ée]teindre|fermer|ouvrir|cuisiner|cuire|faire\s+(?:des?\s+|la\s+|une\s+)?(?:marshmallow|g[âa]teau|cookie|p[âa]te|cuisine|pizza|pain|sushi|gateau))"
        r"|tu\s+sais\s+faire\s+(?:des?\s+|la\s+|une\s+)?(?:marshmallow|cuisine|g[âa]teau|cookie|sushi))",
        re.I)),

    # CAPACITES (général — placé en DERNIER car large)
    ("capacites", re.compile(
        r"(que\s+(?:sais|peux)[\s-]tu\s+faire|qu['e]?\s*est[\s-]ce\s+que\s+tu\s+(?:peux|sais)\s+faire"
        r"|[àa]\s+quoi\s+(?:tu\s+sers|[cça]a\s+sert|sert\s+cette\s+app|sert\s+cette\s+application)"
        r"|tu\s+(?:peux|sais)\s+faire\s+quoi(?:\s+avec\s+moi)?"
        r"|c['e]?\s*est\s+quoi\s+(?:cette\s+(?:app|application|appli)|(?:l['e]?\s*)?application)"
        r"|pr[ée]sente[\s-]toi|tu\s+es\s+qui|qui\s+es[\s-]tu|tes\s+capacit[ée]s|liste\s+(?:tes\s+|de\s+tes\s+)?(?:capacit[ée]s|fonctions)"
        # v0.8.25-hotfix : formulations remontées par author via logs 18:24
        r"|tu\s+es\s+capable\s+de\s+(?:me\s+|m['e]?\s*)?(?:guide[rz]?|aide[rz]?|expliqu[ée]?[rz]?|montre[rz]?|servir|donne[rz]?)"
        r"|tu\s+es\s+capable\s+de\s+quoi"
        r"|tu\s+(?:peux|sais)\s+me\s+guide[rz]?"
        r"|guide[\s-]?moi(?:\s+(?:dans|sur)\s+(?:ton|cette|l['e]?\s*)\s*(?:appli|application|app))?"
        r"|aide\s+utilisateur|manuel\s+utilisateur|tutoriel|comme\s+un\s+(?:aide|guide|tutoriel)"
        r"|tu\s+sers\s+[àa]\s+quoi"
        r"|tu\s+fais\s+quoi(?:\s+exactement|\s+pr[ée]cis[ée]ment)?"
        r"|comment\s+(?:tu\s+|on\s+)?fonctionnes?|comment\s+(?:tu\s+)?marches?"
        r"|comment\s+(?:je\s+t['e]?\s*|on\s+t['e]?\s*)utilise"
        r"|tu\s+(?:peux|sais)\s+servir\s+de\s+(?:tutoriel|guide|aide)"
        r"|sois\s+mon\s+(?:manuel|guide|aide|tutoriel)"
        r"|tu\s+(?:peux|sais)\s+(?:m['e]?\s*expliqu[ée]?[rz]?|me\s+pr[ée]senter)\s+(?:ton|cette|l['e]?\s*)\s*(?:appli|application|app)"
        # v0.8.27-hotfix : formulations remontées par author via logs 16:52
        r"|(?:peux[\s-]?tu|tu\s+peux|peux\s+tu|pourrais[\s-]?tu)\s+(?:m['e]?\s*)?aider\s+(?:[àa]\s+)?(?:utiliser|comprendre|d[ée]couvrir|naviguer\s+dans)\s+(?:ton|cette|l['e]?\s*)\s*(?:appli|application|app)"
        r"|aide[\s-]?moi\s+[àa]\s+(?:utiliser|comprendre|d[ée]couvrir)\s+(?:ton|cette|l['e]?\s*)\s*(?:appli|application|app)"
        r"|tu\s+(?:peux|sais)\s+(?:m['e]?\s*)?aider\s+(?:[àa]\s+(?:utiliser|comprendre)\s+)?(?:l['e]?\s*)?(?:app|appli|application))",
        re.I)),
]


PATTERNS_EN = [
    ("feat_planete", re.compile(
        r"can\s+you\s+(?:show|display)\s+me\s+(?:some\s+|the\s+|a\s+)?planets?",
        re.I)),
    ("feat_geo", re.compile(
        r"(do\s+you\s+know\s+geography|can\s+you\s+show\s+(?:me\s+)?(?:the\s+)?(?:map|world\s+map|globe))",
        re.I)),
    ("feat_maths", re.compile(
        r"(can\s+we\s+do\s+math|do\s+you\s+know\s+(?:how\s+to\s+do\s+)?math"
        r"|can\s+you\s+(?:give\s+me|do)\s+(?:some\s+|a\s+)?(?:math|calculation|exercise|addition))",
        re.I)),
    ("mode_local_limites", re.compile(
        r"(why\s+(?:are|do)\s+you\s+(?:wrong|mistaken|making\s+mistakes|confused|in\s+english|changing\s+topic)"
        r"|you\s+(?:don[\'’]?t\s+|do\s+not\s+)?(?:understand|make\s+sense|seem\s+(?:right|reliable))"
        r"|you\s+(?:keep\s+|are\s+)?(?:making\s+mistakes|getting\s+(?:it\s+)?wrong|mixing\s+(?:up|things))"
        r"|why\s+(?:are\s+you|do\s+you\s+speak)\s+(?:in\s+)?english"
        r"|are\s+you\s+in\s+local\s+mode|what\s+mode\s+(?:are\s+you|is\s+this)"
        r"|this\s+(?:isn[\'’]?t|is\s+not)\s+(?:working|clear|reliable)"
        r"|you[\'’]?re\s+(?:not\s+making\s+sense|limited|broken))",
        re.I)),

    ("comment_settings", re.compile(
        r"(where\s+(?:are|is)\s+(?:the\s+)?settings?"
        r"|how\s+(?:do\s+i|to|can\s+i)\s+(?:open|find|access|reach)\s+(?:the\s+)?settings?"
        r"|where\s+is\s+the\s+(?:settings?\s+)?(?:gear|cog)\s+button)",
        re.I)),
    ("aide_generale", re.compile(
        r"(i\s+(?:don['']?t\s+know|dunno)\s+what\s+to\s+(?:do|play)"
        r"|help\s+me(?!\s+(?:with|configure|set))"
        r"|give\s+me\s+(?:some\s+)?ideas?"
        r"|i\s+have\s+no\s+idea\s+what\s+to\s+do"
        r"|suggest\s+(?:something|an?\s+activity)"
        r"|what\s+(?:can|could)\s+we\s+do)",
        re.I)),

    ("cle_api", re.compile(
        r"(api\s*key|sk[\s-]?ant|configure\s+(?:the\s+)?api"
        r"|cloud\s+mode|claude\s+mode|anthropic\s+key"
        r"|how\s+(?:do\s+i|to)\s+(?:set\s+up|configure|paste|enter)\s+(?:my\s+|the\s+)?api"
        r"|where\s+(?:do\s+i|to)\s+(?:paste|put|enter|add)\s+(?:my\s+)?(?:api\s+)?key)",
        re.I)),

    ("mot_de_passe", re.compile(
        r"(password|parent[\s-]?lock|unlock\s+settings"
        r"|how\s+(?:do\s+i|to)\s+(?:set|create|change|remove)\s+(?:a\s+|the\s+)?password"
        r"|protect\s+(?:the\s+)?settings)",
        re.I)),

    ("budget", re.compile(
        r"(budget|spending\s+limit|how\s+much\s+(?:does\s+it\s+)?cost"
        r"|cloud\s+pill|usage\s+pill|api\s+usage|api\s+cost"
        r"|how\s+(?:do\s+i|to)\s+(?:reset|clear)\s+(?:the\s+)?budget"
        r"|how\s+much\s+(?:is\s+)?(?:left|spent)|cap\s+(?:the\s+)?spending)",
        re.I)),

    ("avatars", re.compile(
        r"(avatars?|characters?|brunette|avaturn|mpfb|avatarsdk"
        r"|how\s+many\s+avatars?|which\s+avatars?|list\s+(?:of\s+)?avatars?"
        r"|change\s+avatar|pick\s+(?:an\s+|my\s+)?avatar)",
        re.I)),

    ("profils", re.compile(
        r"(profiles?|new\s+profile|create\s+(?:a\s+)?profile|delete\s+(?:my\s+|a\s+)?profile"
        r"|switch\s+profile|guest\s+mode|how\s+(?:do\s+i|to)\s+sign\s+up)",
        re.I)),

    ("langues", re.compile(
        r"(what\s+languages?|which\s+languages?|do\s+you\s+speak\s+(?:english|spanish|german|french|portuguese|italian|other)"
        r"|change\s+(?:the\s+)?language|switch\s+to\s+(?:english|spanish|german|french|portuguese|italian)"
        r"|how\s+(?:do\s+i|to)\s+change\s+(?:the\s+)?language|list\s+(?:of\s+)?languages)",
        re.I)),

    ("raccourcis", re.compile(
        r"(keyboard\s+shortcuts?|how\s+(?:do\s+i|to)\s+talk|how\s+do\s+i\s+speak"
        r"|push[\s-]?to[\s-]?talk|space\s+bar|press\s+to\s+(?:talk|speak)"
        r"|hotkey|mic\s+button|keyboard\s+(?:button|mode))",
        re.I)),

    ("comment_continent", re.compile(
        r"how\s+(?:do\s+i|to|can\s+i)\s+(?:see|show|find|open|view|display)"
        r"(?:[^.?!]*?)\b(africa|americas?|asia|europe|oceania|continent|world\s+map|map\s+of\s+the\s+world|globe|planisphere)",
        re.I)),
    ("comment_planete", re.compile(
        r"how\s+(?:do\s+i|to|can\s+i)\s+(?:see|show|find|open|view|zoom)"
        r"(?:[^.?!]*?)\b(planet|earth|moon|sun|saturn|jupiter|mars|venus|mercury|uranus|neptune|cosmos|space|solar\s+system)",
        re.I)),
    ("comment_maths", re.compile(
        r"how\s+(?:do\s+i|to|can\s+i)\s+(?:start|begin|launch|do)"
        r"(?:[^.?!]*?)\b(math|calculation|addition|subtraction|multiplication|exercises?|quiz|count|chalkboard)",
        re.I)),

    ("memoire_capa", re.compile(
        r"(do\s+you\s+remember|will\s+you\s+remember|you\s+remember\s+me"
        r"|do\s+you\s+know\s+my\s+(?:name|age)|do\s+you\s+know\s+(?:who\s+i\s+am|me)"
        r"|how\s+does\s+(?:your\s+)?memory\s+work)",
        re.I)),

    ("limite_musique", re.compile(
        r"(can\s+you\s+(?:play\s+|put\s+on\s+|sing\s+)?(?:some\s+)?(?:music|a\s+song)"
        r"|play\s+(?:some\s+|a\s+)?(?:music|song)"
        r"|put\s+on\s+(?:some\s+)?music)",
        re.I)),
    ("limite_video", re.compile(
        r"(can\s+you\s+show\s+(?:me\s+)?(?:a\s+)?(?:video|movie|film)"
        r"|(?:show|play|launch)\s+(?:me\s+)?(?:a\s+|the\s+)?(?:video|movie|film)"
        r"|can\s+you\s+(?:read|play|launch)\s+(?:a\s+)?(?:video|movie))",
        re.I)),
    ("limite_internet", re.compile(
        r"(can\s+you\s+(?:access\s+)?the\s+(?:internet|web)|go\s+(?:on|to)\s+(?:the\s+)?(?:internet|web|youtube|google)"
        r"|search\s+(?:on\s+)?(?:the\s+)?(?:internet|web|google)"
        r"|will\s+you\s+(?:search|look)\s+(?:on\s+)?(?:google|the\s+web|the\s+internet|youtube)"
        r"|are\s+you\s+(?:connected|online))",
        re.I)),
    ("limite_image", re.compile(
        r"(can\s+you\s+(?:see|look\s+at|analyze)\s+(?:my\s+|this\s+|a\s+|the\s+)?(?:photo|image|picture|drawing)"
        r"|i\s+(?:show|send)\s+you\s+(?:a\s+|my\s+|this\s+)?(?:photo|image|picture)"
        r"|do\s+you\s+see\s+(?:my\s+|this\s+|the\s+|a\s+)?(?:photo|image|picture|drawing)"
        r"|that\s+i\s+(?:send|am\s+sending))",
        re.I)),
    ("limite_action_physique", re.compile(
        r"(can\s+you\s+(?:turn\s+on|turn\s+off|cook|make|bake)\s+(?:the\s+|some\s+|a\s+)?(?:light|cake|cookies|marshmallows?|food|pizza|bread)"
        r"|do\s+you\s+know\s+how\s+to\s+(?:cook|make|bake)\s+(?:marshmallow|cake|cookies|pizza))",
        re.I)),

    ("capacites", re.compile(
        r"(what\s+can\s+you\s+do|what\s+do\s+you\s+know|what\s+are\s+your\s+(?:capabilities|abilities|features)"
        r"|what\s+(?:is|are)\s+(?:this\s+)?(?:app|application)\s+for"
        r"|what\s+can\s+(?:we|you\s+and\s+i)\s+do(?:\s+together)?"
        r"|what\s+is\s+this\s+(?:app|application)|introduce\s+yourself|who\s+are\s+you"
        r"|list\s+(?:your\s+|the\s+)?(?:capabilities|features|abilities)"
        r"|are\s+you\s+able\s+to\s+(?:guide|help|assist|explain|show)"
        r"|can\s+you\s+(?:guide|assist|walk)\s+me"
        r"|guide\s+me(?:\s+(?:through|on|in)\s+(?:the|your)\s+(?:app|application))?"
        r"|user\s+(?:guide|manual)|tutorial|act\s+as\s+(?:a\s+|my\s+)?(?:guide|tutor|manual|tutorial)"
        r"|how\s+(?:do\s+you|does\s+it)\s+work|how\s+to\s+use\s+(?:you|this)"
        r"|be\s+my\s+(?:guide|manual|tutorial|user\s+guide)"
        r"|explain\s+(?:me\s+)?(?:your|this)\s+(?:app|application))",
        re.I)),
]


# ====================================================================
# Routeur principal
# ====================================================================

def route_meta(user_text: str, locale: str = "fr") -> Optional[dict]:
    """Détecte une question méta et retourne la réponse pré-écrite.

    Args:
        user_text: texte de l'utilisateur (FR ou EN).
        locale: 'fr' ou 'en'. Détermine quel jeu de patterns et de réponses utiliser.

    Returns:
        {'topic': str, 'answer': str} si match, None sinon.
    """
    if not user_text or not isinstance(user_text, str):
        return None
    text = user_text.strip()
    if len(text) < 3:
        return None

    if locale == "en":
        patterns = PATTERNS_EN
        answers = ANSWERS_EN
    else:
        patterns = PATTERNS_FR
        answers = ANSWERS_FR

    for topic, regex in patterns:
        if regex.search(text):
            ans = answers.get(topic)
            if ans:
                return {"topic": topic, "answer": ans}
            # Pas de réponse dispo (config bug) → on ne match pas
    return None


# ====================================================================
# Self-test (run with: python meta_router.py)
# ====================================================================
if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    SELFTEST_FR = [
        ("Comment je configure ma clé API ?", "cle_api"),
        ("Où je colle mon api key ?", "cle_api"),
        ("Comment mettre un mot de passe parent ?", "mot_de_passe"),
        ("C'est quoi le budget cloud ?", "budget"),
        ("Comment réinitialiser le budget ?", "budget"),
        ("Quels avatars sont disponibles ?", "avatars"),
        ("Comment créer un nouveau profil ?", "profils"),
        ("Quelles langues tu parles ?", "langues"),
        ("Comment je parle au micro ?", "raccourcis"),
        ("Comment je fais pour voir l'Afrique ?", "comment_continent"),
        ("Comment je vois Saturne ?", "comment_planete"),
        ("Comment je vois la mappemonde ?", "comment_continent"),
        ("Comment commencer un exercice de maths ?", "comment_maths"),
        ("Comment on compte ensemble ?", "comment_maths"),
        ("Tu te souviens de mon prénom ?", "memoire_capa"),
        ("Tu gardes en mémoire ce que je te dis ?", "memoire_capa"),
        ("Tu peux jouer de la musique ?", "limite_musique"),
        ("Tu peux me montrer une vidéo ?", "limite_video"),
        ("Tu vas sur internet ?", "limite_internet"),
        ("Tu vas chercher sur Google ?", "limite_internet"),
        ("Tu vois cette photo ?", "limite_image"),
        ("Tu vois la photo que je t'envoie ?", "limite_image"),
        ("Tu peux allumer la lumière du salon ?", "limite_action_physique"),
        ("Tu sais faire des marshmallows ?", "limite_action_physique"),
        ("Tu peux me montrer des planètes ?", "feat_planete"),
        ("Tu connais la géographie ?", "feat_geo"),
        ("On peut faire des maths ensemble ?", "feat_maths"),
        ("Que sais-tu faire ?", "capacites"),
        ("Tu peux faire quoi avec moi ?", "capacites"),
        ("C'est quoi cette application ?", "capacites"),
        ("C'est quoi cette appli ?", "capacites"),
        ("Où sont les réglages ?", "comment_settings"),
        ("Je sais pas quoi faire, aide-moi", "aide_generale"),
        ("Donne-moi des idées", "aide_generale"),
        ("Aide-moi à utiliser cette application", "aide_generale"),
        # Faux positifs à éviter
        ("Raconte-moi l'histoire de la musique", None),
        ("Montre la Terre", None),
        ("Je m'appelle Léo", None),
        ("Combien font 2 + 3 ?", None),
        ("Salut, ça va ?", None),
    ]
    SELFTEST_EN = [
        ("How do I configure my API key?", "cle_api"),
        ("How to set a parent password?", "mot_de_passe"),
        ("What is the cloud budget?", "budget"),
        ("Which avatars are available?", "avatars"),
        ("How do I create a new profile?", "profils"),
        ("What languages do you speak?", "langues"),
        ("How do I talk to the microphone?", "raccourcis"),
        ("How can I see Africa?", "comment_continent"),
        ("How do I see Saturn?", "comment_planete"),
        ("How to start a math exercise?", "comment_maths"),
        ("Do you remember my name?", "memoire_capa"),
        ("Can you play music?", "limite_musique"),
        ("Can you show me a video?", "limite_video"),
        ("Can you access the internet?", "limite_internet"),
        ("Can you see my photo?", "limite_image"),
        ("Can you turn on the light?", "limite_action_physique"),
        ("Can you show me some planets?", "feat_planete"),
        ("Do you know geography?", "feat_geo"),
        ("Can we do math?", "feat_maths"),
        ("What can you do?", "capacites"),
        ("Who are you?", "capacites"),
        ("Where are the settings?", "comment_settings"),
        ("I don't know what to do, help me", "aide_generale"),
        ("Give me some ideas", "aide_generale"),
        # Faux positifs
        ("Tell me about the history of music", None),
        ("Show me Earth", None),
        ("Hi, how are you?", None),
    ]

    ok = 0
    ko = 0
    for text, expected in SELFTEST_FR + SELFTEST_EN:
        locale = "fr" if any(c in text for c in "éèêàçôîùâï") or "ç" in text or text in [t[0] for t in SELFTEST_FR] else "en"
        # Plus fiable : marquer explicitement
        pass
    # Re-test plus propre :
    ok = 0
    ko = 0
    for cases, locale in [(SELFTEST_FR, "fr"), (SELFTEST_EN, "en")]:
        for text, expected in cases:
            hit = route_meta(text, locale=locale)
            got = hit["topic"] if hit else None
            mark = "OK" if got == expected else "KO"
            if mark == "OK":
                ok += 1
            else:
                ko += 1
            print(f"[{mark}] [{locale}] {text!r} → got={got!r} expected={expected!r}")
    total = ok + ko
    pct = round(ok * 100.0 / max(1, total), 1)
    print(f"\nSELF-TEST : {ok}/{total} = {pct}%")
