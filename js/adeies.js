import { escapeHtml, py, fmtDate, _lock, showConfirm } from './utils.js';
import { allYlika, allAdeies, setYlika, setAdeies } from './state.js';
import { confirmDelete } from './delete-confirm.js';
import { refreshAdeiaFileSection, adeiaPreviewById } from './adeia-copy.js';
import { loadKleisimata } from './kleisimata.js';

// Κλείσιμο έτους / ξεκλείδωμα από την κάρτα «Κλεισίματα περιόδων» → ανανέωση της σελίδας
document.addEventListener('kleisimata-changed', () => { if (document.getElementById('adeia-body')) loadAdeies(); });

// ── ΑΔΕΙΕΣ ───────────────────────────────────────────────────────────────────
// Ενεργά κλεισίματα αδειών (τύπος ADEIA): adeia_id → κλείσιμο
let closedByAdeia = new Map();
async function refreshClosures() {
  const list = await py('get_kleisimata');
  closedByAdeia = new Map(list.filter(c => c.katastasi === 'ENERGO' && c.tipos === 'ADEIA').map(c => [c.adeia_id, c]));
}

// Πληροφορίες κλεισίματος άδειας — εμφανίζονται ως «μπαλονάκι» όταν το ποντίκι περνά πάνω από τη γραμμή στη λίστα
function closureTipHtml(c) {
  return `🔒 <strong>Κλεισμένη</strong> (${fmtDate(c.apo)} – ${fmtDate(c.eos)}, στις ${fmtDate(c.imerominia_kleisimatos)})`
    + (c.mideniko ? ' — <strong>μηδενισμός υπολοίπου</strong>' : '')
    + (c.simeiosi ? `<br>Σημείωση: ${escapeHtml(c.simeiosi)}` : '')
    + '<br>Οι κινήσεις και οι ποσότητες είναι κλειδωμένες. Για διόρθωση: Ξεκλείδωμα → διόρθωση → νέο κλείσιμο.';
}
function adeiaTipEl() {
  let el = document.getElementById('adeia-tip');
  if (!el) { el = document.createElement('div'); el.id = 'adeia-tip'; document.body.appendChild(el); }
  return el;
}
function showAdeiaTip(html, ev) {
  const el = adeiaTipEl();
  el.innerHTML = html;
  el.style.display = 'block';
  const w = el.offsetWidth, h = el.offsetHeight;
  let x = ev.clientX + 14, y = ev.clientY + 16;
  if (x + w > window.innerWidth - 8) x = ev.clientX - w - 14;
  if (y + h > window.innerHeight - 8) y = ev.clientY - h - 12;
  el.style.left = Math.max(8, x) + 'px';
  el.style.top = Math.max(8, y) + 'px';
}
function hideAdeiaTip() { const el = document.getElementById('adeia-tip'); if (el) el.style.display = 'none'; }

