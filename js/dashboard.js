import { escapeHtml, py, fmtDate } from './utils.js';

// ── DASHBOARD ─────────────────────────────────────────────────────────────────
export async function loadDashboard() {
  const [apo, kin, adeiaYpol, adeies, kleisimata] = await Promise.all([
    py('get_apothemates'),
    py('get_kiniseis'),
    py('get_adeies_ypoloipa'),
    py('get_adeies'),
    py('get_kleisimata')
  ]);
  renderDashAlerts(adeies, adeiaYpol, kleisimata);

  document.getElementById('stat-kiniseis').textContent = kin.length;
  document.getElementById('stat-eisagogi').textContent = new Set(kin.filter(k=>k.tipos==='ΕΙΣΑΓΩΓΗ' && k.arithmos_parstatikos).map(k=>k.arithmos_parstatikos)).size;
  document.getElementById('stat-epistrofi').textContent = new Set(kin.filter(k=>k.tipos==='ΕΠΙΣΤΡΟΦΗ' && k.arithmos_parstatikos).map(k=>k.arithmos_parstatikos)).size;
  document.getElementById('stat-ylika').textContent    = apo.length;

  const adeiaBody = document.getElementById('dash-adeies-body');
  adeiaBody.innerHTML = adeiaYpol.length ? adeiaYpol.map(r => {
    const cls = r.ypoloipo > 0 ? 'pos' : 'neg';
    return `<tr>
      <td><strong>${escapeHtml(r.arithmos_adeias)}</strong></td>
      <td>${escapeHtml(r.nomiki_katigoria)}</td>
      <td class="text-right mono">${r.egekrimeni_posotita.toFixed(3)}</td>
      <td class="text-right mono">${r.xrisimopoiimeni.toFixed(3)}</td>
      <td class="text-right ${cls} mono">${r.ypoloipo.toFixed(3)} ${escapeHtml(r.monada_metrisis)}</td>
    </tr>`;
  }).join('') : '<tr><td colspan="5" class="text-center" style="padding:24px;color:var(--muted)">Δεν υπάρχουν εγκεκριμένες ποσότητες άδειας</td></tr>';

  const kinBody = document.getElementById('dash-kin-body');
  const last10 = kin.slice(-10).reverse();
  kinBody.innerHTML = last10.map(k => `<tr>
    <td class="mono">${k.auxon_arithmos}</td>
    <td>${fmtDate(k.imerominia)}</td>
    <td><span class="badge ${k.tipos==='ΕΙΣΑΓΩΓΗ'?'badge-in':k.tipos==='ΚΑΤΑΝΑΛΩΣΗ'?'badge-kat':'badge-out'}">${k.tipos==='ΕΙΣΑΓΩΓΗ'?'📥 ΕΙΣΑΓΩΓΗ':k.tipos==='ΚΑΤΑΝΑΛΩΣΗ'?'🔥 ΚΑΤΑΝΑΛΩΣΗ':k.tipos==='ΕΠΙΣΤΡΟΦΗ'?'🔄 ΕΠΙΣΤΡΟΦΗ':'📤 ΕΞΑΓΩΓΗ'}</span></td>
    <td>${escapeHtml(k.yliko_onoma)}${k.diatomi_mm?` (${escapeHtml(k.diatomi_mm)}mm)`:''}</td>
    <td class="text-right mono">${k.posotita.toFixed(3)} ${escapeHtml(k.monada_metrisis)}</td>
    <td class="mono">${escapeHtml(k.arithmos_parstatikos)||'—'}</td>
  </tr>`).join('') || '<tr><td colspan="6" style="text-align:center;padding:24px;color:var(--muted)">Δεν υπάρχουν κινήσεις</td></tr>';
}

// Προειδοποίηση (μόνο ενημέρωση, καμία αυτόματη αλλαγή): ληγμένες άδειες με υπόλοιπο που δεν έχουν κλείσει
function renderDashAlerts(adeies, ypoloipa, kleisimata) {
  const el = document.getElementById('dash-alerts');
  if (!el) return;
  const today = new Date().toISOString().slice(0, 10);
  const closed = new Set(kleisimata.filter(c => c.katastasi === 'ENERGO' && c.tipos === 'ADEIA').map(c => c.adeia_id));
  const rows = adeies.filter(a => a.telos_isxyos && a.telos_isxyos < today && !closed.has(a.id))
    .map(a => ({ a, left: ypoloipa.filter(y => y.adeia_id === a.id && y.ypoloipo > 0) }))
    .filter(x => x.left.length);
  el.innerHTML = rows.map(({ a, left }) => `
    <div class="alert" style="background:#fffaf0;border:1px solid #f6ad55;color:#7b341e;margin-bottom:12px;">
      ⚠️ Η άδεια <strong>${escapeHtml(a.arithmos_adeias)}</strong> ${a.imerominia_enimerosis && a.imerominia_enimerosis === a.telos_isxyos ? 'έπαψε να ισχύει (ενημέρωση αρχής)' : 'έληξε'} στις ${fmtDate(a.telos_isxyos)} και έχει υπόλοιπο:
      ${left.map(y => `${escapeHtml(y.nomiki_katigoria)} ${y.ypoloipo.toFixed(3)} ${escapeHtml(y.monada_metrisis)}`).join(', ')}.
      Κλείστε την από <em>Άδειες → 🔒 Κλείσιμο άδειας</em> (με μηδενισμό υπολοίπου).
    </div>`).join('');
}

// ── ΑΠΟΘΕΜΑΤΑ ─────────────────────────────────────────────────────────────────
export async function loadApothemates() {
  const apo = await py('get_apothemates');
  const body = document.getElementById('apo-body');
  body.innerHTML = apo.length ? apo.map(r => {
    const yp = r.ypoloipo;
    const cls   = yp > 0 ? 'pos' : 'zero';
    const badge = yp > 0
      ? '<span class="badge badge-neg">⚠️ ΑΔΙΚΑΙΟΛΟΓΗΤΟ</span>'
      : '<span class="badge badge-ok">✅ ΟΚ</span>';
    return `<tr>
      <td><strong>${escapeHtml(r.onoma)}</strong>${r.diatomi_mm?` <small>(${escapeHtml(r.diatomi_mm)}mm)</small>`:''}</td>
      <td>${escapeHtml(r.monada_metrisis)}</td>
      <td class="text-right mono">${r.synolo_eisagogon.toFixed(3)}</td>
      <td class="text-right mono">${r.synolo_katanalosis.toFixed(3)}</td>
      <td class="text-right mono">${r.synolo_epistrofon.toFixed(3)}</td>
      <td class="text-right ${cls}">${yp.toFixed(3)}</td>
      <td class="text-center">${badge}</td>
    </tr>`;
  }).join('') : '<tr><td colspan="7" style="text-align:center;padding:32px;color:var(--muted)">Δεν υπάρχουν ακόμα κινήσεις — εδώ εμφανίζονται μόνο τα υλικά που έχουν κινήσεις. Ο κατάλογος υλικών είναι στα «Είδη Εκρηκτικών».</td></tr>';
}
