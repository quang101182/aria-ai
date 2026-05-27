"""
Harness exhaustif — stripMarkdownForSpeech v0.7.11.
Couvre TOUS les cas markdown/formatting qui pourraient être lus à voix haute par Piper.

Chaque cas = {input, expected_clean (substring qui DOIT être présent), forbidden (chars/strings qui NE DOIVENT PAS rester)}.
"""
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = f"http://127.0.0.1:9100/src/index.html?nocache={int(time.time())}&skip_onboarding=1"
USER_DATA = ROOT / ".playwright_data_md"

# Format: (label, input, must_contain (list), must_not_contain (list))
CASES = [
    # === BOLD / ITALIC ===
    ("bold_double_asterisk",
     "Voici **un texte important** à retenir.",
     ["un texte important"], ["**"]),
    ("italic_single_asterisk",
     "C'est *vraiment* important.",
     ["vraiment"], ["*"]),
    ("bold_double_underscore",
     "Mot __souligné fort__ ici.",
     ["souligné fort"], ["__"]),
    ("italic_single_underscore",
     "Le _mot_ est en italique.",
     ["mot"], ["_mot_"]),
    ("bold_italic_triple",
     "Le ***super important*** doit ressortir.",
     ["super important"], ["***", "**", "*"]),
    ("strikethrough",
     "Ce ~~vieux truc~~ est oublié.",
     ["vieux truc"], ["~~"]),

    # === LISTES / HEADERS ===
    ("h1_h2_h3",
     "# Titre\n## Sous-titre\n### Petit titre\nContenu.",
     ["Titre", "Sous-titre", "Petit titre", "Contenu"], ["#", "##", "###"]),
    ("bullet_list_dash",
     "Les couleurs :\n- rouge\n- vert\n- bleu",
     ["rouge", "vert", "bleu"], ["- "]),
    ("bullet_list_star",
     "Options :\n* alpha\n* beta",
     ["alpha", "beta"], ["* "]),
    ("numbered_list",
     "Étapes :\n1. premier\n2. deuxième\n3. troisième",
     ["premier", "deuxième", "troisième"], ["1.", "2.", "3."]),
    ("blockquote",
     "> Quote citée par quelqu'un.\nMa réponse.",
     ["Quote citée par quelqu'un", "Ma réponse"], [">"]),

    # === CODE ===
    ("inline_code",
     "Tape la commande `git status` pour voir.",
     ["git status"], ["`"]),
    ("code_block",
     "Exemple :\n```\nlet x = 5;\nconsole.log(x);\n```\nFin.",
     ["Exemple", "Fin"], ["```"]),

    # === LIENS / IMAGES / URLS ===
    ("inline_link",
     "Va voir [Wikipedia](https://wikipedia.org) pour plus d'info.",
     ["Wikipedia", "plus d'info"], ["http", "(", "[", "]"]),
    ("auto_link",
     "Site : <https://example.com> à visiter.",
     ["Site", "visiter"], ["http", "<", ">"]),
    ("bare_url",
     "Va sur https://example.com/page?x=1 maintenant.",
     ["maintenant"], ["http", "://"]),
    ("image_alt",
     "Regarde : ![Coucher de soleil](sun.png) magnifique.",
     ["Coucher de soleil", "magnifique"], ["!", "(", "[", "]"]),

    # === TABLES ===
    ("markdown_table",
     "| Nom | Âge |\n|-----|-----|\n| Alice | 8 |\n| Bob | 10 |",
     ["Nom", "Âge", "Alice", "8", "Bob", "10"], ["---", "|"]),

    # === HTML ===
    ("html_tags_basic",
     "Ceci est <b>important</b> et <em>aussi</em>.",
     ["important", "aussi"], ["<b>", "</b>", "<em>"]),
    ("html_br",
     "Ligne un<br>Ligne deux<br/>Ligne trois",
     ["Ligne un", "Ligne deux", "Ligne trois"], ["<br"]),

    # === EDGE CASES ===
    ("escaped_chars",
     "Voici un \\* litéral et un \\_ aussi.",
     ["litéral", "aussi"], ["\\"]),
    ("horizontal_rule",
     "Avant\n---\nAprès",
     ["Avant", "Après"], ["---"]),
    ("footnote",
     "Référence[^1] importante.",
     ["importante"], ["[^"]),
    ("snake_case_preserved",
     "Variable my_variable_name reste intacte.",
     ["my_variable_name"], None),
    ("normal_text_unchanged",
     "7 + 8 = 15. Bravo !",
     ["7 + 8 = 15", "Bravo"], None),
    ("emojis_preserved",
     "🌟 Super travail 🎉",
     ["🌟", "Super travail", "🎉"], None),
    ("apostrophes_preserved",
     "C'est l'avatar d'Aria. Qu'est-ce que c'est ?",
     ["C'est l'avatar d'Aria", "Qu'est-ce que c'est"], None),
    ("french_chars_preserved",
     "Café à 8h près de l'école française.",
     ["Café", "à 8h", "française"], None),

    # === BUG ORIGINAL DU LOG ===
    ("real_log_case",
     "Je peux te proposer : **Des défis intellectuels** – un quiz de maths. **Explorer l'univers** – on peut voyager. Qu'est-ce qui te tente ?",
     ["Des défis intellectuels", "Explorer l'univers", "Qu'est-ce qui te tente"], ["**"]),
]


async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=True,
            viewport={'width':1280,'height':800},
            args=['--autoplay-policy=no-user-gesture-required'])
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(URL, wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => typeof window.__stripMarkdownForSpeech === 'function'", timeout=15000)

        results = []
        for label, inp, must, forbid in CASES:
            out = await page.evaluate("(t) => window.__stripMarkdownForSpeech(t)", inp)
            ok_must = all(m in out for m in (must or []))
            ok_forbid = all(f not in out for f in (forbid or [])) if forbid else True
            r = {'label': label, 'input': inp, 'output': out, 'pass': ok_must and ok_forbid}
            if not r['pass']:
                r['missing'] = [m for m in (must or []) if m not in out]
                r['leftover'] = [f for f in (forbid or []) if f in out] if forbid else []
            results.append(r)

        await ctx.close()

    summary = {
        'total': len(results),
        'pass': sum(1 for r in results if r['pass']),
        'fail': sum(1 for r in results if not r['pass']),
    }
    print(json.dumps(summary, indent=2))
    print()
    for r in results:
        sym = '✓' if r['pass'] else '✗'
        print(f"{sym} {r['label']}")
        if not r['pass']:
            print(f"   in : {r['input'][:90]}")
            print(f"   out: {r['output'][:90]}")
            if r.get('missing'): print(f"   MISSING: {r['missing']}")
            if r.get('leftover'): print(f"   LEFTOVER: {r['leftover']}")
    return 0 if summary['fail'] == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