export async function loadAdeies() {
  if (!allYlika.length) setYlika(await py('get_ylika'));
  setAdeies(await py('get_adeies'));
  await refreshClosures();
  loadKleisimata().catch(e => console.error('[Kleisimata]', e));
  // Γέμισμα dropdown υλικών στη φόρμα άδειας
  const ylikoSel = document.getElementById('adeia-yliko-new');
  if (ylikoSel) {
    ylikoSel.innerHTML = '<option value="">— Επιλογή —</option>' +
      allYlika.map(y => `<option value="${y.id}">${escapeHtml(y.onoma)}${y.diatomi_mm?` (${escapeHtml(y.diatomi_mm)}mm)`:''} — ${escapeHtml(y.monada_metrisis)}</option>`).join('');
  }
  const body=document.getElementById('adeia-body');
  // Χρώμα κειμένου γραμμής: μόνο άδειες με αντίγραφο ΚΑΙ καταχωρημένες ποσότητες — πράσινο σε ισχύ, κόκκινο ληγμένη.
  // Οι υπόλοιπες δεν χρωματίζονται. Κλικ σε χρωματισμένη γραμμή ανοίγει και το αντίγραφο.
  const rowState = a => {
    if (!a.adeia_arxeio || !(a.plithos_posotiton > 0)) return null;
    const d = daysUntil(a.telos_isxyos);
    return d !== null && d < 0 ? 'expired' : 'valid';
  };
  body.innerHTML=allAdeies.map(a=>{
    const st = rowState(a);
    const bg = st === 'valid' ? 'color:var(--status-ok);font-weight:600;' : st === 'expired' ? 'color:#dc2626;font-weight:600;' : '';
    const tip = st === 'valid' ? 'Σε ισχύ — κλικ για προβολή του εντύπου' : st === 'expired' ? 'Ληγμένη — κλικ για προβολή του εντύπου' : '';
    const isClosed = closedByAdeia.has(a.id);
    const lock = closedByAdeia.has(a.id) ? '🔒 ' : '';
    return `<tr style="cursor:pointer;${bg}" data-id="${a.id}" ${tip && !isClosed ? `title="${tip}"` : ''}>
    <td><strong>${lock}${escapeHtml(a.arithmos_adeias)}</strong></td><td>${escapeHtml(a.perigrafi)||'—'}</td><td>${escapeHtml(a.syntomografia_ekdousas)||'—'}</td>
    <td style="white-space:nowrap">${(a.imerominia_enimerosis || a.imerominia_lixis) ? fmtDate(a.imerominia_enimerosis || a.imerominia_lixis) : '—'}</td>
  </tr>`;}).join('')||'<tr><td colspan="4" style="padding:20px;color:var(--muted)">Δεν υπάρχουν</td></tr>';
  hideAdeiaTip();
  body.querySelectorAll('tr[data-id]').forEach(tr => {
    const c = closedByAdeia.get(parseInt(tr.dataset.id));
    if (c) {
      tr.addEventListener('mouseenter', ev => showAdeiaTip(closureTipHtml(c), ev));
      tr.addEventListener('mousemove', ev => showAdeiaTip(closureTipHtml(c), ev));
      tr.addEventListener('mouseleave', hideAdeiaTip);
    }
    tr.addEventListener('click', () => {
      const a = allAdeies.find(x => x.id === parseInt(tr.dataset.id));
      if (!a) return;
      fillAdeiaForm(a);
      if (rowState(a)) adeiaPreviewById(a.id, a.arithmos_adeias);
    });
  });
  renderAdeiaExpiryBadge(getActiveAdeies(allAdeies));
  await refreshAdeiaFileSection();   // ενότητα «Αντίγραφο Άδειας»: μήνυμα επιλογής ή κατάσταση της επιλεγμένης άδειας
}

// ── ΆΔΕΙΕΣ: ΥΠΕΝΘΥΜΙΣΗ ΛΗΞΗΣ ─────────────────────────────────────────────────
// Άδεια «σε ισχύ» = όποια έχει ημερομηνία παύσης που δεν πέρασε: ισχύει μέχρι την ΠΡΩΤΗ από την ημ. λήξης και την ημ.
// ενημέρωσης της αρχής (`telos_isxyos`, υπολογίζεται στο backend). Μια νέα άδεια ΔΕΝ λήγει την παλιά —
// μπορεί να είναι σε ισχύ περισσότερες από μία. Αν έχουν παύσει όλες, δείχνουμε την πιο πρόσφατη (ληγμένη).
// Σειρά: πιο πρόσφατη έκδοση πρώτα· αν λείπει η ημ. έκδοσης, μεγαλύτερο id.
const ADEIA_EXPIRY_TOAST_DAYS = 30;

function recentFirst(adeies) {
  return [...adeies].sort((a, b) => {
    const da = a.imerominia_ekdosis || '', db = b.imerominia_ekdosis || '';
    return da !== db ? db.localeCompare(da) : b.id - a.id;
  });
}

export function getActiveAdeies(adeies) {
  if (!adeies.length) return [];
  const sorted = recentFirst(adeies);
  // Το badge απαντά «έχω έγκυρη άδεια;». Έγκυρη = έχει ημερομηνία (λήξης/ενημέρωσης) που δεν πέρασε.
  // Άδεια χωρίς καμία ημερομηνία (ελλιπής καταγραφή) δεν μετράει ως έγκυρη, ούτε όμως προκαλεί από μόνη της συναγερμό.
  const dated = sorted.filter(a => a.telos_isxyos);
  const live = dated.filter(a => daysUntil(a.telos_isxyos) >= 0);
  if (live.length) return live;            // τουλάχιστον μία έγκυρη → όλες οι έγκυρες
  if (dated.length) return [dated[0]];      // έχουν παύσει όλες όσες έχουν ημερομηνίες → κόκκινο (η πιο πρόσφατη)
  return [sorted[0]];                       // καμία ημερομηνία πουθενά → ουδέτερο (η πιο πρόσφατη)
}

