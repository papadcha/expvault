// ── HTML ESCAPING ────────────────────────────────────────────────────────────
// Χρήση σε κείμενο που προέρχεται από εξωτερικές πηγές (π.χ. αναγνώριση PDF)
// πριν την εισαγωγή του σε innerHTML, ώστε να μην ερμηνεύεται ως markup.
export function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// ── ΠΕΔΙΑ ΗΜΕΡΟΜΗΝΙΑΣ: ΕΤΟΣ ΜΕ 2 ΨΗΦΙΑ ──────────────────────────────────────────
// Στο πεδίο ημερομηνίας, «30» στο έτος γίνεται 0030 (όχι 2030) και περνούσε ως έγκυρη (παρελθοντική) ημερομηνία.
// Όταν ο χειριστής φύγει από το πεδίο, έτος 1-99 διορθώνεται σε 2000+έτος (π.χ. 30 → 2030) και το λέμε με ένα μήνυμα.
// Event delegation στο document: καλύπτει όλα τα πεδία ημερομηνίας, και όσα δημιουργούνται αργότερα (modals).
document.addEventListener('focusout', (e) => {
  const el = e.target;
  if (!el || el.tagName !== 'INPUT' || el.type !== 'date') return;
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(el.value || '');
  if (!m) return;
  const y = parseInt(m[1], 10);
  if (y < 1 || y > 99) return;
  const fixed = String(2000 + y);
  el.value = `${fixed}-${m[2]}-${m[3]}`;
  el.dispatchEvent(new Event('change', { bubbles: true }));
  window._showToast?.(`Το έτος «${String(y).padStart(2, '0')}» διορθώθηκε σε ${fixed}.`, 'warn', 6000);
});

// ── API HELPERS ──────────────────────────────────────────────────────────────
// Αντί για fetch() → api.call() μέσω IPC
export async function py(cmd, payload = {}) {
  const r = await window.api.call(cmd, payload);
  if (!r.ok) throw new Error(r.error || 'Άγνωστο σφάλμα');
  // Side-channel: κάποιες εντολές (π.χ. add_kinisi) επιστρέφουν επιπλέον
  // adeia_alerts όταν η καταχώρηση άγγιξε άδεια με χαμηλό υπόλοιπο.
  if (r.result && Array.isArray(r.result.adeia_alerts)) {
    r.result.adeia_alerts.forEach(a => window._showToast?.(adeiaAlertMessage(a), 'warn'));
  }
  return r.result;
}

// ── ΆΔΕΙΕΣ: ΧΑΜΗΛΟ ΥΠΟΛΟΙΠΟ ──────────────────────────────────────────────────
export function adeiaAlertMessage(a) {
  return `⚠️ Άδεια ${a.arithmos_adeias} — ${a.nomiki_katigoria}: υπόλοιπο ${a.ypoloipo} ${a.monada_metrisis} (κάτω από το κατώφλι προειδοποίησης)`;
}

// Έλεγχος όλων των αδειών κατά την εκκίνηση της εφαρμογής.
export async function checkAdeiaThresholdsOnStartup() {
  try {
    const alerts = await py('check_adeia_thresholds');
    (alerts || []).forEach(a => window._showToast?.(adeiaAlertMessage(a), 'warn'));
  } catch (e) {
    console.error('[Adeia Alerts] startup check failed:', e);
  }
}

// Ετήσιο backup (ημερολογιακό) + backup ανά άδεια (event-driven, βάσει υπολοίπου) —
// και τα δύο ελέγχονται στην εκκίνηση της εφαρμογής. Το backup #1 ανά άδεια τρέχει
// σιωπηλά· μόνο το backup #2 (υπόλοιπο πολύ κοντά στο μηδέν) δείχνει toast.
export async function checkAdeiaBackupsOnStartup() {
  try {
    const r = await py('check_startup_backups');
    (r?.adeia_notify || []).forEach(a => window._showToast?.(
      `🔒 Αυτόματο backup — Άδεια ${a.arithmos_adeias}, ${a.nomiki_katigoria}: υπόλοιπο ${a.ypoloipo} ${a.monada_metrisis} (πολύ κοντά σε εξάντληση)`,
      'warn'
    ));
  } catch (e) {
    console.error('[Adeia Backups] startup check failed:', e);
  }
}

// ── DATE HELPERS ─────────────────────────────────────────────────────────────
export function todayInput() { return new Date().toISOString().slice(0,10); }

export function _lock(btn) {
  if (!btn) return () => {};
  const orig = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '⏳ …';
  return () => { btn.disabled = false; btn.innerHTML = orig; };
}
export function fmtDate(s) { if (!s) return ''; const [y,m,d] = s.split('-'); return d?`${d}/${m}/${y}`:s; }

// ── CONFIRM MODAL ────────────────────────────────────────────────────────────
export function closeConfirm() {
  document.getElementById('confirm-modal').classList.remove('open');
  document.getElementById('confirm-ok-btn').onclick = null;
}

export function showConfirm(msg, onOk, okLabel = 'Διαγραφή') {
  document.getElementById('confirm-ok-btn').textContent = okLabel;
  document.getElementById('confirm-msg').textContent = msg;
  document.getElementById('confirm-modal').classList.add('open');
  setTimeout(() => document.getElementById('confirm-cancel-btn').focus(), 50);
  document.getElementById('confirm-ok-btn').onclick = () => { closeConfirm(); onOk(); };
}
