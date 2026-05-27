"""Test harness : session complète d'un enfant en mode kid.

Simule le "happy path" — un enfant ouvre l'app, change de profil, change d'avatar
via tap-3D, règle son volume. Vérifie que l'expérience est cohérente :
- HUD dev caché
- Persona-panel dev caché
- Pill profil visible et fonctionnelle
- Mini-volume top-right visible et fonctionnel
- Carrousel avatar accessible via tap-3D
- Settings ⚙ visible mais discret (parent peut y accéder)
- Auto-load avatar/volume préférés au switch profil

Ce test sert de baseline reproductible pour les régressions UX kid.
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
    results = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=False,
            viewport={'width':1280,'height':800},
            args=['--autoplay-policy=no-user-gesture-required'])
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(URL, wait_until='domcontentloaded', timeout=15000)
        await asyncio.sleep(2.5)

        # ─── Setup : passer en mode kid avec permissions par défaut ───
        await page.evaluate("""async () => {
            // Reset permissions to defaults (les actions douces autorisées par défaut)
            ['switch-profile','change-avatar','adjust-volume']
                .forEach(p => localStorage.setItem('projeteduc.perm.' + p, '1'));
            ['create-profile','delete-profile']
                .forEach(p => localStorage.setItem('projeteduc.perm.' + p, '0'));
            document.getElementById('settings-toggle').click();
            await new Promise(r => setTimeout(r, 200));
            document.querySelector('[data-mode=kid]').click();
            await new Promise(r => setTimeout(r, 200));
            document.getElementById('settings-toggle').click();
            await new Promise(r => setTimeout(r, 300));
        }""")
        await asyncio.sleep(0.4)

        # ─── TEST 1 : Layout mode kid (les bons éléments visibles, les mauvais cachés) ───
        out = await page.evaluate("""() => ({
            bodyClasses: document.body.className,
            avatar3DVisible: window.getComputedStyle(document.getElementById('avatar')).display !== 'none',
            hudHidden: window.getComputedStyle(document.getElementById('hud')).display === 'none',
            personaPanelHidden: window.getComputedStyle(document.getElementById('persona-panel')).display === 'none',
            logHidden: window.getComputedStyle(document.getElementById('log')).display === 'none',
            profilePillVisible: window.getComputedStyle(document.getElementById('profile-pill')).display !== 'none',
            kidVolumeVisible: window.getComputedStyle(document.getElementById('kid-volume')).display !== 'none',
            settingsToggleVisible: window.getComputedStyle(document.getElementById('settings-toggle')).opacity !== '0',
            settingsToggleDiscreet: parseFloat(window.getComputedStyle(document.getElementById('settings-toggle')).opacity) < 0.5,
        })""")
        ok = (out['bodyClasses'] == 'ui-kid'
              and out['avatar3DVisible'] and out['hudHidden'] and out['personaPanelHidden']
              and out['logHidden'] and out['profilePillVisible']
              and out['kidVolumeVisible'] and out['settingsToggleVisible'] and out['settingsToggleDiscreet'])
        results.append(('layout_kid_mode', ok, out))

        # ─── TEST 2 : Tap sur l'avatar 3D ouvre le carrousel ───
        out = await page.evaluate("""async () => {
            document.getElementById('avatar').click();
            await new Promise(r => setTimeout(r, 350));
            const car = document.getElementById('avatar-carousel');
            return { carouselOpen: car.classList.contains('open'),
                     cardsVisible: car.querySelectorAll('.ac-card').length };
        }""")
        ok = out['carouselOpen'] and out['cardsVisible'] >= 4
        results.append(('tap_avatar_opens_carousel', ok, out))

        # ─── TEST 3 : Click sur un autre avatar dans le carrousel → switch + close ───
        out = await page.evaluate("""async () => {
            const cards = document.querySelectorAll('#avatar-carousel .ac-card');
            const before = window.__POC_STATUS.currentAvatar;
            let other = null;
            cards.forEach(c => { if (!c.classList.contains('active') && !other) other = c; });
            if (!other) return { error: 'no other card' };
            const target = other.dataset.key;
            other.click();
            await new Promise(r => setTimeout(r, 1600));
            return { before, target, after: window.__POC_STATUS.currentAvatar,
                     carouselClosed: !document.getElementById('avatar-carousel').classList.contains('open'),
                     switched: window.__POC_STATUS.currentAvatar === target };
        }""")
        ok = out.get('switched') and out.get('carouselClosed')
        results.append(('switch_avatar_via_carousel', ok, out))

        # ─── TEST 4 : Pill profil ouvre dropdown profils (switch-profile autorisé) ───
        out = await page.evaluate("""async () => {
            document.querySelector('#pf-toggle').click();
            await new Promise(r => setTimeout(r, 300));
            return { dropdownOpen: document.getElementById('profile-dropdown').classList.contains('open'),
                     newBtnVisible: !!document.querySelector('#pf-new') && window.getComputedStyle(document.querySelector('#pf-new')).display !== 'none',
                     removeBtnVisible: document.querySelectorAll('.pf-remove[style*="display: none"]').length === 0 ? false : true };
        }""")
        # En mode kid avec defaults : dropdown OK, create btn HIDDEN (perm OFF), remove btn HIDDEN
        ok = out['dropdownOpen'] and (out['newBtnVisible'] is False)
        results.append(('pill_profile_dropdown_with_perms', ok, out))
        await page.evaluate("""() => document.getElementById('profile-dropdown').classList.remove('open')""")

        # ─── TEST 5 : Mini-volume slider fonctionne et persiste ───
        out = await page.evaluate("""async () => {
            document.getElementById('kid-volume-btn').click();
            await new Promise(r => setTimeout(r, 150));
            const popupOpen = document.getElementById('kid-volume').classList.contains('open');
            const s = document.getElementById('kid-volume-slider');
            s.value = 75;
            s.dispatchEvent(new Event('input', {bubbles:true}));
            await new Promise(r => setTimeout(r, 200));
            const persisted = parseFloat(localStorage.getItem('projeteduc.volume.tts'));
            return { popupOpen, persisted, valDisplayed: document.getElementById('kid-volume-val').textContent };
        }""")
        ok = out['popupOpen'] and abs(out['persisted'] - 0.75) < 0.01 and out['valDisplayed'] == '75%'
        results.append(('mini_volume_works', ok, out))

        # ─── TEST 6 : Settings ⚙ accessible (parent peut entrer dans drawer) ───
        out = await page.evaluate("""async () => {
            const btn = document.getElementById('settings-toggle');
            btn.click();
            await new Promise(r => setTimeout(r, 300));
            const drawerOpen = document.getElementById('settings-drawer').classList.contains('open');
            document.getElementById('settings-toggle').click();  // close
            await new Promise(r => setTimeout(r, 200));
            return { drawerOpen };
        }""")
        ok = out['drawerOpen']
        results.append(('settings_accessible_in_kid', ok, out))

        # ─── TEST 7 : Auto-load avatar préféré au switch de profil ───
        out = await page.evaluate("""async () => {
            const mgr = window.__profiles;
            const origActive = mgr.activeId;
            // Crée profil avec avatar préféré = 'mpfb'
            const p = mgr.create('KidPrefAvatarTest');
            mgr.update(p.id, { avatarKey: 'mpfb' });
            // Active un autre avatar AVANT le switch profil
            await window.__POC_SWITCH('avaturn');
            await new Promise(r => setTimeout(r, 1000));
            const before = window.__POC_STATUS.currentAvatar;
            // Switch profile → doit auto-load 'mpfb'
            mgr.setActive(p.id);
            await new Promise(r => setTimeout(r, 1800));
            const after = window.__POC_STATUS.currentAvatar;
            // Cleanup
            mgr.setActive(origActive);
            mgr.remove(p.id);
            await new Promise(r => setTimeout(r, 500));
            return { before, after, expected: 'mpfb', autoSwitched: after === 'mpfb' };
        }""")
        ok = out.get('autoSwitched')
        results.append(('auto_load_preferred_avatar', ok, out))

        # ─── CLEANUP : restore dev mode + clean perms ───
        await page.evaluate("""() => {
            ['switch-profile','create-profile','delete-profile','change-avatar','adjust-volume']
                .forEach(p => localStorage.removeItem('projeteduc.perm.' + p));
            document.getElementById('settings-toggle').click();
            document.querySelector('[data-mode=dev]').click();
            document.getElementById('settings-toggle').click();
        }""")
        await ctx.close()

    print()
    print('=' * 60)
    print('VERDICT — session complète mode KID (happy path enfant)')
    print('=' * 60)
    passed = 0
    for name, ok, detail in results:
        v = '✅' if ok else '❌'
        print(f'  {v} {name}')
        if not ok:
            print(f'     ↳ {detail}')
        if ok: passed += 1
    print(f'\n{passed}/{len(results)} étapes du parcours enfant validées')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
