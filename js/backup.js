import { escapeHtml, py, showConfirm } from './utils.js';

// ── BACKUP ───────────────────────────────────────────────────────────────────
export async function loadBackupPage() {
  try {
    const [cfg, remotes] = await Promise.all([
      py('get_backup_config'),
      py('list_rclone_remotes').catch(() => []),
    ]);
    const paths = cfg.paths ?? ['', ''];
    document.getElementById('bk-path0').value = paths[0] ?? '';
    document.getElementById('bk-path1').value = paths[1] ?? '';
    document.getElementById('bk-hbpath').value = (cfg.heartbeat_paths ?? []).join('\n');
    document.getElementById('bk-maxkeep').value = cfg.max_keep ?? 30;
    document.getElementById('bk-onexit').checked = cfg.backup_on_exit !== false;

    // Show available rclone remotes as clickable chips
    const remotesEl = document.getElementById('bk-remotes');
    if (remotes.length > 0) {
      remotesEl.innerHTML = remotes.map(r =>
        `<button onclick="bkSetRemote(this)" data-remote="${escapeHtml(r)}"
          style="padding:3px 10px;background:var(--card);border:1px solid rgba(255,255,255,0.15);border-radius:4px;color:var(--navy2);font-size:12px;cursor:pointer;">${escapeHtml(r)}</button>`
      ).join('');
    }

    const lastEl = document.getElementById('bk-last');
    if (cfg.last_backup) {
      const ok = cfg.last_status !== 'error';
      lastEl.style.display = 'block';
      lastEl.innerHTML = (ok ? '✅' : '⚠️') + ` Τελευταίο backup: <strong>${escapeHtml(cfg.last_backup)}</strong>`;
      lastEl.style.color = ok ? 'var(--text)' : '#e57373';
    } else {
      lastEl.style.display = 'none';
    }

    const listsEl = document.getElementById('bk-lists');
    listsEl.innerHTML = '';
    for (let i = 0; i < 2; i++) {
      const p = paths[i];
      if (!p) continue;
      const label = i === 0 ? 'Τοπικός Φάκελος' : 'Cloud (rclone)';
      let rows = '';
      try {
        const backups = await py('list_backups', { folder: p });
        if (backups.length === 0) {
          rows = `<tr><td colspan="4" style="padding:10px;color:var(--muted);text-align:center;">Δεν υπάρχουν αντίγραφα ακόμα</td></tr>`;
        } else {
          rows = backups.slice(0, 10).map(b =>
            `<tr>
              <td style="padding:6px 10px;">${escapeHtml(b.ts)}</td>
              <td style="padding:6px 10px;font-family:monospace;font-size:12px;color:var(--muted);">${escapeHtml(b.name)}</td>
              <td style="padding:6px 10px;text-align:right;color:var(--muted);">${b.size_kb} KB</td>
              <td style="padding:6px 10px;text-align:center;">
                <button onclick="bkRestore(this.dataset.path)" data-path="${escapeHtml(b.path)}"
                  style="padding:3px 10px;background:rgba(229,115,115,0.15);border:1px solid rgba(229,115,115,0.4);border-radius:4px;color:#e57373;font-size:11px;cursor:pointer;">
                  Επαναφορά
                </button>
              </td>
            </tr>`
          ).join('');
        }
      } catch (e) {
        rows = `<tr><td colspan="4" style="padding:10px;color:#e57373;">Σφάλμα ανάγνωσης φακέλου: ${escapeHtml(e.message)}</td></tr>`;
      }
      listsEl.innerHTML += `
        <div style="margin-bottom:20px;">
          <div style="font-size:12px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:0.5px;margin-bottom:8px;">${label} — ${escapeHtml(p)}</div>
          <table style="width:100%;border-collapse:collapse;background:var(--card);border-radius:8px;overflow:hidden;font-size:13px;">
            <thead><tr style="background:rgba(0,0,0,0.2);">
              <th style="padding:8px 10px;text-align:left;font-weight:600;color:var(--navy2);">Ημερομηνία</th>
              <th style="padding:8px 10px;text-align:left;font-weight:600;color:var(--navy2);">Αρχείο</th>
              <th style="padding:8px 10px;text-align:right;font-weight:600;color:var(--navy2);">Μέγεθος</th>
              <th style="padding:8px 10px;text-align:center;font-weight:600;color:var(--navy2);width:100px;"></th>
            </tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>`;
    }
  } catch (e) {
    console.error('loadBackupPage:', e);
  }
  bkRefreshRemotes();
}

