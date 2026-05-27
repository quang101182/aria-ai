"""
Test v0.8.8 GRACEFUL CLOSE — utilise launch_persistent_context Playwright qui
ferme Edge gracieusement (le LevelDB a le temps de flush).

Sur backup user-data-dir author réel.
"""
from __future__ import annotations
import asyncio, json, sys, time, shutil
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
SOURCE_PROFILE = ROOT / ".local" / "browser-profile"  # author réel
TEST_PROFILE = ROOT / ".local" / "browser-profile-graceful"
SHOT = ROOT / "tests" / "screenshots" / "v088_graceful"
SHOT.mkdir(parents=True, exist_ok=True)

FAKE_KEY = 'sk-ant-test-v088-graceful'


async def run_session(callback):
    """launch_persistent_context = graceful close = LevelDB flush propre."""
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(TEST_PROFILE), headless=True,
            channel='msedge',
            args=[
                # Reproduce launch-projeteduc.ps1 flags
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate",
            ],
            viewport={'width': 1280, 'height': 800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=20000)
        await page.wait_for_function("() => window.__cloudKeys", timeout=20000)
        await asyncio.sleep(3.0)
        result = await callback(page)
        # GRACEFUL CLOSE : laisse Playwright fermer Edge proprement
        await ctx.close()
    # Wait que le user-data-dir lock soit libéré
    await asyncio.sleep(3.0)
    return result


async def main():
    # Fresh profile (PAS de copy) — test ISOLE pour voir si bug = state ou bug = Edge flags
    import sys as _sys
    use_copy = len(_sys.argv) > 1 and _sys.argv[1] == 'copy'
    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    if use_copy:
        print(f"[setup] copy {SOURCE_PROFILE} → {TEST_PROFILE}")
        shutil.copytree(SOURCE_PROFILE, TEST_PROFILE, ignore=shutil.ignore_patterns(
            'lockfile', 'SingletonLock', 'SingletonCookie', 'SingletonSocket', 'CrashpadMetrics-active.pma'))
    else:
        print("[setup] FRESH profile (no copy)")
        TEST_PROFILE.mkdir(parents=True, exist_ok=True)
    print("[setup] done")

    # === S1 : voir état initial ===
    print("=" * 60)
    print("S1 : Boot graceful sur copy → état initial")
    async def session1(page):
        await asyncio.sleep(6.0)
        await page.screenshot(path=str(SHOT / "S1_initial.png"))
        return await page.evaluate("""() => ({
          version: window.__POC_VERSION,
          persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          cipher_legacy: !!localStorage.getItem('projeteduc.cloud.anthropic'),
          active: window.__cloudKeys?.getActiveProvider(),
          prompt: !!document.getElementById('cmp-overlay'),
          pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
        })""")
    s1 = await run_session(session1)
    print(json.dumps(s1, indent=2, ensure_ascii=False))
    print()

    # === S2 : clear + setCloudKey nouvelle clé (= Enregistrer du drawer) ===
    print("=" * 60)
    print("S2 : clear legacy + setCloudKey via JS (équivalent click Enregistrer drawer)")
    async def session2(page):
        return await page.evaluate(f"""async () => {{
          window.__cloudKeys.clearCloudKey('anthropic');
          const r = await window.__cloudKeys.setCloudKey('anthropic', '{FAKE_KEY}');
          // Wait extra pour LevelDB flush avant close
          await new Promise(rs => setTimeout(rs, 1000));
          return {{
            result: r,
            persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
            cipher_legacy: !!localStorage.getItem('projeteduc.cloud.anthropic'),
            active: window.__cloudKeys.getActiveProvider(),
          }};
        }}""")
    s2 = await run_session(session2)
    print(json.dumps(s2, indent=2, ensure_ascii=False))
    print()

    # === S3 : RELANCE → vérifie persist conservé ===
    print("=" * 60)
    print("S3 : RELANCE Edge graceful close → persist conservé ?")
    async def session3(page):
        await asyncio.sleep(6.0)
        await page.screenshot(path=str(SHOT / "S3_after_reopen.png"))
        return await page.evaluate("""() => ({
          persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          cipher_legacy: !!localStorage.getItem('projeteduc.cloud.anthropic'),
          session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
          active: window.__cloudKeys?.getActiveProvider(),
          prompt: !!document.getElementById('cmp-overlay'),
          pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
        })""")
    s3 = await run_session(session3)
    print(json.dumps(s3, indent=2, ensure_ascii=False))
    print()

    # === S4 : encore une relance ===
    print("=" * 60)
    print("S4 : 2e relance → toujours OK ?")
    async def session4(page):
        await asyncio.sleep(5.0)
        return await page.evaluate("""() => ({
          persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          active: window.__cloudKeys?.getActiveProvider(),
          prompt: !!document.getElementById('cmp-overlay'),
          pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
        })""")
    s4 = await run_session(session4)
    print(json.dumps(s4, indent=2, ensure_ascii=False))
    print()

    # === VERDICT ===
    print("=" * 60)
    print("VERDICT :")
    ok_s3 = s3['persist'] == FAKE_KEY and s3['active'] == 'anthropic' and not s3['prompt']
    ok_s4 = s4['persist'] == FAKE_KEY and s4['active'] == 'anthropic' and not s4['prompt']
    if ok_s3 and ok_s4:
        print("  ✅ Graceful close marche : persist conservé sur user-data-dir author réel.")
        print("  → Le bug est dans le LAUNCHER PS1 qui utilise taskkill /F /T trop violent.")
    else:
        print(f"  ❌ S3 ok={ok_s3} : persist={s3['persist']} active={s3['active']} prompt={s3['prompt']}")
        print(f"  ❌ S4 ok={ok_s4} : persist={s4['persist']} active={s4['active']} prompt={s4['prompt']}")

    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    return 0 if (ok_s3 and ok_s4) else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