function getActiveAdeia(adeies) {
  return getActiveAdeies(adeies)[0] || null;
}

// Λόγος παύσης: ενημέρωση της αρχής (αν είναι η πρώτη ημερομηνία) ή λήξη
function telosReason(a) {
  return a.imerominia_enimerosis && (!a.imerominia_lixis || a.imerominia_enimerosis <= a.imerominia_lixis)
    ? 'ενημέρωση αρχής' : 'λήξη';
}

function daysUntil(dateStr) {
  if (!dateStr) return null;
  const today = new Date(); today.setHours(0, 0, 0, 0);
  return Math.round((new Date(dateStr + 'T00:00:00') - today) / 86400000);
}

function renderAdeiaExpiryBadge(actives) {
  const badge = document.getElementById('adeies-expiry-badge');
  const numEl = document.getElementById('adeia-strip-num');
  if (!badge) return;
  if (!actives || !actives.length) { badge.style.display = 'none'; return; }
  const active = actives[0];
  // Το χρώμα δείχνει την άδεια που παύει να ισχύει πρώτη (χωρίς ημερομηνία = τελευταία)
  const dl = a => { const d = daysUntil(a.telos_isxyos); return d === null ? Infinity : d; };
  const worst = [...actives].sort((a, b) => dl(a) - dl(b))[0];
  const days_left = daysUntil(worst.telos_isxyos);
  const cls = days_left === null ? 'adeia-strip-default'
    : days_left < 0 ? 'adeia-strip-expired'
    : days_left <= 15 ? 'adeia-strip-urgent'
    : days_left <= 30 ? 'adeia-strip-warn'
    : days_left <= 90 ? 'adeia-strip-notice'
    : 'adeia-strip-safe';
  badge.className = 'adeia-strip ' + cls;
  if (numEl) numEl.textContent = active.arithmos_adeias + (actives.length > 1 ? ` +${actives.length - 1}` : '');
  const line = a => a.telos_isxyos
    ? `${a.arithmos_adeias} — ισχύει μέχρι ${fmtDate(a.telos_isxyos)} (${telosReason(a)})`
    : `${a.arithmos_adeias} (χωρίς ημ. λήξης)`;
  badge.title = (actives.length > 1 ? `Άδειες σε ισχύ (${actives.length}):\n` : 'Άδεια σε ισχύ: ') + actives.map(line).join('\n') + '\nΚλικ για προβολή';
  badge.style.display = 'flex';
}

function adeiaExpiryMessage(a, days_left) {
  if (telosReason(a) !== 'λήξη') {
    // Ενημέρωση αρχής: γεγονός που έχει ήδη γίνει και παύει αμέσως την άδεια — δεν «λήγει»
    if (days_left === 0) return `🔴 Άδεια ${a.arithmos_adeias} έπαψε να ισχύει σήμερα (ενημέρωση αρχής)`;
    if (days_left < 0) return `🔴 Άδεια ${a.arithmos_adeias} έπαψε να ισχύει (ενημέρωση αρχής) στις ${fmtDate(a.telos_isxyos)} (πριν ${-days_left} ημέρες)`;
    // Μελλοντική ημερομηνία: μόνο από παλιά δεδομένα (η φόρμα δεν τη δέχεται πια)
    return `⏰ Άδεια ${a.arithmos_adeias}: ενημέρωση αρχής στις ${fmtDate(a.telos_isxyos)} (σε ${days_left} ημέρες)`;
  }
  if (days_left < 0) return `🔴 Άδεια ${a.arithmos_adeias} ΕΛΗΞΕ στις ${fmtDate(a.telos_isxyos)} (πριν ${-days_left} ημέρες)`;
  if (days_left === 0) return `🔴 Άδεια ${a.arithmos_adeias} λήγει ΣΗΜΕΡΑ (${fmtDate(a.telos_isxyos)})`;
  return `⏰ Άδεια ${a.arithmos_adeias} λήγει σε ${days_left} ημέρες (${fmtDate(a.telos_isxyos)})`;
}

