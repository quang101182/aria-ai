/**
 * StatusBus — pubsub minimal pour évènements globaux ProjetEduc.
 *
 * Inspiré du pattern Friday "STATE.event_bus" mais réécrit pour le frontend pur.
 * Évènements canon (documentés dans roadmap.md) :
 *   - avatar.thinking.start    {duration?: ms}
 *   - avatar.thinking.stop
 *   - avatar.listening.start
 *   - avatar.listening.stop
 *   - avatar.searching.start   {target: 'api'|'web'|'memory'}
 *   - avatar.searching.stop
 *   - avatar.amazed            {duration?: ms}
 *   - avatar.confused
 *   - avatar.celebrating
 *   - scene.transition.start   {from, to}
 *   - scene.transition.complete{scene}
 *   - tts.start                {text, durationMs}
 *   - tts.end
 *
 * Usage:
 *   import { bus } from './lib/status_bus.js';
 *   const off = bus.on('avatar.thinking.start', (data) => { ... });
 *   bus.emit('avatar.thinking.start', { duration: 2000 });
 *   off(); // unsubscribe
 */

class StatusBus {
  constructor() {
    this._listeners = new Map();
    this._history = [];
    this._maxHistory = 200;
    this._debug = false;
  }

  on(event, fn) {
    if (!this._listeners.has(event)) this._listeners.set(event, new Set());
    this._listeners.get(event).add(fn);
    return () => this.off(event, fn);
  }

  once(event, fn) {
    const wrapper = (data) => { this.off(event, wrapper); fn(data); };
    return this.on(event, wrapper);
  }

  off(event, fn) {
    const set = this._listeners.get(event);
    if (set) set.delete(fn);
  }

  emit(event, data = {}) {
    const entry = { event, data, t: Date.now() };
    this._history.push(entry);
    if (this._history.length > this._maxHistory) this._history.shift();
    if (this._debug) console.log('[bus]', event, data);

    const set = this._listeners.get(event);
    if (set) {
      for (const fn of set) {
        try { fn(data, entry); } catch (e) { console.error('[bus] handler err', event, e); }
      }
    }
    // Wildcard listeners (event = '*')
    const wild = this._listeners.get('*');
    if (wild) {
      for (const fn of wild) {
        try { fn(data, entry); } catch (e) { console.error('[bus] wildcard err', event, e); }
      }
    }
  }

  history(filter = null) {
    return filter ? this._history.filter(e => e.event === filter || e.event.startsWith(filter)) : [...this._history];
  }

  setDebug(b) { this._debug = !!b; }
  clear() { this._listeners.clear(); this._history = []; }
}

export const bus = new StatusBus();

// Expose globalement pour debug + harness CDP
if (typeof window !== 'undefined') {
  window.__bus = bus;
}
