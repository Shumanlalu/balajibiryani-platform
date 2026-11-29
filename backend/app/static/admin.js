/* Balaji Biryani Admin — tiny vanilla helper layer. No frameworks, no build step. */
'use strict';

const $ = (id) => document.getElementById(id);

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function human(key) {
  return String(key).replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function money(cents) {
  if (cents === undefined || cents === null || cents === '') return '—';
  return '₹' + (Number(cents) / 100).toFixed(2);
}

function setText(id, value) { const el = $(id); if (el) el.textContent = value ?? '—'; }

function unwrap(resp) {
  if (!resp) return [];
  let d = resp.data !== undefined ? resp.data : resp;
  if (Array.isArray(d)) return d;
  if (Array.isArray(d.items)) return d.items;
  if (d.results && Array.isArray(d.results)) return d.results;
  return [];
}

let toastTimer = null;
function toast(message, isError = false) {
  const el = $('toast');
  if (!el) return;
  el.textContent = message;
  el.className = 'toast show' + (isError ? ' error' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = 'toast'; }, 3600);
}

function friendlyError(error) {
  const msg = error && error.message ? error.message : 'Our digital chef dropped a plate. Please try again.';
  toast(msg, true);
  console.error('[Balaji Biryani admin]', error);
}

async function api(path, options = {}) {
  const method = options.method || 'GET';
  const headers = Object.assign({}, options.headers || {});
  let body;
  if (options.body instanceof FormData) {
    body = options.body;
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.body);
  }
  const response = await fetch(path, {method, headers, body, credentials: 'same-origin'});
  if (response.status === 401) {
    window.location.href = '/admin/refresh-token';
    throw new Error('Session expired. Signing you back in…');
  }
  let payload = null;
  try { payload = await response.json(); } catch (_) { /* non-JSON response */ }
  if (!response.ok) {
    const err = payload && payload.error ? payload.error : null;
    const e = new Error((err && err.message) || 'Something went wrong. Please try again.');
    e.code = err && err.code;
    e.retryable = err && err.retryable;
    throw e;
  }
  return payload || {};
}

function showLoading(id, message) {
  const el = $(id);
  if (el) el.innerHTML = '<div class="loading">' + esc(message || 'Loading…') + '</div>';
}

function renderTable(id, rows, columns, options = {}) {
  const el = $(id);
  if (!el) return;
  if (!Array.isArray(rows) || rows.length === 0) {
    el.innerHTML = '<div class="empty">' + esc(options.empty || 'Nothing here yet.') + '</div>';
    return;
  }
  const cols = (columns || []).map(c => '<th>' + esc(c.label || human(c.key)) + '</th>');
  if (options.actions) cols.push('<th>Actions</th>');
  const body = rows.map((row, index) => {
    const cells = (columns || []).map(c => {
      const v = row[c.key];
      let html;
      if (c.badge) {
        html = '<span class="badge status-' + esc(v) + '">' + esc(human(v || '—')) + '</span>';
      } else if (c.money) {
        html = esc(money(v));
      } else if (v === true || v === false) {
        html = '<span class="badge">' + (v ? 'Yes' : 'No') + '</span>';
      } else if (v === undefined || v === null || v === '') {
        html = '—';
      } else if (typeof v === 'object') {
        html = esc(JSON.stringify(v));
      } else {
        html = esc(v);
      }
      return '<td>' + html + '</td>';
    }).join('');
    let actionsCell = '';
    if (options.actions) {
      const actions = options.actions(row) || [];
      actionsCell = '<td><div class="actions">' + actions.map((a, i) =>
        '<button class="' + esc(a.cls || 'btn tiny ghost') + '" data-row="' + index + '" data-action="' + i + '">' + esc(a.label) + '</button>'
      ).join('') + '</div></td>';
    }
    return '<tr>' + cells + actionsCell + '</tr>';
  }).join('');
  el.innerHTML = '<table><thead><tr>' + cols.join('') + '</tr></thead><tbody>' + body + '</tbody></table>';
  if (options.actions) {
    el.querySelectorAll('button[data-row]').forEach(btn => {
      btn.addEventListener('click', () => {
        const row = rows[Number(btn.dataset.row)];
        const action = options.actions(row)[Number(btn.dataset.action)];
        if (action && typeof action.fn === 'function') action.fn(row);
      });
    });
  }
}

function openModal(title, html) {
  $('modalTitle').textContent = title;
  $('modalBody').innerHTML = html;
  $('modal').hidden = false;
  window.__modalSaveHandler = null;
  window.__editing = null;
}

function closeModal() {
  $('modal').hidden = true;
  $('modalBody').innerHTML = '';
  window.__modalSaveHandler = null;
}

document.addEventListener('DOMContentLoaded', () => {
  // Safety: never leave the dialog covering the page on a fresh load.
  if ($('modal') && !$('modalBody')?.innerHTML.trim()) $('modal').hidden = true;
  let modalSaveInFlight = false;
  $('modalSave')?.addEventListener('click', async () => {
    if (modalSaveInFlight) return;
    const handler = window.__modalSaveHandler;
    if (typeof handler !== 'function') {
      toast('Nothing to save in this dialog.', true);
      return;
    }
    const button = $('modalSave');
    const originalText = button.textContent;
    modalSaveInFlight = true;
    button.disabled = true;
    button.textContent = 'Saving…';
    try { await handler(); }
    finally {
      modalSaveInFlight = false;
      button.disabled = false;
      button.textContent = originalText;
    }
  });
  $('modalClose')?.addEventListener('click', closeModal);
  $('modalCancel')?.addEventListener('click', closeModal);
  $('modal')?.addEventListener('click', e => { if (e.target === $('modal')) closeModal(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });
  const menuBtn = $('menuBtn');
  menuBtn?.addEventListener('click', () => $('sidebar').classList.toggle('open'));
  const filter = $('navFilter');
  filter?.addEventListener('input', () => {
    const q = filter.value.trim().toLowerCase();
    document.querySelectorAll('.nav-item').forEach(item => {
      item.style.display = item.textContent.toLowerCase().includes(q) ? '' : 'none';
    });
  });
  const clock = $('clock');
  if (clock) {
    const tick = () => { clock.textContent = new Date().toLocaleString('en-IN', {hour:'2-digit',minute:'2-digit',day:'numeric',month:'short'}); };
    tick(); setInterval(tick, 60000);
  }
});
