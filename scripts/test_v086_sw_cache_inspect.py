"""
Inspecte le contenu du Service Worker cache de author pour voir si cloud_keys.js
est bien v0.8.6 (avec mon fix persist) ou une vieille version cached.
"""
from __future__ import annotations
import asyncio, json, sys, time, glob
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
PROFILES = sorted(glob.glob(str(ROOT / ".local" / "browser-profile-debug-*")))
PROFILE = Path(PROFILES[-1]) if PROFILES else ROOT / ".local" / "browser-profile"


async def main():
    print(f"[inspect] profile : {PROFILE}")
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE), headless=True,
            channel='msedge', viewport={'width': 1280, 'height': 800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=20000)
        await page.wait_for_function("() => window.__cloudKeys", timeout=20000)
        await asyncio.sleep(3.0)

        # Inspect SW caches + contenu
        diag = await page.evaluate("""async () => {
          const result = {
            poc_version: window.__POC_VERSION,
            sw_state: navigator.serviceWorker?.controller ? navigator.serviceWorker.controller.state : 'no-controller',
            caches_list: [],
            cloud_keys_in_cache: null,
            cloud_keys_has_persist_prefix: null,
            cloud_keys_has_restorePersistedKeys: null,
            cloud_keys_via_fetch_has_persist: null,
          };
          try {
            const cacheNames = await caches.keys();
            result.caches_list = cacheNames;
            for (const cn of cacheNames) {
              const cache = await caches.open(cn);
              const keys = await cache.keys();
              const ckUrls = keys.filter(r => r.url.includes('cloud_keys.js')).map(r => r.url);
              if (ckUrls.length) {
                result['cache_' + cn] = ckUrls;
                const resp = await cache.match(ckUrls[0]);
                if (resp) {
                  const text = await resp.text();
                  result.cloud_keys_in_cache = text.length;
                  result.cloud_keys_has_persist_prefix = text.includes('PERSIST_PREFIX');
                  result.cloud_keys_has_restorePersistedKeys = text.includes('restorePersistedKeys');
                }
              }
            }
            // Aussi check via fetch direct (bypass SW)
            try {
              const r = await fetch('/src/lib/cloud_keys.js?bypass=' + Date.now(), { cache: 'no-store' });
              const text = await r.text();
              result.cloud_keys_via_fetch_has_persist = text.includes('PERSIST_PREFIX');
              result.cloud_keys_via_fetch_size = text.length;
            } catch (e) { result.fetch_err = String(e); }
          } catch (e) { result.err = String(e); }
          return result;
        }""")

        print()
        print(json.dumps(diag, indent=2, ensure_ascii=False))

        await ctx.close()


if __name__ == '__main__':
    asyncio.run(main())
