// ── ΔΙΚΑΙΩΜΑ ΚΑΤΑΧΩΡΗΣΗΣ (lease) ─────────────────────────────────────────────
// Ένας μόνο υπολογιστής γράφει κάθε φορά. Το bridge απορρίπτει τις αλλαγές όταν δεν έχεις το δικαίωμα·
// εδώ δείχνουμε την κατάσταση και τα κουμπιά απόκτησης/ανάληψης. Το polling διαβάζει την τελευταία
// γνωστή κατάσταση (χωρίς I/O στον προορισμό) — η ανανέωση τρέχει στη main διεργασία κάθε ~90s.
import { py, escapeHtml, showConfirm } from './utils.js';

let _last = null;

function _render(st) {
  const el = document.getElementById('lease-banner');
  if (!el) return;
  _last = st;
  // 'disabled' = δεν έχει οριστεί προορισμός (ένας υπολογιστής)· 'mine' = έχεις το δικαίωμα.
  if (!st || st.can_write || st.mode === 'disabled') { el.style.display = 'none'; return; }

  let text, btn = '';
  if (st.mode === 'other') {
    text = `🔒 <b>Μόνο προβολή</b> — το δικαίωμα καταχώρησης το έχει ο ${escapeHtml(st.holder || 'άλλος χρήστης')}.`;
    btn = `<button class="btn btn-sm btn-outline" onclick="leaseTakeover()">Ανάληψη</button>`;
  } else if (st.mode === 'unknown') {
    text = '🔒 <b>Μόνο προβολή</b> — κανένας προορισμός (NAS/cloud) δεν απαντά, δεν μπορώ να επαληθεύσω ότι δεν γράφει άλλος.';
    const errs = (st.destinations || []).map(d => d.error).filter(Boolean);
    if (errs.length) text += `<div style="font-size:12px;opacity:.85;margin-top:2px;">${errs.map(escapeHtml).join(' · ')}</div>`;
    btn = `<button class="btn btn-sm btn-outline" onclick="leaseAcquire()">Επανέλεγχος</button>`;
  } else {
    text = '🔒 <b>Μόνο προβολή</b> — δεν έχεις ακόμα το δικαίωμα καταχώρησης (κανείς άλλος δεν γράφει αυτή τη στιγμή).';
    btn = `<button class="btn btn-sm btn-outline" onclick="leaseAcquire()">Απόκτηση δικαιώματος</button>`;
  }
  el.innerHTML = `<div style="flex:1;min-width:0;">${text}</div>${btn}`;
  el.style.display = 'flex';
}

export async function refreshLeaseBanner() {
  try { _render(await py('lease_status')); } catch { /* το bridge δεν είναι έτοιμο ακόμα */ }
}

export async function leaseAcquire() {
  try {
    const st = await py('lease_acquire');
    _render(st);
    if (!st.can_write) window._showToast?.('⚠️ Δεν ήταν δυνατή η απόκτηση του δικαιώματος καταχώρησης', 'warn');
    else window._showToast?.('✅ Έχεις το δικαίωμα καταχώρησης', 'success');
  } catch (e) { window._showToast?.('⚠️ ' + e.message, 'error'); }
}

export function leaseTakeover() {
  const who = _last?.holder || 'ο άλλος χρήστης';
  showConfirm(
    `Ο ${who} έχει το δικαίωμα καταχώρησης. Αν το αναλάβεις, εκείνος θα περάσει σε «μόνο προβολή» και ό,τι δεν έχει ανέβει από τον υπολογιστή του δεν θα περιλαμβάνεται στη δική σου βάση. Να γίνει ανάληψη;`,
    async () => {
      try {
        const st = await py('lease_takeover');
        _render(st);
        window._showToast?.(st.can_write ? '✅ Ανέλαβες το δικαίωμα καταχώρησης' : '⚠️ Η ανάληψη δεν ολοκληρώθηκε', st.can_write ? 'success' : 'warn');
      } catch (e) { window._showToast?.('⚠️ ' + e.message, 'error'); }
    });
}