export async function bkPickDir(idx) {
  if (!window.api?.openDir) return alert('Απαιτείται η εφαρμογή desktop.');
  const dir = await window.api.openDir();
  if (dir) document.getElementById(`bk-path${idx}`).value = dir;
}

export function bkSetRemote(btn) {
  const remote = btn.dataset.remote;
  const input = document.getElementById('bk-path1');
  // If already starts with this remote, don't overwrite existing subfolder
  if (!input.value.startsWith(remote)) {
    input.value = remote;
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
  }
}

export async function bkRefreshRemotes() {
  const el = document.getElementById('bk-remotes-table');
  if (!el) return;
  try {
    const remotes = await py('list_remotes_detail');

    // Also refresh the chips in the cloud field
    const chipsEl = document.getElementById('bk-remotes');
    if (chipsEl) {
      chipsEl.innerHTML = remotes.map(r =>
        `<button onclick="bkSetRemote(this)" data-remote="${escapeHtml(r.remote)}"
          style="padding:3px 10px;background:var(--card);border:1px solid rgba(255,255,255,0.15);border-radius:4px;color:var(--navy2);font-size:12px;cursor:pointer;">${escapeHtml(r.remote)}</button>`
      ).join('');
    }

    if (remotes.length === 0) {
      el.innerHTML = `<div style="padding:16px;color:var(--muted);text-align:center;">Δεν υπάρχουν remotes — πατήστε «Νέο Remote».</div>`;
      return;
    }
    const typeLabels = {
      mega: 'Mega', drive: 'Google Drive', dropbox: 'Dropbox',
      onedrive: 'OneDrive', s3: 'Amazon S3', b2: 'Backblaze B2',
      sftp: 'SFTP', ftp: 'FTP', webdav: 'WebDAV',
    };
    const providerLabels = {
      Mega: 'Mega', Wasabi: 'Wasabi', Minio: 'MinIO',
      Cloudflare: 'Cloudflare R2', DigitalOcean: 'DigitalOcean Spaces',
      Backblaze: 'Backblaze B2', Alibaba: 'Alibaba OSS',
    };
    const getLabel = r => (r.provider && providerLabels[r.provider]) || typeLabels[r.type] || r.type;
    el.innerHTML = `
      <table style="width:100%;border-collapse:collapse;">
        <thead><tr style="background:rgba(0,0,0,0.2);">
          <th style="padding:8px 12px;text-align:left;font-size:12px;font-weight:600;color:var(--navy2);">Όνομα</th>
          <th style="padding:8px 12px;text-align:left;font-size:12px;font-weight:600;color:var(--navy2);">Πάροχος</th>
          <th style="padding:8px 12px;text-align:right;font-size:12px;font-weight:600;color:var(--navy2);"></th>
        </tr></thead>
        <tbody>${remotes.map(r => `
          <tr style="border-top:1px solid rgba(255,255,255,0.05);">
            <td style="padding:8px 12px;font-family:monospace;font-size:13px;">${escapeHtml(r.remote)}</td>
            <td style="padding:8px 12px;color:var(--muted);font-size:12px;">${escapeHtml(getLabel(r))}</td>
            <td style="padding:8px 12px;text-align:right;">
              <button data-remote-name="${escapeHtml(r.name)}"
                style="padding:3px 10px;background:none;border:1px solid rgba(229,115,115,0.4);border-radius:4px;color:#e57373;font-size:11px;cursor:pointer;">Διαγραφή</button>
            </td>
          </tr>`).join('')}
        </tbody>
      </table>`;
    el.querySelectorAll('button[data-remote-name]').forEach(btn => {
      btn.addEventListener('click', () => bkDeleteRemote(btn.dataset.remoteName));
    });
  } catch(e) {
    el.innerHTML = `<div style="padding:16px;color:#e57373;">Σφάλμα: ${escapeHtml(e.message)}</div>`;
  }
}

export async function bkOpenRcloneTerminal() {
  if (!window.api?.openRcloneTerminal) return alert('Απαιτείται η εφαρμογή desktop.');
  const r = await window.api.openRcloneTerminal();
  if (!r.ok) alert('⚠️ ' + r.error);
}

export async function bkDeleteRemote(name) {
  showConfirm(`Διαγραφή remote "${name}";`, async () => {
    try {
      const r = await py('delete_remote', { name });
      if (!r.ok) { alert('Σφάλμα: ' + r.error); return; }
      bkRefreshRemotes();
    } catch(e) {
      alert('Σφάλμα: ' + e.message);
    }
  });
}

