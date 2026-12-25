// ── ΔΙΚΑΙΩΜΑ ΚΑΤΑΧΩΡΗΣΗΣ (lease) + ΣΥΓΧΡΟΝΙΣΜΟΣ ΒΑΣΗΣ ───────────────────────────
// Ένας μόνο υπολογιστής γράφει κάθε φορά. Το bridge απορρίπτει τις αλλαγές όταν δεν έχεις το δικαίωμα·
// εδώ δείχνουμε την κατάσταση και τα κουμπιά απόκτησης/ανάληψης/φόρτωσης. Το polling διαβάζει την
// τελευταία γνωστή κατάσταση (χωρίς I/O στον προορισμό) — η ανανέωση και ο συγχρονισμός της βάσης
// τρέχουν στη main διεργασία κάθε ~90s (backend/lease.py, backend/dbsync.py).
import { py, escapeHtml, showConfirm } from './utils.js';

// Το κοινό παράθυρο γράφει «Διαγραφή» — εδώ καμία ενέργεια δεν είναι διαγραφή.
const _confirm = (msg, onOk) => showConfirm(msg, onOk, 'Συνέχεια');

let _last = null;
let _seenDataVersion = null;
let _seenRequest = null;
let _refused = false;

function _fmtWhen(iso) {
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleString('el-GR', { dateStyle: 'short', timeStyle: 'short' });
}

function _row(text, btn = '') {
  return `<div class="lease-row"><div style="flex:1;min-width:0;">${text}</div>${btn}</div>`;
}

// ── Προορισμός που δεν απαντά ενώ κάποιος άλλος απαντά ────────────────────────
// Το δικαίωμα και η βάση συνεχίζουν να δουλεύουν όσο απαντά έστω ένας προορισμός, αλλά ο χειριστής πρέπει να ξέρει ότι
// ένας (π.χ. ο δεύτερος NAS, το δίχτυ ασφαλείας) λείπει. Δείχνεται μόνο αν αποτύχει σε ≥2 διαδοχικούς ελέγχους
// (ένας αποτυχημένος έλεγχος από στιγμιαίο κόλλημα του δικτύου δεν πρέπει να τρομάζει).
const _FAILS_TO_SHOW = 2;
const _destFails = new Map();            // προορισμός → διαδοχικοί αποτυχημένοι έλεγχοι
let _destChecked = null;                  // `checked` του τελευταίου έλεγχου που μετρήθηκε
let _hbPaths = new Set();                 // προορισμοί «μόνο παρουσία/δικαίωμα» (heartbeat_paths)
let _hbFetched = 0;

function _refreshHbPaths() {
  if (Date.now() - _hbFetched < 60000) return;
  _hbFetched = Date.now();
  py('get_backup_config').then(c => { _hbPaths = new Set((c && c.heartbeat_paths) || []); }).catch(() => {});
}

function _shortDest(p) {
  const parts = String(p).split(/[\\/]+/).filter(Boolean);
  if (/^[A-Za-z]:$/.test(parts[0] || '') || String(p).includes(':') && !String(p).startsWith('\\\\')) return String(p);   // C:\…, remote:path
  return parts.length > 3 ? `\\\\${parts[0]}\\…\\${parts[parts.length - 1]}` : `\\\\${parts.join('\\')}`;
}

// Επιστρέφει τους προορισμούς που αποτυγχάνουν ≥2 φορές ενώ ένας άλλος απαντά.
export function partialDestinationFailures(st) {
  const dests = (st && st.destinations) || [];
  if (!st || ['disabled', 'checking', 'unknown'].includes(st.mode) || !dests.length) { _destFails.clear(); return []; }
  if (st.checked && st.checked !== _destChecked) {          // μέτρηση μόνο σε νέο έλεγχο (όχι σε κάθε επανασχεδίαση)
    _destChecked = st.checked;
    const names = new Set(dests.map(d => d.destination));
    for (const k of [..._destFails.keys()]) if (!names.has(k)) _destFails.delete(k);
    for (const d of dests) _destFails.set(d.destination, d.ok ? 0 : (_destFails.get(d.destination) || 0) + 1);
  }
  if (!dests.some(d => d.ok)) return [];                   // κανένας δεν απαντά: το αναλαμβάνει το «κανένας προορισμός»
  return dests.filter(d => !d.ok && (_destFails.get(d.destination) || 0) >= _FAILS_TO_SHOW);
}

