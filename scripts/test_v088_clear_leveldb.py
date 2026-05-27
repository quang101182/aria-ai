"""
Test final : copy profile author + EFFACE Local Storage/ → re-test setCloudKey.
Confirme si le bug = corruption LevelDB de son profile.
"""
from __future__ import annotations
import asyncio, json, sys, time, shutil
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
SOURCE_PROFILE = ROOT / ".local" / "browser-profile"
TEST_PROFILE = ROOT / ".local" / "browser-profile-cleared"

FAKE_KEY = 'sk-ant-test-v088-cleared'


async def run_session(callback):
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(TEST_PROFILE), headless=True,
            channel='msedge',
            args=["--no-first-run", "--no-default-browser-check", "--disable-features=Translate"],
            viewport={'width': 1280, 'height': 800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=20000)
        await page.wait_for_function("() => window.__cloudKeys", timeout=20000)
        await asyncio.sleep(3.0)
        result = await callback(page)
        await ctx.close()
    await asyncio.sleep(3.0)
    return result


async def main():
    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    print(f"[setup] copy {SOURCE_PROFILE} → {TEST_PROFILE}")
    shutil.copytree(SOURCE_PROFILE, TEST_PROFILE, ignore=shutil.ignore_patterns(
        'lockfile', 'SingletonLock', 'SingletonCookie', 'SingletonSocket', 'CrashpadMetrics-active.pma'))

    # *** EFFACE Local Storage/ ***
    ls_path = TEST_PROFILE / "Default" / "Local Storage"
    if ls_path.exists():
        print(f"[setup] EFFACE {ls_path}")
        shutil.rmtree(ls_path, ignore_errors=True)
    else:
        # Try other locations
        for cand in TEST_PROFILE.glob("**/Local Storage"):
            print(f"[setup] EFFACE {cand}")
            shutil.rmtree(cand, ignore_errors=True)
    print("[setup] done")
    print()

    # === S1 : boot + check state (legacy blob aussi effacé car dans Local Storage) ===
    print("S1 : Boot après clear Local Storage")
    async def session1(page):
        return await page.evaluate("""() => ({
          persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          cipher_legacy: !!localStorage.getItem('projeteduc.cloud.anthropic'),
          all_keys: Object.keys(localStorage).filter(k => k.startsWith('projeteduc.')).sort(),
        })""")
    s1 = await run_session(session1)
    print(json.dumps(s1, indent=2, ensure_ascii=False))
    print()

    # === S2 : setCloudKey fresh ===
    print("S2 : setCloudKey('anthropic', fake)")
    async def session2(page):
        return await page.evaluate(f"""async () => {{
          const r = await window.__cloudKeys.setCloudKey('anthropic', '{FAKE_KEY}');
          await new Promise(rs => setTimeout(rs, 1000));
          return {{
            result: r,
            persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
            active: window.__cloudKeys.getActiveProvider(),
          }};
        }}""")
    s2 = await run_session(session2)
    print(json.dumps(s2, indent=2, ensure_ascii=False))
    print()

    # === S3 : RELANCE → persist conservé ? ===
    print("S3 : RELANCE → persist conservé ?")
    async def session3(page):
        await asyncio.sleep(4.0)
        return await page.evaluate("""() => ({
          persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          active: window.__cloudKeys?.getActiveProvider(),
          pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
        })""")
    s3 = await run_session(session3)
    print(json.dumps(s3, indent=2, ensure_ascii=False))
    print()

    print("=" * 60)
    if s3['persist'] == FAKE_KEY and s3['active'] == 'anthropic':
        print("✅ Après clear Local Storage, persist conservé. CAUSE CONFIRMÉE :")
        print("   → Le user-data-dir author a un Local Storage/LevelDB corrompu")
        print("   → Solution author : effacer .local/browser-profile/Default/Local Storage/")
    else:
        print(f"❌ Toujours bugué après clear : persist={s3['persist']} active={s3['active']}")
        print("   → Pas une corruption LevelDB. Autre cause à chercher.")

    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    return 0 if s3['persist'] == FAKE_KEY else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
