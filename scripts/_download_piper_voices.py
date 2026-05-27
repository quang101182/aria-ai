"""
Télécharge les voix Piper manquantes (PT/DE/IT) depuis HuggingFace rhasspy/piper-voices.
À lancer une fois. Idempotent (skip si fichiers déjà présents).

Override le dossier de destination via la variable d'env PIPER_MODELS_DIR
(par défaut: <project>/vendor/piper-voices/).
"""
from __future__ import annotations
import os, sys, urllib.request, hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

PIPER_DIR = Path(os.getenv("PIPER_MODELS_DIR", str(Path(__file__).resolve().parent.parent / "vendor" / "piper-voices")))
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

VOICES = [
    # (voice_id, base_path, model_name)
    ("pt_BR-faber-medium",     "pt/pt_BR/faber/medium",     "pt_BR-faber-medium"),
    ("de_DE-thorsten-medium",  "de/de_DE/thorsten/medium",  "de_DE-thorsten-medium"),
    ("it_IT-paola-medium",     "it/it_IT/paola/medium",     "it_IT-paola-medium"),
]


def fetch(url: str, dest: Path) -> tuple[bool, int]:
    if dest.exists() and dest.stat().st_size > 1000:
        return True, dest.stat().st_size
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'projeteduc-piper-fetch/1.0'})
        with urllib.request.urlopen(req, timeout=120) as resp, dest.open('wb') as out:
            total = 0
            while True:
                chunk = resp.read(64 * 1024)
                if not chunk: break
                out.write(chunk)
                total += len(chunk)
        return True, total
    except Exception as e:
        if dest.exists(): dest.unlink(missing_ok=True)
        print(f"[ERR] {url}: {e}", flush=True)
        return False, 0


def download_voice(voice_id, base_path, model_name):
    onnx_url = f"{BASE}/{base_path}/{model_name}.onnx?download=true"
    json_url = f"{BASE}/{base_path}/{model_name}.onnx.json?download=true"
    onnx_dest = PIPER_DIR / f"{model_name}.onnx"
    json_dest = PIPER_DIR / f"{model_name}.onnx.json"
    print(f"[fetch] {voice_id} → {onnx_dest.name}…", flush=True)
    ok1, s1 = fetch(onnx_url, onnx_dest)
    ok2, s2 = fetch(json_url, json_dest)
    if ok1 and ok2:
        print(f"[OK]    {voice_id}: {s1/(1024*1024):.1f} MB + {s2} B", flush=True)
        return True
    return False


def main():
    PIPER_DIR.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as ex:
        futures = [ex.submit(download_voice, *v) for v in VOICES]
        results = [f.result() for f in futures]
    ok = sum(results)
    print(f"\nResult: {ok}/{len(VOICES)} voices downloaded")
    return 0 if ok == len(VOICES) else 1


if __name__ == '__main__':
    sys.exit(main())
