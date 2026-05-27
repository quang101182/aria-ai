"""
Extrait toutes les strings FR hardcodées dans les fichiers JS de src/lib + src/index.html.
Sortie : JSON {file: [{line, text, kind, suggested_key}], ...}.
Kind : 'template_literal', 'string_literal', 'jsx_text', 'attr_value'.
"""
from __future__ import annotations
import re, json, sys
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

ROOT = Path(__file__).resolve().parent.parent / "src"

# Strings à TRADUIRE (visibles user)
# - .innerHTML = `...`
# - textContent = '...'
# - alert/confirm/prompt
# - placeholder=, title=, aria-label=
# - displayMessage, log avec ton public, toast
# - Strings dans des templates JSX-like

# Strings à NE PAS TRADUIRE :
# - keys i18n (ex: 'ui.buttons.say')
# - URLs, IDs CSS, classes
# - logs techniques (console.log, log() avec ton dev)
# - regex patterns
# - JSON keys

FR_CHARS = re.compile(r"[éèàçôîâêïùûœÉÈÀÇÔÎÂÊÏÙÛŒ]")
FR_WORDS = re.compile(r"\b(le|la|les|un|une|des|du|de|et|ou|mais|pour|par|avec|sans|sur|sous|je|tu|il|elle|nous|vous|c'est|peut|votre|notre|profil|enfant|parent|réglage|paramètre|voix|langue|mode|appuyer|cliquer|choisir|enregistrer|effacer|aide|adulte|écouter|parler|texte|défaut|active|désactive)\b", re.IGNORECASE)

def looks_french(s: str) -> bool:
    s = s.strip()
    if len(s) < 4: return False
    if s.startswith(('ui.', 'data.', 'window.', 'document.', 'projeteduc.', 'http', '/', '#', '.')): return False
    if re.match(r'^[A-Za-z_][\w-]*$', s): return False  # ID/var
    if re.match(r'^[\d\s+\-*/=]+$', s): return False    # math/numbers
    if FR_CHARS.search(s): return True
    return bool(FR_WORDS.search(s))


def extract_from_file(path: Path) -> list[dict]:
    if not path.exists(): return []
    src = path.read_text(encoding='utf-8')
    out = []
    # Match (a) template literals `...`, (b) single-quoted '...', (c) double-quoted "..."
    # On évite la regex tres lourde, on parse ligne par ligne avec quelques patterns
    for i, line in enumerate(src.splitlines(), 1):
        # Skip commentaires
        ls = line.strip()
        if ls.startswith('//') or ls.startswith('*') or ls.startswith('/*'): continue
        # Trouver toutes les strings dans la ligne
        # Pattern simple : template, single, double
        for m in re.finditer(r"`([^`\\]*(?:\\.[^`\\]*)*)`|'([^'\\]*(?:\\.[^'\\]*)*)'|\"([^\"\\]*(?:\\.[^\"\\]*)*)\"", line):
            s = m.group(1) or m.group(2) or m.group(3) or ''
            if looks_french(s):
                # Filtre : si la ligne a `t(` proche → déjà traduit
                if re.search(r"\bt\s*\(", line[:m.start()]): continue
                out.append({'line': i, 'text': s[:240], 'context': line.strip()[:200]})
    return out


def main():
    files = list((ROOT / 'lib').glob('*.js')) + [ROOT / 'index.html']
    report = {}
    total = 0
    for f in sorted(files):
        rel = f.relative_to(ROOT.parent)
        entries = extract_from_file(f)
        if entries:
            report[str(rel)] = entries
            total += len(entries)
            print(f"  {rel} → {len(entries)} strings FR")
    out_path = Path(__file__).resolve().parent / "_hardcoded_strings.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"\nTotal : {total} strings FR potentiellement hardcodées")
    print(f"Output : {out_path}")


if __name__ == '__main__':
    main()
