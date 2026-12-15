// ── ΔΙΚΑΙΩΜΑ ΚΑΤΑΧΩΡΗΣΗΣ (lease) + ΣΥΓΧΡΟΝΙΣΜΟΣ ΒΑΣΗΣ ───────────────────────────
// Ένας μόνο υπολογιστής γράφει κάθε φορά. Το bridge απορρίπτει τις αλλαγές όταν δεν έχεις το δικαίωμα·
// εδώ δείχνουμε την κατάσταση και τα κουμπιά απόκτησης/ανάληψης/φόρτωσης. Το polling διαβάζει την
// τελευταία γνωστή κατάσταση (χωρίς I/O στον προορισμό) — η ανανέωση και ο συγχρονισμός της βάσης
// τρέχουν στη main διεργασία κάθε ~90s (backend/lease.py, backend/dbsync.py).
import { py, escapeHtml, showConfirm } from './utils.js';

let _last = null;
let _seenDataVersion = null;

function _fmtWhen(iso) {
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleString('el-GR', { dateStyle: 'short', timeStyle: 'short' });
}

function _row(text, btn = '') {
  return `<div class="lease-row"><div style="flex:1;min-width:0;">${text}</div>${btn}</div>`;
}

function _render(st) {
  const el = document.getElementById('lease-banner');
  if (!el) return;
  _last = st;

  // Μετά από αυτόματη φόρτωση νεότερης βάσης: ανανέωση της ανοιχτής σελίδας.
  if (st && typeof st.data_version === 'number') {
    if (_seenDataVersion !== null && st.data_version > _seenDataVersion) window._reloadCurrentPage?.();
    _seenDataVersion = st.data_version;
  }

  const rows = [];
  const sy = (st && st.sync) || {};
  const ho = st && st.handover;

  // 'disabled' = δεν έχει οριστεί προορισμός (ένας υπολογιστής)· τότε δεν εμφανίζεται τίποτα.
  if (st && st.mode !== 'disabled') {
    if (ho && ho.status === 'waiting') {
      rows.push(_row(`⏳ <b>Αίτημα παράδοσης</b> στον ${escapeHtml(ho.holder || 'κάτοχο')} — αναμονή (${ho.elapsed}/${ho.timeout}″)…`));
    } else if (!st.can_write && !st.sync_block) {
      if (st.mode === 'other') {
        const gave = st.handover_in ? ' (το παρέδωσες εσύ — η βάση ανέβηκε στον NAS)' : '';
        const stale = st.holder_stale_seconds ? `<div style="font-size:12px;opacity:.85;margin-top:2px;">⚠️ Δεν έχει δώσει σημείο ζωής εδώ και ${Math.round(st.holder_stale_seconds / 60)} λεπτά — ίσως είναι κλειστός ή χωρίς δίκτυο. Με την «Ανάληψη» θα ζητηθεί παράδοση και, αν δεν απαντήσει, θα γίνει αναγκαστική ανάληψη.</div>` : '';
        rows.push(_row(`🔒 <b>Μόνο προβολή</b> — το δικαίωμα καταχώρησης το έχει ο ${escapeHtml(st.holder || 'άλλος χρήστης')}${gave}.${stale}`,
          `<button class="btn btn-sm btn-outline" onclick="leaseTakeover()">Ανάληψη</button>`));
      } else if (st.mode === 'checking') {
        // Πρώτος έλεγχος στην εκκίνηση σε εξέλιξη — χωρίς κουμπί, δεν έχει επαληθευτεί τίποτα ακόμα.
        rows.push(_row('⏳ <b>Έλεγχος δικαιώματος καταχώρησης…</b> (προσωρινά μόνο προβολή)'));
      } else if (st.mode === 'unknown') {
        let t = '🔒 <b>Μόνο προβολή</b> — κανένας προορισμός (NAS/cloud) δεν απαντά, δεν μπορώ να επαληθεύσω ότι δεν γράφει άλλος.';
        const errs = (st.destinations || []).map(d => d.error).filter(Boolean);
        if (errs.length) t += `<div style="font-size:12px;opacity:.85;margin-top:2px;">${errs.map(escapeHtml).join(' · ')}</div>`;
        rows.push(_row(t, `<button class="btn btn-sm btn-outline" onclick="leaseAcquire()">Επανέλεγχος</button>`));
      } else {
        rows.push(_row('🔒 <b>Μόνο προβολή</b> — δεν έχεις ακόμα το δικαίωμα καταχώρησης (κανείς άλλος δεν γράφει αυτή τη στιγμή).',
          `<button class="btn btn-sm btn-outline" onclick="leaseAcquire()">Απόκτηση δικαιώματος</button>`));
      }
    }

    // Νεότερη βάση στον NAS ενώ υπάρχουν τοπικές αλλαγές που δεν έχουν ανέβει (ή η τοπική δεν έχει ποτέ συγχρονιστεί).
    if (sy.status === 'conflict') {
      const by = sy.remote_by ? ` από ${escapeHtml(sy.remote_by)}` : '';
      const when = sy.remote_uploaded ? ` (${escapeHtml(_fmtWhen(sy.remote_uploaded))})` : '';
      rows.push(_row(
        `🔄 <b>Βρέθηκε νεότερη βάση στον NAS</b>${by}${when}. Η τοπική βάση έχει αλλαγές που δεν έχουν ανέβει· ` +
        `με τη φόρτωση η τοπική αποθηκεύεται χωριστά (<code>expvault_presync_…db</code>) και <b>δεν συγχωνεύεται</b>.`,
        `<button class="btn btn-sm btn-outline" onclick="syncLoad()">Φόρτωση νεότερης</button>`));
    } else if (st.can_write && sy.guard_error) {
      rows.push(_row(
        `🛡️ <b>Η βάση δεν ανέβηκε στον NAS (προστασία)</b> — ${escapeHtml(sy.guard_error)}`,
        `<button class="btn btn-sm btn-outline" onclick="syncPushForce()">Ανέβασμα παρ' όλα αυτά</button>`));
    } else if (st.can_write && sy.pending && (sy.status === 'unreachable' || sy.status === 'error')) {
      rows.push(_row('⚠️ <b>Υπάρχουν αλλαγές που δεν έχουν ανεβεί στον NAS</b> — θα ανέβουν αυτόματα όταν επανέλθει.'));
    }
  }

  if (!rows.length) { el.style.display = 'none'; return; }
  el.innerHTML = rows.join('');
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

let _pollTimer = null;

// Μετά το αίτημα παράδοσης: poll ανά 2″ μέχρι να ολοκληρωθεί (done) ή να λήξει το timeout (forced).
function _waitHandover() {
  if (_pollTimer) clearInterval(_pollTimer);
  _pollTimer = setInterval(async () => {
    try {
      const st = await py('lease_poll');
      _render(st);
      const h = st.handover;
      if (!h || h.status === 'waiting') return;
      clearInterval(_pollTimer); _pollTimer = null;
      if (st.can_write) {
        window._showToast?.(h.status === 'forced'
          ? '⚠️ Ο κάτοχος δεν απάντησε σε ' + h.timeout + '″ — ανέλαβες το δικαίωμα (η προηγούμενη βάση κρατήθηκε χωριστά)'
          : '✅ Ο ' + (h.holder || 'κάτοχος') + ' παρέδωσε το δικαίωμα καταχώρησης', h.status === 'forced' ? 'warn' : 'success');
      } else {
        window._showToast?.('⚠️ Η παράδοση ολοκληρώθηκε αλλά η βάση χρειάζεται φόρτωση (δες το banner)', 'warn');
      }
    } catch (e) { clearInterval(_pollTimer); _pollTimer = null; window._showToast?.('⚠️ ' + e.message, 'error'); }
  }, 2000);
}

export function leaseTakeover() {
  const who = _last?.holder || 'ο άλλος χρήστης';
  showConfirm(
    `Θα ζητηθεί από τον ${who} να παραδώσει το δικαίωμα καταχώρησης: η εφαρμογή του θα ανεβάσει τη βάση και θα περάσει σε «μόνο προβολή». Αν δεν απαντήσει σε 20″ (π.χ. είναι κλειστός ή χωρίς δίκτυο), το δικαίωμα θα αναληφθεί αναγκαστικά και ό,τι δεν έχει ανέβει από τον υπολογιστή του δεν θα περιλαμβάνεται στη δική σου βάση. Να ζητηθεί παράδοση;`,
    async () => {
      try {
        const st = await py('lease_request_takeover');
        _render(st);
        if (st.handover && st.handover.status === 'waiting') _waitHandover();
        else window._showToast?.(st.can_write ? '✅ Έχεις το δικαίωμα καταχώρησης' : '⚠️ Η ανάληψη δεν ολοκληρώθηκε', st.can_write ? 'success' : 'warn');
      } catch (e) { window._showToast?.('⚠️ ' + e.message, 'error'); }
    });
}

export function syncLoad() {
  showConfirm(
    'Θα φορτωθεί η νεότερη βάση από τον NAS. Η τοπική βάση, με τις αλλαγές που δεν έχουν ανέβει, θα αποθηκευτεί χωριστά στο φάκελο δεδομένων (expvault_presync_…db) και δεν θα συγχωνευθεί. Να γίνει φόρτωση;',
    async () => {
      try {
        const st = await py('sync_load');
        _render(st);
        const r = st.load_result || {};
        if (r.ok) {
          window._showToast?.('✅ Φορτώθηκε η νεότερη βάση' + (r.saved_local ? ' — η τοπική αποθηκεύτηκε χωριστά' : ''), 'success');
          window._reloadCurrentPage?.();
        } else if (r.guard) {
          // Η προστασία (dbsync._guard) κράτησε τη φόρτωση — ρητή επιβεβαίωση για να προχωρήσει.
          showConfirm(
            `${r.error} — Να φορτωθεί παρ' όλα αυτά; (η τοπική βάση αποθηκεύεται χωριστά)`,
            async () => {
              try {
                const st2 = await py('sync_load', { force: true });
                _render(st2);
                const r2 = st2.load_result || {};
                window._showToast?.(r2.ok ? '✅ Φορτώθηκε η νεότερη βάση' : '⚠️ Η φόρτωση απέτυχε: ' + (r2.error || ''), r2.ok ? 'success' : 'error');
                if (r2.ok) window._reloadCurrentPage?.();
              } catch (e) { window._showToast?.('⚠️ ' + e.message, 'error'); }
            });
        } else {
          window._showToast?.('⚠️ Η φόρτωση απέτυχε: ' + (r.error || ''), 'error');
        }
      } catch (e) { window._showToast?.('⚠️ ' + e.message, 'error'); }
    });
}

export function syncPushForce() {
  showConfirm(
    `Η προστασία κράτησε το ανέβασμα της βάσης (φαίνεται κενή ή πολύ μικρότερη από αυτή στον NAS). Αν ο καθαρισμός ήταν σκόπιμος, το ανέβασμα θα αντικαταστήσει τη βάση του NAS. Να ανέβει παρ' όλα αυτά;`,
    async () => {
      try {
        const st = await py('sync_push_force');
        _render(st);
        const r = st.push_result || {};
        window._showToast?.(r.ok ? '✅ Η βάση ανέβηκε στον NAS' : '⚠️ Το ανέβασμα απέτυχε: ' + (r.error || ''), r.ok ? 'success' : 'error');
      } catch (e) { window._showToast?.('⚠️ ' + e.message, 'error'); }
    });
}
