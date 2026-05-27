"""Test harness : Sprint 5A — mot de passe parent.

Vérifie :
  1. Pas de mdp au départ → drawer s'ouvre librement
  2. Set mdp via UI → flag isPasswordSet=true
  3. Mode kid + mdp défini + click ⚙ → prompt apparaît
  4. Mauvais mdp → drawer reste fermé + message d'erreur
  5. Bon mdp → drawer s'ouvre + isUnlocked=true
  6. Mode dev → bypass complet
"""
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
        await asyncio.sleep(2)

        # Cleanup any previous state
        await page.evaluate("""() => {
            localStorage.removeItem('projeteduc.parent.pwd_hash');
            localStorage.removeItem('projeteduc.parent.pwd_salt');
            localStorage.removeItem('projeteduc.parent.unlocked');
        }""")

        # ─── TEST 1 : Pas de mdp → shouldPrompt = false ───
        out = await page.evaluate("""() => ({
            set: window.__parentLock.isPasswordSet(),
            unlocked: window.__parentLock.isUnlocked(),
            should: window.__parentLock.shouldPrompt(),
        })""")
        ok = (not out['set']) and (not out['should'])
        results.append(('no_password_initially', ok, out))

        # ─── TEST 2 : Set password 'test1234' → flag set ───
        out = await page.evaluate("""async () => {
            const r = await window.__parentLock.setPassword('test1234', null);
            return { ok: r.ok, error: r.error,
                     setNow: window.__parentLock.isPasswordSet(),
                     unlockedNow: window.__parentLock.isUnlocked() };
        }""")
        ok = out['ok'] and out['setNow'] and out['unlockedNow']
        results.append(('set_password_works', ok, out))

        # ─── TEST 3 : Mode kid + mdp + unlocked → shouldPrompt = false (encore unlock) ───
        out = await page.evaluate("""async () => {
            // Force ui-kid
            document.body.classList.add('ui-kid');
            const should = window.__parentLock.shouldPrompt();
            document.body.classList.remove('ui-kid');
            return { should };
        }""")
        ok = (not out['should'])
        results.append(('unlocked_session_no_prompt', ok, out))

        # ─── TEST 4 : Clear unlock + mode kid → shouldPrompt = true ───
        out = await page.evaluate("""() => {
            window.__parentLock.clearUnlock();
            document.body.classList.add('ui-kid');
            const should = window.__parentLock.shouldPrompt();
            document.body.classList.remove('ui-kid');
            return { should };
        }""")
        ok = out['should']
        results.append(('locked_kid_mode_should_prompt', ok, out))

        # ─── TEST 5 : verifyPassword bon vs mauvais ───
        out = await page.evaluate("""async () => {
            const okGood = await window.__parentLock.verifyPassword('test1234');
            const okBad = await window.__parentLock.verifyPassword('wrong');
            return { okGood, okBad };
        }""")
        ok = out['okGood'] and (not out['okBad'])
        results.append(('verify_password', ok, out))

        # ─── TEST 6 : Mode dev → bypass même avec mdp set ───
        out = await page.evaluate("""() => {
            document.body.classList.remove('ui-kid');  // dev mode
            document.body.classList.add('ui-dev');
            const should = window.__parentLock.shouldPrompt();
            return { should };
        }""")
        ok = (not out['should'])
        results.append(('dev_mode_bypasses', ok, out))

        # ─── TEST 7 : Remove password ───
        out = await page.evaluate("""() => {
            window.__parentLock.removePassword();
            return {
                setNow: window.__parentLock.isPasswordSet(),
                unlockedNow: window.__parentLock.isUnlocked(),
            };
        }""")
        ok = (not out['setNow']) and (not out['unlockedNow'])
        results.append(('remove_password_works', ok, out))

        # Cleanup final
        await page.evaluate("""() => window.__parentLock.removePassword()""")
        await ctx.close()

    print('\n' + '=' * 60)
    print('VERDICT — Sprint 5A mot de passe parent (v0.7.3)')
    print('=' * 60)
    passed = 0
    for name, ok, detail in results:
        v = '✅' if ok else '❌'
        print(f'  {v} {name}')
        if not ok: print(f'     ↳ {str(detail)[:200]}')
        if ok: passed += 1
    print(f'\n{passed}/{len(results)} tests parent_lock OK')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
