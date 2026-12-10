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

  let removalWatch = null;

  function sync() {
    titlebarHeight();
    for (let i = stack.length - 1; i >= 0; i--) if (!stack[i].isConnected || !stack[i].open) stack.splice(i, 1);
    const open = stack.length > 0;
    document.documentElement.toggleAttribute('data-ql-sheet', open);
    const sheet = backdrop();
    if (sheet) sheet.hidden = !open;
    if (open) ensureWatch();
    else stopWatch();
  }

  // React removes a dialog from the page before its close() cleanup runs, and some
  // dialogs never call close(). A document-level close listener never sees that, so
  // the dimmer has to drop as soon as the dialog leaves the document.
  function trackedDialogs(node) {
    if (!stack.length || !node || node.nodeType !== 1) return [];
    const found = [];
    if (node instanceof HTMLDialogElement && stack.includes(node)) found.push(node);
    if (typeof node.querySelectorAll === 'function') {
      for (const dialog of node.querySelectorAll('dialog')) if (stack.includes(dialog)) found.push(dialog);
    }
    return found;
  }

  function ensureWatch() {
    if (removalWatch || !stack.length || !document.documentElement) return;
    removalWatch = new MutationObserver(() => {
      const gone = stack.filter(dialog => !dialog.isConnected || !dialog.open);
      for (const dialog of gone) release(dialog);
    });
    removalWatch.observe(document.documentElement, {childList: true, subtree: true});
  }

  function stopWatch() {
    if (stack.length || !removalWatch) return;
    removalWatch.disconnect();
    removalWatch = null;
  }

  function release(dialog) {
    const index = stack.indexOf(dialog);
    if (index < 0) return;
    stack.splice(index, 1);
    const restore = dialog.__qlReturn;
    dialog.__qlReturn = null;
    sync();
    const next = stack[stack.length - 1];
    if (next && next.isConnected && next.open) {
      const field = focusable(next)[0];
      if (field) field.focus();
    } else if (restore && restore.isConnected) restore.focus({preventScroll: true});
  }

  function focusable(dialog) {
    return [...dialog.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')]
      .filter(node => !node.disabled && node.tabIndex !== -1 && !node.closest('[hidden]') && node.getClientRects().length > 0);
  }

  const nativeClose = HTMLDialogElement.prototype.close;
  HTMLDialogElement.prototype.close = function close() {
    const tracked = stack.includes(this);
    nativeClose.apply(this, arguments);
    if (tracked) release(this);
  };
  const nativeRemoveChild = Node.prototype.removeChild;
  Node.prototype.removeChild = function removeChild(child) {
    const tracked = trackedDialogs(child);
    const result = nativeRemoveChild.call(this, child);
    for (const dialog of tracked) if (!dialog.isConnected || !dialog.open) release(dialog);
    return result;
  };
  if (typeof Element.prototype.remove === 'function') {
    const nativeRemove = Element.prototype.remove;
    Element.prototype.remove = function remove() {
      const tracked = trackedDialogs(this);
      const result = nativeRemove.call(this);
      for (const dialog of tracked) if (!dialog.isConnected || !dialog.open) release(dialog);
      return result;
    };
  }

  HTMLDialogElement.prototype.showModal = function showModal() {
    if (this.open) return;
    this.classList.add('ql-window-safe');
    this.setAttribute('aria-modal', 'true');
    const active = document.activeElement;
    if (active instanceof HTMLElement && !this.contains(active)) this.__qlReturn = active;
    if (!this.__qlSheet) {
      this.__qlSheet = true;
      this.addEventListener('close', () => release(this));
    }
    this.show();
    if (!stack.includes(this)) stack.push(this);
    sync();
    const target = this.querySelector('[autofocus], [data-autofocus]') || focusable(this)[0];
    if (target && document.activeElement !== target) target.focus();
  };

  document.addEventListener('close', event => {
    if (event.target instanceof HTMLDialogElement) release(event.target);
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
