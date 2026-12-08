'use strict';
(() => {
  const storageKey = 'quantlab-theme';
  const choices = new Set(['system', 'light', 'dark']);
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  let preference = 'system';
  try {
    const saved = localStorage.getItem(storageKey);
    if (choices.has(saved)) preference = saved;
  } catch { /* The appearance control also works when storage is unavailable. */ }

  function apply() {
    const theme = preference === 'system' ? (system.matches ? 'dark' : 'light') : preference;
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
    const chrome = document.querySelector('meta[name="theme-color"]');
    if (chrome) chrome.content = theme === 'dark' ? '#121110' : '#faf8f3';
    const control = document.getElementById('theme-select');
    if (control) control.value = preference;
  }

  function select(value) {
    preference = choices.has(value) ? value : 'system';
    try { localStorage.setItem(storageKey, preference); } catch { /* Keep the current tab usable. */ }
    apply();
  }

  // The synchronous head script applies the saved appearance before CSS paints.
  apply();
  system.addEventListener('change', () => { if (preference === 'system') apply(); });
  window.addEventListener('storage', event => {
    if (event.key !== storageKey && event.key !== null) return;
    preference = choices.has(event.newValue) ? event.newValue : 'system';
    apply();
  });
  document.addEventListener('DOMContentLoaded', () => {
    const control = document.getElementById('theme-select');
    if (!control) return;
    control.value = preference;
    control.addEventListener('change', () => select(control.value));
  });
})();
