import { escapeHtml, py, fmtDate, _lock, showConfirm } from './utils.js';

// ── ΚΛΕΙΣΙΜΑ ΠΕΡΙΟΔΩΝ: λίστα, κλείσιμο έτους, αύξων αριθμός ───────────────────────
// (το κλείσιμο/ξεκλείδωμα μιας άδειας γίνεται από τη φόρμα της άδειας — js/adeies.js)

const TIPOS_LABEL = { ADEIA: 'Άδεια', ETOS: 'Έτος' };

export async function loadKleisimata() {
  const body = document.getElementById('kleisimata-body');
  if (!body) return;
  const [list, counter] = await Promise.all([py('get_kleisimata'), py('get_auxon_counter')]);
  body.innerHTML = list.map(c => {
    const active = c.katastasi === 'ENERGO';
    const scope = c.tipos === 'ADEIA' ? escapeHtml(c.arithmos_adeias || '—') : 'Όλες';
    return `<tr${active ? '' : ' style="color:var(--muted)"'}>
      <td class="mono">#${c.id}</td>
      <td>${TIPOS_LABEL[c.tipos] || escapeHtml(c.tipos)}</td>
      <td>${scope}</td>
      <td style="white-space:nowrap">${fmtDate(c.apo)} – ${fmtDate(c.eos)}</td>
      <td>${active ? '🔒 Κλειστό' : '🔓 Ξεκλείδωτο'}${c.mideniko ? ' · μηδενισμός' : ''}</td>
      <td>${escapeHtml(c.simeiosi) || ''}</td>
      <td>${active ? `<button class="btn btn-outline btn-sm" onclick="reopenKleisimo(${c.id})">🔓 Ξεκλείδωμα</button>` : ''}</td>
    </tr>`;
  }).join('') || '<tr><td colspan="7" style="padding:12px;color:var(--muted)">Δεν υπάρχουν κλεισίματα</td></tr>';
  const cur = document.getElementById('auxon-current');
  if (cur) cur.textContent = counter;
  const yr = document.getElementById('close-year-input');
  if (yr && !yr.value) yr.value = new Date().getFullYear() - 1;
}

export async function closeYear() {
  const btn = document.getElementById('close-year-btn');
  const year = parseInt(document.getElementById('close-year-input').value);
  if (!(year >= 2000 && year <= 2100)) { alert('Δώστε έγκυρο έτος.'); return; }
  const simeiosi = document.getElementById('close-year-note').value.trim() || null;
  showConfirm(`Κλείσιμο έτους ${year} για ΟΛΕΣ τις άδειες; Οι κινήσεις 01/01/${year} – 31/12/${year} κλειδώνονται και κρύβονται (δεν σβήνεται τίποτα). Πριν το κλείσιμο γίνεται backup.`, async () => {
    const _unlock = _lock(btn);
    try {
      await py('close_period', { tipos: 'ETOS', apo: `${year}-01-01`, eos: `${year}-12-31`, simeiosi });
      window._showToast?.(`🔒 Το έτος ${year} κλείστηκε.`, 'success');
      document.getElementById('close-year-note').value = '';
      await loadKleisimata();
      document.dispatchEvent(new Event('kleisimata-changed'));
    } catch (e) { alert('Σφάλμα: ' + e.message); }
    finally { _unlock(); }
  });
}

export async function reopenKleisimo(id) {
  showConfirm(`Ξεκλείδωμα του κλεισίματος #${id}; Οι κινήσεις θα ξαναγίνουν επεξεργάσιμες και ορατές.`, async () => {
    try {
      await py('reopen_period', { id });
      window._showToast?.('🔓 Ξεκλειδώθηκε.', 'success');
      await loadKleisimata();
      document.dispatchEvent(new Event('kleisimata-changed'));
    } catch (e) { alert('Σφάλμα: ' + e.message); }
  });
}

// Αύξων αριθμός: συνεχίζει πάντα — αλλάζει ΜΟΝΟ με ρητή απόφαση του χειριστή
export async function saveAuxonCounter() {
  const v = parseInt(document.getElementById('auxon-new').value);
  if (!(v >= 1)) { alert('Δώστε αριθμό ≥ 1.'); return; }
  showConfirm(`Ο επόμενος αύξων αριθμός του βιβλίου θα γίνει ${v}. Βεβαιωθείτε ότι δεν δημιουργούνται κενά ή διπλότυπα στο νόμιμο βιβλίο.`, async () => {
    try {
      await py('set_auxon_counter', { value: v });
      document.getElementById('auxon-new').value = '';
      await loadKleisimata();
    } catch (e) { alert('Σφάλμα: ' + e.message); }
  });
}