export async function bkSave() {
  const paths = [
    document.getElementById('bk-path0').value.trim(),
    document.getElementById('bk-path1').value.trim(),
  ];
  const maxKeep = parseInt(document.getElementById('bk-maxkeep').value) || 30;
  try {
    const backupOnExit = document.getElementById('bk-onexit').checked;
    const heartbeat_paths = document.getElementById('bk-hbpath').value.split('\n').map(s => s.trim()).filter(Boolean);
    await py('save_backup_config', { paths, max_keep: maxKeep, backup_on_exit: backupOnExit, heartbeat_paths });
    alert('Οι ρυθμίσεις αποθηκεύτηκαν.');
    loadBackupPage();
  } catch (e) {
    alert('Σφάλμα: ' + e.message);
  }
}

export async function bkNow() {
  const btn = document.querySelector('#page-backup button[onclick="bkNow()"]');
  if (btn) { btn.disabled = true; btn.textContent = '⏳ Γίνεται backup...'; }
  try {
    const r = await py('run_backup');
    // Αποτυχία ενός προορισμού (π.χ. NAS εκτός) φαίνεται ακόμα κι αν πέτυχε ο άλλος
    const errs = (r.results || []).map(x => x.ok ? x.warning : x.error).filter(Boolean).join('\n');
    if (r.ok) {
      alert(errs ? '⚠️ Backup με προβλήματα:\n' + errs : 'Backup ολοκληρώθηκε επιτυχώς.');
    } else {
      alert('Σφάλμα backup:\n' + (errs || r.error || 'Άγνωστο σφάλμα'));
    }
    loadBackupPage();
  } catch (e) {
    alert('Σφάλμα: ' + e.message);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '▶ Backup Τώρα'; }
  }
}

export async function bkOrphans() {
  try {
    const list = await py('list_orphan_adeia_files');
    if (!list.length) { alert('Δεν βρέθηκαν ορφανά PDF αδειών.'); return; }
    const kb = n => Math.round(n / 1024) + ' KB';
    showConfirm(
      `Βρέθηκαν ${list.length} PDF αδειών που δεν τα χρησιμοποιεί καμία άδεια:\n\n` +
      list.map(o => `• ${o.name} (${kb(o.size)})`).join('\n') +
      `\n\nΘα μετακινηθούν στον υποφάκελο adeies\\_orphans του φακέλου δεδομένων (δεν διαγράφονται).`,
      async () => {
        try {
          const r = await py('quarantine_orphan_adeia_files');
          alert(`Μετακινήθηκαν ${r.moved.length} αρχεία στο adeies\\_orphans.`);
        } catch (e) { alert('⚠️ ' + e.message); }
      }
    );
  } catch (e) {
    alert('⚠️ ' + e.message);
  }
}

// Καθαρισμός παλιών αντιγράφων ασφαλείας που φτιάχνει η ίδια η εφαρμογή (πριν επαναφορά / φόρτωση νεότερης βάσης NAS)
export async function bkSafetyCopies() {
  try {
    const list = await py('list_safety_copies');
    const keep = 5;
    const by = k => list.filter(c => c.kind === k);
    const old = ['prerestore', 'presync'].flatMap(k => by(k).slice(keep));
    if (!list.length) { alert('Δεν υπάρχουν αντίγραφα ασφαλείας (prerestore / presync).'); return; }
    const mb = n => (n / 1048576).toFixed(2) + ' MB';
    if (!old.length) {
      alert(`Υπάρχουν ${by('prerestore').length} prerestore και ${by('presync').length} presync — όλα μέσα στο όριο των ${keep} ανά είδος. Δεν χρειάζεται καθαρισμός.`);
      return;
    }
    showConfirm(
      `Αντίγραφα ασφαλείας της εφαρμογής (prerestore: πριν από επαναφορά, presync: πριν από φόρτωση νεότερης βάσης NAS):\n` +
      `• prerestore: ${by('prerestore').length}   • presync: ${by('presync').length}\n\n` +
      `Θα διαγραφούν τα ${old.length} παλαιότερα (${mb(old.reduce((s, c) => s + c.size, 0))}) και θα μείνουν τα ${keep} πιο πρόσφατα κάθε είδους.\n` +
      `Η διαγραφή δεν αναιρείται.`,
      async () => {
        try {
          const r = await py('prune_safety_copies', { keep });
          alert(`Διαγράφηκαν ${r.deleted.length} αρχεία· έμειναν ${r.kept}.`);
        } catch (e) { alert('⚠️ ' + e.message); }
      }
    );
  } catch (e) {
    alert('⚠️ ' + e.message);
  }
}