// Κλικ στη λωρίδα → εναλλαγή στη σελίδα Άδειες + φόρτωση της άδειας σε ισχύ
// στη φόρμα επεξεργασίας. Η λωρίδα βρίσκεται εκτός των .nav-item (στο κάτω
// μέρος του sidebar), οπότε η εναλλαγή σελίδας δεν γίνεται πια μέσω bubbling.
document.getElementById('adeies-expiry-badge')?.addEventListener('click', async () => {
  document.querySelectorAll('.nav-item').forEach(x => x.classList.remove('active'));
  document.querySelectorAll('.page').forEach(x => x.classList.remove('active'));
  document.querySelector('.nav-item[data-page="adeies"]')?.classList.add('active');
  document.getElementById('page-adeies')?.classList.add('active');
  await loadAdeies();
  const active = getActiveAdeia(allAdeies);
  if (active) fillAdeiaForm(active);
});

// Έλεγχος λήξης της άδειας σε ισχύ κατά την εκκίνηση: ενημερώνει το badge και
// δείχνει toast αν πλησιάζει ή έχει περάσει η λήξη.
export async function checkAdeiaExpiryOnStartup() {
  try {
    const adeies = await py('get_adeies');
    const actives = getActiveAdeies(adeies);
    renderAdeiaExpiryBadge(actives);
    for (const active of actives) {
      const days_left = daysUntil(active.telos_isxyos);
      if (days_left !== null && days_left <= ADEIA_EXPIRY_TOAST_DAYS) {
        window._showToast?.(adeiaExpiryMessage(active, days_left), days_left < 0 ? 'error' : 'warn');
      }
    }
  } catch (e) {
    console.error('[Adeia Expiry] startup check failed:', e);
  }
}

// Όταν επισυνάπτεται/αφαιρείται αντίγραφο (js/adeia-copy.js) ξαναφορτώνεται η λίστα, ώστε να αλλάξει το χρώμα της γραμμής.
document.addEventListener('adeia-files-changed', () => { if (document.getElementById('adeia-body')) loadAdeies(); });

export async function fillAdeiaForm(a) {
  document.getElementById('adeia-edit-id').value=a.id;
  document.getElementById('adeia-form-title').textContent='Επεξεργασία Άδειας';
  document.getElementById('adeia-num').value=a.arithmos_adeias;
  document.getElementById('adeia-syntomografia').value=a.syntomografia_ekdousas||'';
  document.getElementById('adeia-perigrafi').value=a.perigrafi||'';
  document.getElementById('adeia-ekdosi').value=a.imerominia_ekdosis||'';
  document.getElementById('adeia-lixis').value=a.imerominia_lixis||'';
  document.getElementById('adeia-enimerosi').value=a.imerominia_enimerosis||'';
  _enimerosiMax();
  document.getElementById('adeia-del-btn').style.display='inline-flex';
  document.getElementById('adeia-ylika-section').style.display='';
  await refreshAdeiaFileSection(a.id);
  await loadAdeiaYlika(a.id);
  applyAdeiaLockState(a);
}

// Κλεισμένη άδεια: απόλυτο κλείδωμα — κρύβονται οι αλλαγές, εμφανίζεται «Ξεκλείδωμα»
function applyAdeiaLockState(a) {
  const c = a ? closedByAdeia.get(a.id) : null;
  const show = (id, on, shown = '') => { const el = document.getElementById(id); if (el) el.style.display = on ? shown : 'none'; };
  show('adeia-close-btn', !!a && !c);
  show('adeia-reopen-btn', !!c);
  show('adeia-ylika-add-row', !!a && !c, 'flex');
  document.querySelectorAll('#adeia-ylika-body button').forEach(b => { b.style.display = c ? 'none' : ''; });
  const delBtn = document.getElementById('adeia-del-btn');
  if (delBtn) delBtn.disabled = !!c;
  const st = document.getElementById('adeia-lock-status');
  if (st) st.style.display = 'none';   // οι πληροφορίες κλεισίματος δείχνονται ως μπαλονάκι στη λίστα
}

