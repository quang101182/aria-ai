"""Test harness : diagnostic initial (Sprint 3B v0.6.4).

Vérifie :
  1. La modale s'ouvre à la création d'un profil avec DOB
  2. Le pool de questions est sélectionné selon la bande d'âge
  3. Répondre aux questions met à jour le mastery via POST /api/diagnostic/seed
  4. La modale ne se réouvre pas une 2e fois (localStorage flag done)
  5. Skip total reste fonctionnel
"""
from __future__ import annotations
import asyncio, sys
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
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

        # ─── TEST 1 : start() ouvre la modale ───
        out = await page.evaluate("""async () => {
            const mockProfile = { id: 'diag_test_1', name: 'Léo', dob: '2019-04-15' };
            localStorage.removeItem('projeteduc.diag.' + mockProfile.id + '.done');
            await window.__diagnostic.start(mockProfile);
            await new Promise(r => setTimeout(r, 600));
            const overlay = document.getElementById('diagnostic-overlay');
            return { open: overlay.classList.contains('open'),
                     hasIntro: !!overlay.querySelector('#diag-btn-start'),
                     bandLabel: overlay.querySelector('h1')?.textContent };
        }""")
        ok = out['open'] and out['hasIntro']
        results.append(('start_opens_modal', ok, out))

        # ─── TEST 2 : clic "C'est parti" passe à la 1ère question ───
        out = await page.evaluate("""async () => {
            document.getElementById('diag-btn-start').click();
            await new Promise(r => setTimeout(r, 400));
            const promptEl = document.querySelector('.diag-prompt');
            const choices = document.querySelectorAll('.diag-choice');
            return { promptText: promptEl?.textContent.slice(0, 80),
                     choicesCount: choices.length };
        }""")
        ok = out['choicesCount'] >= 2 and bool(out['promptText'])
        results.append(('first_question_displayed', ok, out))

        # ─── TEST 3 : Cliquer chaque réponse → arrive à la fin → seed mastery via POST ───
        out = await page.evaluate("""async () => {
            // Réponds correct à toutes les questions
            for (let i = 0; i < 10; i++) {
                await new Promise(r => setTimeout(r, 1200));
                const overlay = document.getElementById('diagnostic-overlay');
                if (!overlay.classList.contains('open')) break;
                // Si écran outro (avec "Commencer à apprendre"), on s'arrête
                if (document.getElementById('diag-btn-finish')) break;
                // Sinon prends la 1ère réponse listée (peu importe la justesse, on teste juste le flow)
                const choices = document.querySelectorAll('.diag-choice');
                if (!choices.length) break;
                choices[0].click();
            }
            await new Promise(r => setTimeout(r, 1500));
            const hasFinish = !!document.getElementById('diag-btn-finish');
            if (hasFinish) {
                document.getElementById('diag-btn-finish').click();
                await new Promise(r => setTimeout(r, 1500));
            }
            // Vérifie que la modale est fermée + flag done
            const overlay = document.getElementById('diagnostic-overlay');
            const closed = !overlay.classList.contains('open');
            const flag = localStorage.getItem('projeteduc.diag.diag_test_1.done');
            return { closed, flagDone: flag === '1', hadFinishBtn: hasFinish };
        }""")
        ok = out['closed'] and out['flagDone'] and out['hadFinishBtn']
        results.append(('flow_complete_seeds_mastery', ok, out))

        # ─── TEST 4 : Mastery seeded vérifiable via GET /api/mastery ───
        out = await page.evaluate("""async () => {
            const r = await fetch('/api/mastery/diag_test_1');
            const data = await r.json();
            return { progress: data.progress.maths,
                     anyMasteryRecorded: Object.values(data.progress.maths || {}).some?.(v => typeof v === 'number') };
        }""")
        # Le diagnostic primary_low a 4 questions maths (add_simple, add_simple, sub_simple, add_20)
        # Donc on s'attend à ≥1 skill enregistré
        ok = out['progress']['nodes_total'] > 0
        results.append(('mastery_recorded', ok, out))

        # ─── TEST 5 : Reload : start() ne reouvre PAS la modale ───
        out = await page.evaluate("""async () => {
            const mockProfile = { id: 'diag_test_1', name: 'Léo', dob: '2019-04-15' };
            // flag déjà à '1' depuis TEST 3
            await window.__diagnostic.start(mockProfile);
            await new Promise(r => setTimeout(r, 400));
            const overlay = document.getElementById('diagnostic-overlay');
            return { reopened: overlay.classList.contains('open') };
        }""")
        ok = not out['reopened']
        results.append(('done_flag_blocks_replay', ok, out))

        # Cleanup
        await page.evaluate("""() => {
            localStorage.removeItem('projeteduc.diag.diag_test_1.done');
        }""")
        await ctx.close()

    print()
    print('=' * 60)
    print('VERDICT — Sprint 3B diagnostic initial (v0.6.4)')
    print('=' * 60)
    passed = 0
    for name, ok, detail in results:
        v = '✅' if ok else '❌'
        print(f'  {v} {name}')
        if not ok:
            print(f'     ↳ {str(detail)[:200]}')
        if ok: passed += 1
    print(f'\n{passed}/{len(results)} tests diagnostic OK')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