const _BK_LABELS = { ylika: 'υλικά', kiniseis: 'κινήσεις' };

export async function bkRestore(path) {
  // Πριν την επαναφορά: τι περιέχει το αντίγραφο και τι έχει η τρέχουσα βάση (αν δεν διαβαστεί, συνεχίζει χωρίς αυτά)
  let preview = null;
  try { preview = await py('get_restore_preview', { path }); } catch (e) { preview = null; }
  if (preview && preview.ok === false) { alert('⚠️ ' + (preview.error || 'Το αντίγραφο δεν διαβάζεται.')); return; }
  let counts = '', warn = '';
  if (preview && preview.counts) {
    const row = (o) => Object.keys(o).map(t => `${o[t] ?? '?'} ${_BK_LABELS[t] || t}`).join(', ');
    counts = `\nΤο αντίγραφο έχει: ${row(preview.counts)}.`;
    if (preview.current) {
      counts += `\nΗ τρέχουσα βάση έχει: ${row(preview.current)}.`;
      const less = Object.keys(preview.counts).filter(t => (preview.current[t] || 0) > 0 && (preview.counts[t] || 0) < preview.current[t]);
      const empty = Object.keys(preview.counts).filter(t => (preview.current[t] || 0) > 0 && !preview.counts[t]);
      if (empty.length) warn = `\n\n⚠️ ΠΡΟΣΟΧΗ: το αντίγραφο είναι ΚΕΝΟ (${empty.map(t => _BK_LABELS[t] || t).join(', ')}) ενώ η τρέχουσα βάση έχει δεδομένα. Μάλλον δεν είναι το σωστό αρχείο.`;
      else if (less.length) warn = `\n\n⚠️ Προσοχή: το αντίγραφο έχει λιγότερα δεδομένα από την τρέχουσα βάση (${less.map(t => _BK_LABELS[t] || t).join(', ')}).`;
    }
  }
  showConfirm(
    `Επαναφορά από αντίγραφο;\n\n${path}${counts}${warn}\n\nΤα τρέχοντα δεδομένα θα αντικατασταθούν (πριν γίνει αντίγραφό τους, expvault_prerestore_…db). Η εφαρμογή θα επανεκκινηθεί.\n` +
    `Αν χρησιμοποιείς κοινή βάση στον NAS: η βάση που επαναφέρεις ανεβαίνει στον NAS ως νέα έκδοση και θα την παραλάβουν οι άλλοι υπολογιστές.`,
    async () => {
      try {
        const r = await py('restore_backup', { path });
        if (r.ok) {
          alert((r.warning ? '⚠️ ' + r.warning + '\n\n' : '✅ ') + 'Επαναφορά ολοκληρώθηκε — επανεκκίνηση εφαρμογής...');
          setTimeout(() => window.location.reload(), 1500);
        } else {
          alert('⚠️ Σφάλμα επαναφοράς:\n' + (r.error || 'Άγνωστο σφάλμα'));
        }
      } catch (e) {
        alert('⚠️ Σφάλμα: ' + e.message);
      }
    }
  );
}

// Overlay κατά το κλείσιμο (αν backup τρέχει)
if (window.api?.onBackupProgress) {
  const bar = document.getElementById('bk-progress');
  const icon = document.getElementById('bk-progress-icon');
  const msg  = document.getElementById('bk-progress-msg');
  window.api.onBackupProgress((status, message) => {
    if (status === 'wait') {
      bar.style.display = 'flex';
      icon.textContent = '⏳';
      msg.textContent = 'Κλείσιμο εφαρμογής — ανέβασμα βάσης, παρακαλώ περιμένετε…';
    } else if (status === 'start') {
      bar.style.display = 'flex';
      icon.textContent = '💾';
      msg.textContent = 'Γίνεται backup... παρακαλώ περιμένετε.';
    } else if (status === 'done') {
      icon.textContent = '✅';
      msg.textContent = 'Backup ολοκληρώθηκε.';
    } else if (status === 'error') {
      bar.style.display = 'flex';   // μπορεί να μην προηγήθηκε 'start' (χωρίς backup στην έξοδο)
      icon.textContent = '⚠️';
      msg.textContent = message || 'Το backup δεν ολοκληρώθηκε πλήρως — ελέγξτε τη σελίδα Backup. Κλείσιμο εφαρμογής.';
    }
  });
}