export async function loadAdeiaYlika(adeia_id) {
  const rows = await py('get_adeia_ylika', { adeia_id });
  const tbody = document.getElementById('adeia-ylika-body');
  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="5" style="color:var(--muted);padding:6px 0;font-size:12px;">Δεν υπάρχουν εγκεκριμένες ποσότητες</td></tr>';
    return;
  }
  tbody.innerHTML = rows.map(r => {
    const yp = r.mideniko ? 0 : r.egekrimeni_posotita - r.xrisimopoiimeni;   // κλεισμένη με μηδενισμό: υπόλοιπο 0, «Χρησιμ.» = πραγματική χρήση
    const ypCls = yp < 0 ? 'color:#c53030;font-weight:600' : yp === 0 ? 'color:#276749' : '';
    return `<tr>
      <td>${escapeHtml(r.nomiki_katigoria)}</td>
      <td class="text-right mono">${r.egekrimeni_posotita.toFixed(3)} ${escapeHtml(r.monada_metrisis)}</td>
      <td class="text-right mono">${r.xrisimopoiimeni.toFixed(3)}</td>
      <td class="text-right mono" style="${ypCls}">${yp.toFixed(3)}</td>
      <td><button class="btn btn-danger btn-sm" style="padding:2px 6px;" onclick="removeAdeiaYliko(${r.id},${r.adeia_id})">✖</button></td>
    </tr>`;
  }).join('');
}

export async function addAdeiaYliko() {
  const adeia_id        = parseInt(document.getElementById('adeia-edit-id').value);
  const nomiki_katigoria = document.getElementById('adeia-katigoria-new').value;
  const posotita        = parseFloat(document.getElementById('adeia-posotita-new').value);
  if (!adeia_id || !nomiki_katigoria || isNaN(posotita) || posotita <= 0) {
    alert('Επιλέξτε κατηγορία και εισάγετε έγκυρη ποσότητα.'); return;
  }
  await py('set_adeia_katigoria', { adeia_id, nomiki_katigoria, egekrimeni_posotita: posotita });
  document.getElementById('adeia-katigoria-new').value = '';
  document.getElementById('adeia-posotita-new').value = '';
  await loadAdeiaYlika(adeia_id);
}

export async function removeAdeiaYliko(id, adeia_id) {
  await py('delete_adeia_yliko', { id });
  await loadAdeiaYlika(adeia_id);
}

export async function saveAdeia() {
  const id=document.getElementById('adeia-edit-id').value;
  const body={
    arithmos_adeias: document.getElementById('adeia-num').value.trim(),
    perigrafi:       document.getElementById('adeia-perigrafi').value,
    syntomografia_ekdousas: document.getElementById('adeia-syntomografia').value.trim()||null,
    imerominia_ekdosis: document.getElementById('adeia-ekdosi').value||null,
    imerominia_lixis:   document.getElementById('adeia-lixis').value||null,
    imerominia_enimerosis: document.getElementById('adeia-enimerosi').value||null,
  };
  if (!body.arithmos_adeias) { alert('Ο αριθμός άδειας είναι υποχρεωτικός.'); return; }
  const _today = new Date(); _today.setMinutes(_today.getMinutes() - _today.getTimezoneOffset());
  if (body.imerominia_enimerosis && body.imerominia_enimerosis > _today.toISOString().slice(0, 10)) {
    alert('Η ημερομηνία ενημέρωσης αρχής δεν μπορεί να είναι μελλοντική.'); return;
  }
  const _unlock = _lock(event?.target);
  try {
    if (id) {
      await py('update_adeia', { id: parseInt(id), ...body });
    } else {
      const r = await py('add_adeia', body);
      // Φόρτωσε αυτόματα για να εμφανιστεί το section ποσοτήτων
      document.getElementById('adeia-edit-id').value = r.id;
      document.getElementById('adeia-form-title').textContent = 'Επεξεργασία Άδειας';
      document.getElementById('adeia-del-btn').style.display = 'inline-flex';
      document.getElementById('adeia-ylika-section').style.display = '';
      await loadAdeiaYlika(r.id);
    }
    loadAdeies();
  } catch(e) { alert('Σφάλμα: '+e.message); }
  finally { _unlock(); }
}

export async function deleteAdeia() {
  const id=document.getElementById('adeia-edit-id').value;
  if (id) confirmDelete('adeia',id);
}

