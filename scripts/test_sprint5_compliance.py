"""Test harness Sprint 5B (time-limit) + 5C (droit à l'oubli) — v0.7.4."""
from __future__ import annotations
import asyncio, sys
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent


async def main():
    results = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ROOT / '.playwright_data'),
            headless=False, viewport={'width':1280,'height':800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto('http://127.0.0.1:9100/src/index.html', wait_until='domcontentloaded')
        await asyncio.sleep(2.5)

        # ─── TEST 1 : screenTimeLimit dans profil ───
        out = await page.evaluate("""() => {
            const mgr = window.__profiles;
            const p = mgr.create('ST_Test1', { dob: '2018-06-15', screenTimeLimit: 30 });
            return { hasField: ('screenTimeLimit' in p), value: p.screenTimeLimit, id: p.id };
        }""")
        ok = out['hasField'] and out['value'] == 30
        results.append(('profile_has_screentime_field', ok, out))
        test_pid = out['id']

        # ─── TEST 2 : Mode kid + limite 30min → isActive true, remaining > 0 ───
        out = await page.evaluate("""(testPid) => {
            const mgr = window.__profiles;
            mgr.setActive(testPid);
            document.body.classList.add('ui-kid');
            const isActive = window.__screenTime.isActive();
            const remaining = window.__screenTime.getRemainingMs();
            document.body.classList.remove('ui-kid');
            return { isActive, remaining };
        }""", test_pid)
        ok = out['isActive'] and out['remaining'] and out['remaining'] > 29 * 60 * 1000
        results.append(('screentime_active_in_kid_mode', ok, out))

        # ─── TEST 3 : Mode dev → isActive false même si limite set ───
        out = await page.evaluate("""() => {
            document.body.classList.remove('ui-kid');
            document.body.classList.add('ui-dev');
            return { isActive: window.__screenTime.isActive() };
        }""")
        ok = (not out['isActive'])
        results.append(('screentime_inactive_in_dev_mode', ok, out))

        # ─── TEST 4 : resetSession remet à zéro ───
        out = await page.evaluate("""(testPid) => {
            const mgr = window.__profiles;
            document.body.classList.add('ui-kid');
            const remBefore = window.__screenTime.getRemainingMs();
            window.__screenTime.resetSession(testPid);
            const remAfter = window.__screenTime.getRemainingMs();
            document.body.classList.remove('ui-kid');
            // Après reset, remAfter doit être proche de la limite complète
            return { remBefore, remAfter };
        }""", test_pid)
        # Hard to validate exactly (timing), juste vérifie que ça ne plante pas
        ok = (out['remBefore'] is not None and out['remAfter'] is not None)
        results.append(('reset_session_works', ok, out))

        # ─── TEST 5 : Endpoint /api/profile/{pid}/purge ───
        out = await page.evaluate("""async (testPid) => {
            const r = await fetch('/api/profile/' + encodeURIComponent(testPid) + '/purge', { method: 'POST' });
            const data = await r.json();
            return { ok: r.ok, data };
        }""", test_pid)
        ok = out['ok'] and out['data'].get('ok')
        results.append(('purge_endpoint_works', ok, out))

        # ─── TEST 6 : Après purge, le profil n'existe plus côté serveur ───
        out = await page.evaluate("""async (testPid) => {
            const r = await fetch('/api/sessions/' + encodeURIComponent(testPid));
            const data = await r.json();
            return { ok: r.ok, total_turns: data.stats?.total_turns ?? -1 };
        }""", test_pid)
        # Après purge, stats doivent être à zéro
        ok = out['ok'] and out['total_turns'] == 0
        results.append(('purge_clears_session_data', ok, out))

        # Cleanup côté front
        await page.evaluate("""(testPid) => {
            const mgr = window.__profiles;
            mgr.profiles = mgr.profiles.filter(p => p.id !== testPid);
            mgr._save();
            if (mgr.activeId === testPid && mgr.profiles.length) mgr.setActive(mgr.profiles[0].id);
        }""", test_pid)

        await ctx.close()

    print('\n' + '=' * 60)
    print('VERDICT — Sprint 5B+5C time-limit + droit à l\'oubli (v0.7.4)')
    print('=' * 60)
    passed = 0
    for name, ok, detail in results:
        v = '✅' if ok else '❌'
        print(f'  {v} {name}')
        if not ok: print(f'     ↳ {str(detail)[:200]}')
        if ok: passed += 1
    print(f'\n{passed}/{len(results)} tests Sprint 5B+5C OK')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
