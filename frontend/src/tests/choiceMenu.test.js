// Auswahl der Filterleiste (TV-10): ein Knopf mit Name und Wahl für Filter,
// Zeitraum und Sortierung.
import { describe, it, expect, afterEach } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import ChoiceMenu from '../lib/components/common/ChoiceMenu.svelte';

describe('Auswahl der Filterleiste', () => {
  let component;
  const show = (props) => { component = mount(ChoiceMenu, { target: document.body, props }); flushSync(); };
  const trigger = () => document.querySelector('button.trigger');
  const options = () => [...document.querySelectorAll('[role=option]')];
  const click = (el) => { el.dispatchEvent(new MouseEvent('click', { bubbles: true })); flushSync(); };
  const STATES = [{ id: '', label: 'Alle', count: 4 }, { id: 'neu', label: 'Ungesehen', count: 1200 }];

  afterEach(() => { unmount(component); document.body.innerHTML = ''; });

  it('zeigt bei neutraler Wahl nur den Namen, sonst auch den Wert', () => {
    show({ label: 'Sehstand', options: STATES, selected: '', neutral: '' });
    expect(trigger().textContent.trim()).toBe('Sehstand');
    expect(trigger().classList.contains('aktiv')).toBe(false);
    unmount(component);
    show({ label: 'Sehstand', options: STATES, selected: 'neu', neutral: '' });
    expect(trigger().textContent.trim()).toBe('Sehstand Ungesehen');
    expect(trigger().classList.contains('aktiv')).toBe(true);
  });

  it('nennt Sortierung und Zeitraum immer, ohne sie hervorzuheben', () => {
    show({ label: 'Zeitraum', options: STATES, selected: '', neutral: '', showValue: true });
    expect(trigger().textContent.trim()).toBe('Zeitraum Alle');
    expect(trigger().classList.contains('aktiv')).toBe(false);
  });

  it('schließt nach einer einfachen Wahl und bleibt bei mehreren offen', () => {
    const picked = [];
    show({ label: 'Sehstand', options: STATES, selected: '', neutral: '', onpick: (o) => picked.push(o.id) });
    click(trigger());
    expect(options().map((o) => o.getAttribute('aria-selected'))).toEqual(['true', 'false']);
    expect(options()[1].textContent).toContain('1.200');
    click(options()[1]);
    expect([picked, options().length]).toEqual([['neu'], 0]);
    unmount(component);
    show({ label: 'Kanal', options: STATES, selected: [], multi: true, onpick: (o) => picked.push(o.id) });
    click(trigger()); click(options()[1]);
    expect(options().length).toBe(2);
  });

  it('zählt mehrere, sucht in langen Listen und hält Gewähltes sichtbar', () => {
    const many = Array.from({ length: 80 }, (_, n) => ({ id: `k${n}`, label: `Kanal ${n}` }));
    show({ label: 'Kanal', options: many, selected: ['k3', 'k79'], multi: true, limit: 10 });
    expect(trigger().textContent.trim()).toBe('Kanal 2');
    click(trigger());
    expect(options()[0].textContent).toContain('Kanal 79');
    expect(options().length).toBe(11);
    const field = document.querySelector('input');
    field.value = '7'; field.dispatchEvent(new Event('input', { bubbles: true })); flushSync();
    expect(options().every((o) => o.textContent.includes('7'))).toBe(true);
  });
});