// Η ενημέρωση αρχής είναι γεγονός που έχει γίνει — το πεδίο δεν δέχεται μελλοντική ημερομηνία.
function _enimerosiMax() {
  const t = new Date(); t.setMinutes(t.getMinutes() - t.getTimezoneOffset());
  const el = document.getElementById('adeia-enimerosi');
  if (el) el.max = t.toISOString().slice(0, 10);
}

export function clearAdeiaForm() {
  _enimerosiMax();
  document.getElementById('adeia-edit-id').value='';
  document.getElementById('adeia-form-title').textContent='Νέα Άδεια';
  ['adeia-num','adeia-perigrafi','adeia-syntomografia','adeia-ekdosi','adeia-lixis','adeia-enimerosi'].forEach(id => {
    document.getElementById(id).value='';
  });
  document.getElementById('adeia-del-btn').style.display='none';
  document.getElementById('adeia-ylika-section').style.display='none';
  document.getElementById('adeia-ylika-body').innerHTML='';
  applyAdeiaLockState(null);
  refreshAdeiaFileSection(null);
}

// ── ΚΛΕΙΣΙΜΟ / ΞΕΚΛΕΙΔΩΜΑ ΑΔΕΙΑΣ ─────────────────────────────────────────────────
export function openCloseAdeia() {
  const id = parseInt(document.getElementById('adeia-edit-id').value);
  const a = allAdeies.find(x => x.id === id);
  if (!a) { alert('Επιλέξτε πρώτα μια άδεια.'); return; }
  document.getElementById('close-adeia-num').textContent = a.arithmos_adeias;
  document.getElementById('close-adeia-apo').value = a.imerominia_ekdosis || '';
  document.getElementById('close-adeia-eos').value = a.telos_isxyos || '';
  document.getElementById('close-adeia-simeiosi').value = '';
  const dl = daysUntil(a.telos_isxyos);
  const canZero = dl !== null && dl < 0;   // μηδενισμός μόνο σε ληγμένη άδεια
  const cb = document.getElementById('close-adeia-mideniko');
  cb.checked = false;
  cb.disabled = !canZero;
  document.getElementById('close-adeia-mideniko-row').style.opacity = canZero ? '1' : '0.5';
  document.getElementById('close-adeia-ok').dataset.adeiaId = String(id);
  document.getElementById('close-adeia-modal').classList.add('open');
}

export function closeCloseAdeiaModal() {
  document.getElementById('close-adeia-modal').classList.remove('open');
}

export async function submitCloseAdeia() {
  const btn = document.getElementById('close-adeia-ok');
  const adeia_id = parseInt(btn.dataset.adeiaId);
  const apo = document.getElementById('close-adeia-apo').value;
  const eos = document.getElementById('close-adeia-eos').value;
  if (!apo || !eos) { alert('Συμπληρώστε το εύρος ημερομηνιών (Από / Έως).'); return; }
  const _unlock = _lock(btn);
  try {
    await py('close_period', {
      tipos: 'ADEIA', adeia_id, apo, eos,
      mideniko: document.getElementById('close-adeia-mideniko').checked,
      simeiosi: document.getElementById('close-adeia-simeiosi').value.trim() || null,
    });
    closeCloseAdeiaModal();
    window._showToast?.('🔒 Η άδεια κλείστηκε.', 'success');
    await loadAdeies();
    const a = allAdeies.find(x => x.id === adeia_id);
    if (a) await fillAdeiaForm(a);
  } catch (e) { alert('Σφάλμα: ' + e.message); }
  finally { _unlock(); }
}

export async function reopenAdeia() {
  const id = parseInt(document.getElementById('adeia-edit-id').value);
  const c = closedByAdeia.get(id);
  if (!c) return;
  // Το onOk δένεται μέσα στο showConfirm σε κάθε άνοιγμα (shared confirm-modal)
  showConfirm(`Ξεκλείδωμα του κλεισίματος #${c.id} (${fmtDate(c.apo)} – ${fmtDate(c.eos)}); Οι κινήσεις θα ξαναγίνουν επεξεργάσιμες και ορατές.`, async () => {
    try {
      await py('reopen_period', { id: c.id });
      window._showToast?.('🔓 Η άδεια ξεκλειδώθηκε.', 'success');
      await loadAdeies();
      const a = allAdeies.find(x => x.id === id);
      if (a) await fillAdeiaForm(a);
    } catch (e) { alert('Σφάλμα: ' + e.message); }
  });
}
