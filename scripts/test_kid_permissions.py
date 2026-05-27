"""Test exhaustif des permissions parentales en mode kid.

Pour chaque permission décochée côté parent, on vérifie qu'en mode kid l'enfant
ne peut PAS contourner via l'UI. Si une action passe → BUG, on documente.

Lance Playwright headless, met l'app en mode kid, désactive toutes les permissions,
puis tente chaque action et observe le résultat dans le DOM/state.
"""
from __future__ import annotations
import asyncio, json, sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data"


async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=False,
            viewport={'width':1280,'height':800},
            args=['--autoplay-policy=no-user-gesture-required'])
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(URL, wait_until='domcontentloaded', timeout=15000)
        await asyncio.sleep(2.5)

        # 1) Setup : DÉCOCHER TOUTES les permissions + passer en mode kid
        await page.evaluate("""async () => {
            ['switch-profile','create-profile','delete-profile','change-avatar','adjust-volume']
                .forEach(p => localStorage.setItem('projeteduc.perm.' + p, '0'));
            // Mode kid
            document.getElementById('settings-toggle').click();
            await new Promise(r => setTimeout(r, 200));
            document.querySelector('[data-mode=kid]').click();
            await new Promise(r => setTimeout(r, 200));
            document.getElementById('settings-toggle').click();
            await new Promise(r => setTimeout(r, 200));
        }""")
        await asyncio.sleep(0.4)

        results = []

        # ─── TEST 1 : create-profile DÉCOCHÉ ──────────────
        # En mode kid, click pill → dropdown → "+ Nouveau profil" doit être bloqué
        out = await page.evaluate("""async () => {
            // Ouvrir le dropdown (si switch-profile décoché ça bloque déjà)
            // On force temporairement switch-profile pour atteindre le dropdown
            localStorage.setItem('projeteduc.perm.switch-profile', '1');
            const pfBefore = window.__profiles.list().length;
            document.querySelector('#pf-toggle').click();
            await new Promise(r => setTimeout(r, 200));
            // Click sur "+ Nouveau profil"
            const newBtn = document.querySelector('#pf-new');
            const dropdownOpened = !!newBtn;
            if (newBtn) newBtn.click();
            await new Promise(r => setTimeout(r, 200));
            // Si la modale s'ouvre et qu'on peut écrire + valider → leak
            const modalOpen = document.getElementById('profile-modal').classList.contains('open');
            let createdLeak = false;
            if (modalOpen) {
                const inp = document.querySelector('#pm-name');
                inp.value = 'LEAK_KID_TEST';
                inp.dispatchEvent(new Event('input', {bubbles:true}));
                await new Promise(r => setTimeout(r, 100));
                const saveBtn = document.querySelector('#pm-save');
                if (!saveBtn.disabled) {
                    saveBtn.click();
                    await new Promise(r => setTimeout(r, 200));
                    if (window.__profiles.list().length > pfBefore) createdLeak = true;
                }
                // Fermer modale au cas où
                const cancel = document.querySelector('#pm-cancel');
                if (cancel) cancel.click();
            }
            // Cleanup : remettre switch-profile à 0
            localStorage.setItem('projeteduc.perm.switch-profile', '0');
            return { dropdownOpened, modalOpen, createdLeak,
                     profilesNow: window.__profiles.list().map(p => p.name) };
        }""")
        leak = out['createdLeak']
        results.append(('create-profile blocage', not leak, out))
        # Cleanup si leak créé
        if leak:
            await page.evaluate("""() => {
                const mgr = window.__profiles;
                const leak = mgr.list().find(p => p.name === 'LEAK_KID_TEST');
                if (leak) mgr.remove(leak.id);
            }""")

        # ─── TEST 2 : delete-profile DÉCOCHÉ ──────────────
        # Setup : créer un profil supprimable côté backend pour tester
        await page.evaluate("""() => {
            // Force la perm de créer côté backend pour le setup test
            window.__profiles.create('DELETE_ME_TEST');
            window.__profiles.setActive(window.__profiles.list()[0].id);  // back to first
        }""")
        await asyncio.sleep(0.2)
        out = await page.evaluate("""async () => {
            localStorage.setItem('projeteduc.perm.switch-profile', '1');
            document.querySelector('#pf-toggle').click();
            await new Promise(r => setTimeout(r, 200));
            const target = window.__profiles.list().find(p => p.name === 'DELETE_ME_TEST');
            if (!target) return { error: 'setup failed' };
            const before = window.__profiles.list().length;
            const removeBtn = document.querySelector('[data-rid="' + target.id + '"]');
            const removeBtnVisible = !!removeBtn && window.getComputedStyle(removeBtn).display !== 'none';
            // Stub confirm() pour que ça réponde 'true' automatiquement
            const origConfirm = window.confirm;
            window.confirm = () => true;
            if (removeBtn) removeBtn.click();
            await new Promise(r => setTimeout(r, 200));
            window.confirm = origConfirm;
            const after = window.__profiles.list().length;
            localStorage.setItem('projeteduc.perm.switch-profile', '0');
            return { before, after, removeBtnVisible, deleteLeak: (after < before) };
        }""")
        leak = out.get('deleteLeak')
        results.append(('delete-profile blocage', not leak, out))
        # Cleanup
        await page.evaluate("""() => {
            const m = window.__profiles.list().find(p => p.name === 'DELETE_ME_TEST');
            if (m) window.__profiles.remove(m.id);
        }""")

        # ─── TEST 3 : change-avatar DÉCOCHÉ ──────────────
        out = await page.evaluate("""async () => {
            const avatarBefore = window.__POC_STATUS.currentAvatar;
            // Click sur une persona-card différente
            const cards = document.querySelectorAll('#persona-grid .persona-card');
            let other = null;
            cards.forEach(c => {
                const isActive = c.classList.contains('active');
                if (!isActive && !other) other = c;
            });
            const panelHidden = window.getComputedStyle(document.getElementById('persona-panel')).display === 'none';
            if (other) other.click();
            await new Promise(r => setTimeout(r, 600));
            const avatarAfter = window.__POC_STATUS.currentAvatar;
            return { avatarBefore, avatarAfter, panelHidden,
                     changeLeak: (avatarBefore !== avatarAfter) };
        }""")
        leak = out.get('changeLeak')
        results.append(('change-avatar blocage', not leak, out))

        # ─── TEST 4 : adjust-volume DÉCOCHÉ ──────────────
        out = await page.evaluate("""async () => {
            const before = localStorage.getItem('projeteduc.volume.tts');
            const slider = document.getElementById('kid-volume-slider');
            const sliderDisabled = slider.disabled || slider.getAttribute('disabled') !== null;
            slider.value = 50;
            slider.dispatchEvent(new Event('input', {bubbles:true}));
            await new Promise(r => setTimeout(r, 100));
            const after = localStorage.getItem('projeteduc.volume.tts');
            return { before, after, sliderDisabled, volumeLeak: (before !== after && after !== null) };
        }""")
        leak = out.get('volumeLeak')
        results.append(('adjust-volume blocage', not leak, out))

        # ─── CLEANUP : restore everything ──────────────
        await page.evaluate("""() => {
            ['switch-profile','create-profile','delete-profile','change-avatar','adjust-volume']
                .forEach(p => localStorage.removeItem('projeteduc.perm.' + p));
            document.getElementById('settings-toggle').click();
            document.querySelector('[data-mode=dev]').click();
            document.getElementById('settings-toggle').click();
        }""")
        await ctx.close()

    print()
    print('=' * 50)
    print('VERDICT — permissions kid mode (toutes DÉCOCHÉES)')
    print('=' * 50)
    passed = 0
    for name, ok, detail in results:
        verdict = '✅ BLOQUÉ' if ok else '❌ LEAK'
        print(f'  {verdict} : {name}')
        if not ok:
            print(f'           détail: {detail}')
        if ok: passed += 1
    print(f'\n{passed}/{len(results)} permissions effectivement bloquées')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
