import { py, showConfirm } from './utils.js';

// ── ΑΝΤΙΓΡΑΦΟ ΑΔΕΙΑΣ (σκαν PDF/εικόνα) ───────────────────────────────────────
// Το αρχείο αντιγράφεται στον φάκελο δεδομένων (backend/adeia_files.py). Η προεπισκόπηση ανοίγει σε
// ΞΕΧΩΡΙΣΤΟ παράθυρο (main.js: open-adeia-preview). Το backup της εφαρμογής δεν αντιγράφει αυτά τα αρχεία.

function currentAdeiaId() {
  const v = parseInt(document.getElementById('adeia-edit-id')?.value);
  return Number.isInteger(v) && v > 0 ? v : null;
}

function currentAdeiaNumber() {
  return document.getElementById('adeia-num')?.value?.trim() || '';
}

export async function refreshAdeiaFileSection(adeiaId = currentAdeiaId()) {
  const section = document.getElementById('adeia-file-section');
  if (!section) return;
  if (!adeiaId) { section.style.display = 'none'; return; }
  section.style.display = '';

  const status  = document.getElementById('adeia-file-status');
  const preview = document.getElementById('adeia-file-preview');
  const remove  = document.getElementById('adeia-file-remove');
  const attach  = document.getElementById('adeia-file-attach');

  let f = { exists: false };
  try { f = await py('get_adeia_file', { adeia_id: adeiaId }); } catch (e) { console.error('get_adeia_file:', e); }

  if (f.exists) {
    const kb = Math.max(1, Math.round((f.size || 0) / 1024));
    status.textContent = `📎 ${f.name} (${kb} KB)`;
    status.style.color = 'var(--text)';
    attach.textContent = '🔄 Αντικατάσταση';
  } else if (f.missing) {
    status.textContent = `⚠️ Το αρχείο ${f.name} δεν βρέθηκε στον φάκελο δεδομένων — επισυνάψτε το ξανά.`;
    status.style.color = '#b45309';
    attach.textContent = '📎 Επισύναψη';
  } else {
    status.textContent = 'Δεν έχει επισυναφθεί αντίγραφο.';
    status.style.color = 'var(--muted)';
    attach.textContent = '📎 Επισύναψη';
  }
  preview.style.display = f.exists ? '' : 'none';
  remove.style.display  = f.exists || f.missing ? '' : 'none';
}

export async function adeiaAttachFile() {
  const id = currentAdeiaId();
  if (!id) { alert('Αποθηκεύστε πρώτα την άδεια και ανοίξτε την για επεξεργασία.'); return; }
  const src = await window.api.openAdeiaFile();
  if (!src) return;
  try {
    await py('attach_adeia_file', { adeia_id: id, source_path: src });
    await refreshAdeiaFileSection(id);
    alert('Το αντίγραφο της άδειας αποθηκεύτηκε.');
  } catch (e) {
    alert('Σφάλμα: ' + e.message);
  }
}

export async function adeiaPreviewFile() {
  const id = currentAdeiaId();
  if (!id) return;
  try {
    const f = await py('get_adeia_file', { adeia_id: id });
    if (!f.exists) { await refreshAdeiaFileSection(id); alert('Το αρχείο δεν βρέθηκε.'); return; }
    const r = await window.api.openAdeiaPreview(f.path, currentAdeiaNumber());
    if (!r?.ok) alert('Σφάλμα: ' + (r?.error || 'δεν άνοιξε η προεπισκόπηση'));
  } catch (e) {
    alert('Σφάλμα: ' + e.message);
  }
}

export function adeiaRemoveFile() {
  const id = currentAdeiaId();
  if (!id) return;
  showConfirm('Να αφαιρεθεί το αντίγραφο της άδειας; Το αρχείο διαγράφεται από τον φάκελο δεδομένων της εφαρμογής (το πρωτότυπο δεν επηρεάζεται).', async () => {
    try {
      await py('remove_adeia_file', { adeia_id: id });
      await refreshAdeiaFileSection(id);
    } catch (e) {
      alert('Σφάλμα: ' + e.message);
    }
  });
}