export function renderLeaseStatus(st) { _render(st); }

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

  // Κάτοχος: αίτημα παράδοσης που περιμένει απάντηση.
  const rq = st && st.handover_request;
  if (rq) {
    rows.push(_row(
      `📨 <b>Ο ${escapeHtml(rq.from || 'άλλος χρήστης')} ζητά το δικαίωμα καταχώρησης.</b> Αν δεν απαντήσεις σε ${rq.remaining}″ θα παραδοθεί αυτόματα.`,
      `<button class="btn btn-sm btn-outline" onclick="leaseAnswer(true)">Παράδοση</button> ` +
      `<button class="btn btn-sm btn-outline" onclick="leaseAnswer(false)">Όχι τώρα</button>`));
    if (rq.id !== _seenRequest) {
      _seenRequest = rq.id;
      window._showToast?.('📨 Ο ' + (rq.from || 'άλλος χρήστης') + ' ζητά το δικαίωμα καταχώρησης — δες το μήνυμα πάνω', 'warn');
    }
  }

  // Κάτοχος: υπενθύμιση μετά από «Όχι τώρα», αλλιώς κουμπί για να αφήσει το δικαίωμα.
  if (st && st.mode === 'mine' && st.can_write && !rq) {
    if (st.declined) {
      rows.push(_row(`✋ <b>Ο ${escapeHtml(st.declined.from || 'άλλος χρήστης')} περιμένει το δικαίωμα</b> (απάντησες «Όχι τώρα»).`,
        `<button class="btn btn-sm btn-outline" onclick="leaseHandNow()">Παράδοση τώρα</button>`));
    } else {
      rows.push(_row('✏️ Έχεις το δικαίωμα καταχώρησης.',
        `<button class="btn btn-sm btn-outline" onclick="leaseGiveUp()">Άφησε το δικαίωμα</button>`));
    }
  }
  // Αναλαμβάνων: μας παραδόθηκε αργότερα, μετά από «Όχι τώρα».
  if (_refused && ho && ho.status === 'done' && st.can_write) window._showToast?.('✅ Ο ' + (ho.holder || 'κάτοχος') + ' σου παρέδωσε το δικαίωμα καταχώρησης', 'success');
  _refused = !!ho && ho.status === 'refused';

  // 'disabled' = δεν έχει οριστεί προορισμός (ένας υπολογιστής)· τότε δεν εμφανίζεται τίποτα.
  if (st && st.mode !== 'disabled') {
    if (ho && ho.status === 'waiting') {
      rows.push(_row(`⏳ <b>Αίτημα παράδοσης</b> στον ${escapeHtml(ho.holder || 'κάτοχο')} — αναμονή (${ho.elapsed}/${ho.timeout}″)…`));
    } else if (!st.can_write && !st.sync_block && !st.pull_block) {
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
    } else if (st.pull_block) {
      // Έχουμε το δικαίωμα αλλά η νεότερη βάση του NAS δεν φορτώθηκε — δεν επιτρέπεται εγγραφή στην παλιά.
      rows.push(_row(
        `🔄 <b>Δεν φορτώθηκε η νεότερη βάση του NAS — μόνο προβολή μέχρι να φορτωθεί.</b> Δεν έχεις τοπικές αλλαγές που θα χαθούν.` +
        `<div style="font-size:12px;opacity:.85;margin-top:2px;">${escapeHtml(sy.pull_error || '')}</div>`,
        `<button class="btn btn-sm btn-outline" onclick="syncLoad()">Φόρτωση νεότερης</button>`));
    } else if (st.can_write && sy.guard_error) {
      rows.push(_row(
        `🛡️ <b>Η βάση δεν ανέβηκε στον NAS (προστασία)</b> — ${escapeHtml(sy.guard_error)}`,
        `<button class="btn btn-sm btn-outline" onclick="syncPushForce()">Ανέβασμα παρ' όλα αυτά</button>`));
    } else if (st.can_write && sy.pending && (sy.status === 'unreachable' || sy.status === 'error')) {
      rows.push(_row('⚠️ <b>Υπάρχουν αλλαγές που δεν έχουν ανεβεί στον NAS</b> — θα ανέβουν αυτόματα όταν επανέλθει.'));
    }
  }

  // Προορισμός δεδομένων που απαντά αλλά έχει παλιά βάση (έμεινε πίσω)· ο κάτοχος τον ενημερώνει στον επόμενο κύκλο
  if (st && st.can_write && st.sync && Array.isArray(st.sync.lagging) && st.sync.lagging.length) {
    for (const l of st.sync.lagging) {
      rows.push(_row(
        `🔄 <b>Ο προορισμός «${escapeHtml(_shortDest(l.destination))}» δεν έχει την τελευταία βάση</b> ` +
        `(έχει έκδοση ${l.version}, η τρέχουσα είναι ${st.sync.remote_version}). Θα ενημερωθεί αυτόματα στον επόμενο κύκλο.`));
    }
  }

  // Προορισμός που δεν απαντά ενώ άλλος απαντά (η εργασία συνεχίζεται, αλλά κάτι δεν δουλεύει)
  if (st && st.mode !== 'disabled') {
    _refreshHbPaths();
    for (const d of partialDestinationFailures(st)) {
      const hb = _hbPaths.has(d.destination);
      const err = d.error ? `<div style="font-size:12px;opacity:.85;margin-top:2px;">${escapeHtml(d.error)}</div>` : '';
      rows.push(_row(hb
        ? `⚠️ <b>Ο προορισμός παρουσίας/δικαιώματος «${escapeHtml(_shortDest(d.destination))}» δεν απαντά.</b> Η εργασία συνεχίζεται, αλλά το δικαίωμα καταχώρησης προστατεύεται μόνο από τους υπόλοιπους προορισμούς.${err}`
        : `⚠️ <b>Ο προορισμός «${escapeHtml(_shortDest(d.destination))}» δεν απαντά.</b> Η εργασία συνεχίζεται, αλλά η βάση και τα PDF αδειών δεν ανεβαίνουν εκεί — δεν έχει ενημερωμένο αντίγραφο μέχρι να επανέλθει.${err}`));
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
  let busy = false;                       // αργός NAS/cloud: μην τρέχουν δύο polls μαζί (αλλιώς πολλαπλά μηνύματα)
  _pollTimer = setInterval(async () => {
    if (busy) return;
    busy = true;
    try {
      const st = await py('lease_poll');
      _render(st);
      const h = st.handover;
      if (!h || h.status === 'waiting') return;
      clearInterval(_pollTimer); _pollTimer = null;
      if (h.status === 'refused') {
        window._showToast?.('✋ Ο ' + (h.holder || 'κάτοχος') + ' απάντησε «Όχι τώρα» — το δικαίωμα μένει σε αυτόν', 'warn');
      } else if (st.can_write) {
        window._showToast?.(h.status === 'forced'
          ? '⚠️ Ο κάτοχος δεν απάντησε σε ' + h.timeout + '″ — ανέλαβες το δικαίωμα (η προηγούμενη βάση κρατήθηκε χωριστά)'
          : '✅ Ο ' + (h.holder || 'κάτοχος') + ' παρέδωσε το δικαίωμα καταχώρησης', h.status === 'forced' ? 'warn' : 'success');
      } else {
        window._showToast?.('⚠️ Η παράδοση ολοκληρώθηκε αλλά η βάση χρειάζεται φόρτωση (δες το banner)', 'warn');
      }
    } catch (e) { clearInterval(_pollTimer); _pollTimer = null; window._showToast?.('⚠️ ' + e.message, 'error'); }
    finally { busy = false; }
  }, 2000);
}

export function leaseTakeover() {
  const who = _last?.holder || 'ο άλλος χρήστης';
  _confirm(
    `Θα ζητηθεί από τον ${who} να παραδώσει το δικαίωμα καταχώρησης: η εφαρμογή του θα ανεβάσει τη βάση και θα περάσει σε «μόνο προβολή». Ο ίδιος μπορεί να απαντήσει «Όχι τώρα». Αν δεν απαντήσει καθόλου, η παράδοση γίνεται αυτόματα· αν σε 75″ δεν υπάρξει καμία ανταπόκριση (π.χ. είναι κλειστός ή χωρίς δίκτυο), το δικαίωμα θα αναληφθεί αναγκαστικά και ό,τι δεν έχει ανέβει από τον υπολογιστή του δεν θα περιλαμβάνεται στη δική σου βάση. Να ζητηθεί παράδοση;`,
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
  _confirm(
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
          _confirm(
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
  _confirm(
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

export async function leaseAnswer(accept) {
  try {
    const st = await py('lease_handover_answer', { accept });
    _render(st);
    if (accept && !st.can_write) window._showToast?.('✅ Παρέδωσες το δικαίωμα καταχώρησης', 'success');
    else if (accept) window._showToast?.('⚠️ Η παράδοση δεν έγινε: ' + (st.error || ''), 'warn');
  } catch (e) { window._showToast?.('⚠️ ' + e.message, 'error'); }
}

async function _leaveLease(cmd, done) {
  try {
    const st = await py(cmd);
    _render(st);
    if (st.release_error) window._showToast?.('⚠️ ' + st.release_error, 'error');
    else window._showToast?.(done, 'success');
  } catch (e) { window._showToast?.('⚠️ ' + e.message, 'error'); }
}

export function leaseHandNow() {
  return _leaveLease('lease_hand_now', '✅ Παρέδωσες το δικαίωμα καταχώρησης');
}

export function leaseGiveUp() {
  _confirm(
    'Θα ανέβει η βάση στον NAS και θα αφήσεις το δικαίωμα καταχώρησης. Θα περάσεις σε «μόνο προβολή» χωρίς να κλείσει το πρόγραμμα. Να αφεθεί;',
    () => _leaveLease('lease_give_up', '✅ Άφησες το δικαίωμα καταχώρησης'));
}
