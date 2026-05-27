"""Test critique : TTS réussit en E2E. Cherche WAV/Decodé dans console."""
import asyncio, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"

async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ROOT / ".playwright_data_tts"),
            headless=False, viewport={"width": 1400, "height": 900},
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        logs = []
        page.on("console", lambda msg: logs.append(f"[{msg.type}] {msg.text[:200]}"))
        page.on("pageerror", lambda exc: logs.append(f"[PAGEERROR] {exc}"))

        await page.goto(URL, wait_until="domcontentloaded", timeout=20000)
        await page.evaluate("""async () => {
            if (window.caches) for (const k of await caches.keys()) await caches.delete(k);
            if ('serviceWorker' in navigator) {
                for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister();
            }
        }""")
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_function(
            "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
            timeout=30000,
        )
        await page.wait_for_timeout(800)

        print("[TTS] sending 'Bonjour'…", flush=True)
        await page.evaluate("""() => {
            window.__resetChatHistory && window.__resetChatHistory();
            window.__diagPromise = window.__handleUtterance("Bonjour");
        }""")

        t0 = time.time()
        seen_wav = False
        seen_decoded = False
        while time.time() - t0 < 30:
            await page.wait_for_timeout(800)
            wav_lines = [l for l in logs if "WAV" in l and ("reçu" in l or "recu" in l)]
            dec_lines = [l for l in logs if "Décodé" in l or "Decode" in l]
            if wav_lines: seen_wav = True
            if dec_lines: seen_decoded = True
            if seen_wav and seen_decoded:
                break

        print(f"\nWAV_RECEIVED: {'OK' if seen_wav else 'FAIL'}", flush=True)
        print(f"AUDIO_DECODED: {'OK' if seen_decoded else 'FAIL'}", flush=True)
        # Show relevant log lines
        rel = [l for l in logs if any(k in l for k in ["WAV", "Décodé", "TTS", "tts", "LLM ", "Whisper", "POST /api", "backend mode"])]
        print("\n=== Relevant log ===", flush=True)
        for l in rel[-20:]: print(f"  {l[:200]}", flush=True)
        # Errors
        errs = [l for l in logs if "[error]" in l.lower() or "PAGEERROR" in l]
        if errs:
            print("\n=== Errors ===", flush=True)
            for e in errs[-10:]: print(f"  {e[:200]}", flush=True)
        await ctx.close()

asyncio.run(main())
