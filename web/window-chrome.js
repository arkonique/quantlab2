'use strict';
// Keep frameless Minimize / Maximize / Close above every dialog.
// Native showModal() uses the top layer, which paints over #app-titlebar.
// This replaces that entry point for every caller, including workflow dialogs.
(() => {
  if (typeof HTMLDialogElement === 'undefined' || typeof HTMLDialogElement.prototype.showModal !== 'function') return;
  const stack = [];

  function titlebarHeight() {
    const bar = document.getElementById('app-titlebar');
    const height = bar ? Math.ceil(bar.getBoundingClientRect().height) : 54;
    document.documentElement.style.setProperty('--ql-titlebar-h', Math.max(54, height) + 'px');
  }

  function backdrop() {
    let node = document.getElementById('ql-sheet-backdrop');
    if (node) return node;
    const bar = document.getElementById('app-titlebar');
    if (!bar || !bar.parentNode) return null;
    node = document.createElement('div');
    node.id = 'ql-sheet-backdrop';
    node.hidden = true;
    bar.parentNode.insertBefore(node, bar.nextSibling);
    node.addEventListener('mousedown', event => {
      const top = stack[stack.length - 1];
      if (!top || !top.open) return;
      event.preventDefault();
      // Browsers deliver a modal backdrop click to the dialog element itself.
      top.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
    });
    return node;
  }

  function sync() {
    titlebarHeight();
    for (let i = stack.length - 1; i >= 0; i--) if (!stack[i].isConnected || !stack[i].open) stack.splice(i, 1);
    const open = stack.length > 0;
    document.documentElement.toggleAttribute('data-ql-sheet', open);
    const sheet = backdrop();
    if (sheet) sheet.hidden = !open;
  }

  function focusable(dialog) {
    return [...dialog.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')]
      .filter(node => !node.disabled && node.tabIndex !== -1 && !node.closest('[hidden]') && node.getClientRects().length > 0);
  }

  HTMLDialogElement.prototype.showModal = function showModal() {
    if (this.open) return;
    this.classList.add('ql-window-safe');
    this.setAttribute('aria-modal', 'true');
    const active = document.activeElement;
    if (active instanceof HTMLElement && !this.contains(active)) this.__qlReturn = active;
    this.show();
    if (!stack.includes(this)) stack.push(this);
    sync();
    const target = this.querySelector('[autofocus], [data-autofocus]') || focusable(this)[0];
    if (target && document.activeElement !== target) target.focus();
  };

  document.addEventListener('close', event => {
    const dialog = event.target;
    if (!(dialog instanceof HTMLDialogElement)) return;
    const index = stack.indexOf(dialog);
    if (index >= 0) stack.splice(index, 1);
    sync();
    const restore = dialog.__qlReturn;
    dialog.__qlReturn = null;
    const next = stack[stack.length - 1];
    if (next && next.open) {
      const field = focusable(next)[0];
      if (field) field.focus();
    } else if (restore && restore.isConnected) restore.focus({preventScroll: true});
  }, true);

  document.addEventListener('keydown', event => {
    const top = stack[stack.length - 1];
    if (!top || !top.open) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      const cancel = new Event('cancel', {bubbles: false, cancelable: true});
      top.dispatchEvent(cancel);
      if (!cancel.defaultPrevented && top.open) top.close();
      return;
    }
    if (event.key !== 'Tab') return;
    const items = focusable(top);
    if (!items.length) { event.preventDefault(); return; }
    const first = items[0], last = items[items.length - 1];
    const inside = top.contains(document.activeElement);
    if (event.shiftKey && (!inside || document.activeElement === first)) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && (!inside || document.activeElement === last)) { event.preventDefault(); first.focus(); }
  }, true);

  window.addEventListener('resize', titlebarHeight);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sync);
  else sync();
})();
