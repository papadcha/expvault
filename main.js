const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron');
const { autoUpdater } = require('electron-updater');
const { spawn } = require('child_process');
const path = require('path');
const os = require('os');
const fs = require('fs');
const https = require('https');
const { registerVersionIPC, checkVersionNotice, checkForUpdatesV2 } = require('./version-check');

// electron-updater και checkVersionNotice() κοιτάζουν και οι δύο το GitHub repo
// papadcha/expvault (μόνο v1.x releases εκεί) — ένα side-by-side build σαν το
// "ExpVault+" (δικό του package.json name, βλ. dual-install setup) θα τα έβλεπε
// σαν *νεότερη* έκδοση και θα προσπαθούσε να αυτο-εγκατασταθεί πάνω τους. Τρέχουν
// μόνο στο πραγματικό, released main-line build.
const IS_MAIN_LINE = require('./package.json').name === 'expvault';

let mainWindow = null;
let helpWindow = null;
let adeiaPreviewWindow = null;
let splashWindow = null;
let pythonProcess = null;
let pendingRequests = {};
let reqCounter = 0;
let bridgeReady = false;
let queuedMessages = [];

function getPythonPath() {
  const backendDir = path.join(__dirname, 'backend');
  const venvPython = path.join(backendDir, 'venv',
    os.platform() === 'win32' ? 'Scripts/python.exe' : 'bin/python3'
  );
  if (fs.existsSync(venvPython)) return venvPython;
  return os.platform() === 'win32' ? 'python' : 'python3';
}

function getBridgeExe() {
  // Σε packaged mode υπάρχει bridge.exe compiled με PyInstaller
  const exeName = os.platform() === 'win32' ? 'bridge.exe' : 'bridge';
  const exePath = path.join(process.resourcesPath, 'bridge', exeName);
  if (fs.existsSync(exePath)) return exePath;
  return null;
}

function getBundledRclone() {
  // Bundled μόνο για Windows (βλ. extraResources στο package.json) — σε
  // Linux/Mac ή αν λείπει, γίνεται fallback στο rclone του system PATH.
  if (os.platform() !== 'win32') return null;
  const rclonePath = app.isPackaged
    ? path.join(process.resourcesPath, 'assets', 'rclone', 'rclone.exe')
    : path.join(__dirname, 'assets', 'rclone', 'rclone.exe');
  return fs.existsSync(rclonePath) ? rclonePath : null;
}

// Φάκελος δεδομένων του bridge (dev: backend/, packaged: userData) — ορίζεται στο startBridge().
// Χρησιμοποιείται για να επιτρέπονται μόνο αρχεία μέσα στο <data>/adeies στο παράθυρο προεπισκόπησης.
let bridgeDataDir = null;

function startBridge() {
  const bridgeExe = getBridgeExe();
  const userDataDir = app.getPath('userData');
  fs.mkdirSync(userDataDir, { recursive: true });

  const fontsDir = app.isPackaged
    ? path.join(process.resourcesPath, 'assets', 'fonts')
    : path.join(__dirname, 'assets', 'fonts');
  const rclonePath = getBundledRclone();

  const bridgeEnv = {
    ...process.env,
    PYTHONUNBUFFERED: '1',
    EXPVAULT_DATA_DIR: userDataDir,
    EXPVAULT_FONTS_DIR: fontsDir,
    ...(rclonePath ? { EXPVAULT_RCLONE_PATH: rclonePath } : {}),
  };

  let cmd, args, cwd;
  if (bridgeExe) {
    // Production: PyInstaller compiled exe
    cmd = bridgeExe;
    args = [];
    cwd = path.dirname(bridgeExe);
    console.log(`[Bridge] Starting packaged: ${bridgeExe}`);
  } else {
    // Development: run bridge.py with Python
    const backendDir = path.join(__dirname, 'backend');
    cmd = getPythonPath();
    args = [path.join(backendDir, 'bridge.py')];
    cwd = backendDir;
    // Σε dev mode χρησιμοποιούμε τον backend φάκελο για τα δεδομένα
    bridgeEnv.EXPVAULT_DATA_DIR = backendDir;
    console.log(`[Bridge] Starting dev: ${cmd} ${args[0]}`);
  }

  bridgeDataDir = bridgeEnv.EXPVAULT_DATA_DIR;

  pythonProcess = spawn(cmd, args, {
    cwd,
    stdio: ['pipe', 'pipe', 'pipe'],
    env: bridgeEnv,
  });

  let buffer = '';
  pythonProcess.stdout.on('data', (data) => {
    buffer += data.toString();
    const lines = buffer.split('\n');
    buffer = lines.pop();
    for (const line of lines) {
      if (!line.trim()) continue;
      try {
        const msg = JSON.parse(line);
        if (msg.ready) {
          console.log('[Bridge] Ready');
          bridgeReady = true;
          for (const m of queuedMessages) pythonProcess.stdin.write(m + '\n');
          queuedMessages = [];
          return;
        }
        const pending = pendingRequests[msg.id];
        if (pending) {
          delete pendingRequests[msg.id];
          if (msg.error) pending.reject(new Error(msg.error));
          else pending.resolve(msg.result);
        }
      } catch (e) {
        console.error('[Bridge] JSON parse error:', line);
      }
    }
  });

  pythonProcess.stderr.on('data', d => console.error('[Bridge ERR]', d.toString().trim()));
  pythonProcess.on('exit', (code) => {
    console.log(`[Bridge] Exited with code ${code}`);
    if (mainWindow && code !== 0)
      dialog.showErrorBox('Σφάλμα', `Το Python process τερματίστηκε (κωδικός ${code}).`);
  });
}

function callPython(cmd, payload = {}) {
  return new Promise((resolve, reject) => {
    const id = ++reqCounter;
    pendingRequests[id] = { resolve, reject };
    const msg = JSON.stringify({ id, cmd, payload });
    if (bridgeReady) pythonProcess.stdin.write(msg + '\n');
    else queuedMessages.push(msg);
    setTimeout(() => {
      if (pendingRequests[id]) {
        delete pendingRequests[id];
        reject(new Error(`Timeout: ${cmd}`));
      }
    }, 120000);
  });
}

const PRESENCE_INTERVAL_MS = 90 * 1000; // εντός του 1-2 λεπτών του spec
let presenceInterval = null;
let pollInterval = null;
const LEASE_POLL_INTERVAL_MS = 5 * 1000;

function startPresenceHeartbeat() {
  // Heartbeat + ανανέωση του δικαιώματος καταχώρησης (lease) στον ίδιο κύκλο.
  const sendOnce = () => callPython('send_heartbeat')
    .catch(e => console.error('[Presence] heartbeat απέτυχε:', e.message))
    .then(() => callPython('lease_tick'))
    .catch(e => console.error('[Lease] ανανέωση απέτυχε:', e.message));
  sendOnce();
  presenceInterval = setInterval(sendOnce, PRESENCE_INTERVAL_MS);

  // Γρήγορος κύκλος (5″) για αιτήματα παράδοσης του δικαιώματος — χωρίς I/O στον NAS όταν δεν υπάρχει αίτημα.
  let polling = false;
  pollInterval = setInterval(() => {
    if (polling) return;
    polling = true;
    callPython('lease_poll').catch(() => {}).finally(() => { polling = false; });
  }, LEASE_POLL_INTERVAL_MS);
}

// Πρέπει να μείνει συγχρονισμένο με τη λίστα `if cmd == '...'` του backend/bridge.py —
// αν προστεθεί νέα εντολή εκεί, πρέπει να προστεθεί και εδώ αλλιώς αποτυγχάνει σιωπηλά.
const ALLOWED_PYTHON_COMMANDS = new Set([
  'get_ylika', 'add_yliko', 'update_yliko', 'delete_yliko',
  'get_promitheftes', 'add_promitheftis', 'update_promitheftis', 'delete_promitheftis',
  'get_adeies', 'add_adeia', 'update_adeia', 'get_adeia_ylika', 'get_adeies_ypoloipa',
  'close_period', 'reopen_period', 'get_kleisimata', 'get_auxon_counter', 'set_auxon_counter',
  'get_adeia_katigoria_remaining', 'check_adeia_thresholds', 'set_adeia_katigoria',
  'delete_adeia_yliko', 'delete_adeia',
  'attach_adeia_file', 'get_adeia_file', 'remove_adeia_file', 'list_orphan_adeia_files', 'quarantine_orphan_adeia_files', 'get_restore_preview', 'list_safety_copies', 'prune_safety_copies',
  'get_kiniseis', 'add_kinisi', 'update_kinisi', 'update_agora_ref', 'delete_kinisi',
  'batch_update_parstatiko',
  'get_apothemates',
  'save_ypologismos', 'get_ypologismos', 'delete_ypologismos', 'compare_ypologismos',
  'check_parstatiko', 'get_agores_with_pending_epistrofes', 'assign_epistrofi_parstatiko',
  'get_epistrofes_without_parstatiko', 'get_kiniseis_by_parstatiko_yliko',
  'delete_kiniseis_by_parstatiko', 'delete_parstatiko_with_related', 'check_ekkremotita',
  'get_last_eisagogi_parstatiko',
  'parse_pdf', 'extract_pdf_text', 'parse_import_data',
  'list_pdf_templates', 'delete_pdf_template', 'preview_pdf_template', 'save_pdf_template',
  'export_pdf_templates', 'import_pdf_templates', 'build_and_preview_pdf_template',
  'export_ypologismos_pdf', 'export_pdf', 'export_excel', 'export_docx', 'export_lista_agores',
  'export_deltio_drastiriotitas_excel', 'export_deltio_drastiriotitas_pdf',
  'export_import_receipt',
  'get_backup_config', 'save_backup_config', 'run_backup', 'check_startup_backups',
  'list_backups', 'restore_backup',
  'list_rclone_remotes', 'list_remotes_detail', 'delete_remote',
  'list_presence', 'get_presence_status', 'whoami',
  'lease_status', 'lease_acquire', 'lease_takeover', 'sync_load', 'sync_push_force',
  'lease_request_takeover', 'lease_poll', 'lease_close_prepare', 'lease_handover_answer', 'lease_give_up', 'lease_hand_now',
]);

function setupIPC() {
  ipcMain.handle('python', async (event, cmd, payload) => {
    if (!ALLOWED_PYTHON_COMMANDS.has(cmd)) {
      return { ok: false, error: `Άγνωστη εντολή: ${cmd}` };
    }
    try {
      return { ok: true, result: await callPython(cmd, payload) };
    } catch (e) {
      return { ok: false, error: e.message };
    }
  });

  // ── Αντίγραφο άδειας (v3): επιλογή αρχείου + προεπισκόπηση σε ΞΕΧΩΡΙΣΤΟ παράθυρο ──
  ipcMain.handle('open-adeia-file-dialog', async () => {
    const { canceled, filePaths } = await dialog.showOpenDialog(mainWindow, {
      title: 'Αντίγραφο άδειας',
      filters: [{ name: 'PDF', extensions: ['pdf'] }],
      properties: ['openFile'],
    });
    return canceled ? null : filePaths[0];
  });

  ipcMain.handle('open-adeia-preview', async (_e, { filePath, title }) => {
    // Μόνο αρχεία μέσα στον φάκελο <data>/adeies — ποτέ αυθαίρετη διαδρομή από το renderer.
    const adeiesDir = bridgeDataDir ? path.resolve(bridgeDataDir, 'adeies') + path.sep : null;
    const resolved = typeof filePath === 'string' ? path.resolve(filePath) : '';
    if (!adeiesDir || !resolved.startsWith(adeiesDir) || !fs.existsSync(resolved)) {
      return { ok: false, error: 'Το αρχείο δεν βρέθηκε.' };
    }
    if (adeiaPreviewWindow && !adeiaPreviewWindow.isDestroyed()) adeiaPreviewWindow.close();
    adeiaPreviewWindow = new BrowserWindow({
      width: 1000, height: 900,
      title: `Αντίγραφο άδειας ${String(title || '')}`.trim(),
      icon: path.join(__dirname, 'assets', 'icon.png'),
      autoHideMenuBar: true,
      webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
    });
    adeiaPreviewWindow.setMenu(null);
    // Ο viewer του PDF αλλάζει τον τίτλο στο μεταδεδομένο του αρχείου («untitled») — κράτα τον αριθμό άδειας.
    adeiaPreviewWindow.on('page-title-updated', (ev) => ev.preventDefault());
    // PDF → ενσωματωμένος viewer του Chromium· εικόνα → φορτώνεται απευθείας.
    adeiaPreviewWindow.loadFile(resolved);
    adeiaPreviewWindow.on('closed', () => { adeiaPreviewWindow = null; });
    return { ok: true };
  });

  ipcMain.handle('open-adeia-external', async (_e, { filePath }) => {
    const adeiesDir = bridgeDataDir ? path.resolve(bridgeDataDir, 'adeies') + path.sep : null;
    const resolved = typeof filePath === 'string' ? path.resolve(filePath) : '';
    if (!adeiesDir || !resolved.startsWith(adeiesDir) || !fs.existsSync(resolved)) {
      return { ok: false, error: 'Το αρχείο δεν βρέθηκε.' };
    }
    const err = await shell.openPath(resolved);
    return err ? { ok: false, error: err } : { ok: true };
  });

  // ── Βοήθεια (Οδηγός Χρήσης) σε ξεχωριστό παράθυρο ──
  ipcMain.handle('open-help-window', async () => {
    if (helpWindow && !helpWindow.isDestroyed()) {
      if (helpWindow.isMinimized()) helpWindow.restore();
      helpWindow.focus();
      return { ok: true };
    }
    helpWindow = new BrowserWindow({
      width: 980, height: 860,
      title: 'ExpVault — Βοήθεια',
      icon: path.join(__dirname, 'assets', 'icon.png'),
      autoHideMenuBar: true,
      webPreferences: {
        preload: path.join(__dirname, 'preload.js'),
        contextIsolation: true,
        nodeIntegration: false,
      },
    });
    helpWindow.setMenu(null);
    helpWindow.loadFile(path.join(__dirname, 'help.html'));
    helpWindow.on('closed', () => { helpWindow = null; });
    return { ok: true };
  });

  ipcMain.handle('open-file-dialog', async () => {
    const { canceled, filePaths } = await dialog.showOpenDialog({
      filters: [{ name: 'PDF', extensions: ['pdf'] }],
      properties: ['openFile']
    });
    return canceled ? null : filePaths[0];
  });

  ipcMain.handle('save-file-dialog', async (event, { defaultName, ext }) => {
    const filters = ext === 'pdf'
      ? [{ name: 'PDF Files', extensions: ['pdf'] }]
      : ext === 'docx'
      ? [{ name: 'Word Files', extensions: ['docx'] }]
      : [{ name: 'Excel Files', extensions: ['xlsx'] }];
    const downloadsPath = app.getPath('downloads');
    const { canceled, filePath } = await dialog.showSaveDialog(mainWindow, {
      defaultPath: require('path').join(downloadsPath, defaultName),
      filters
    });
    return canceled ? null : filePath;
  });

  ipcMain.handle('open-import-data-dialog', async () => {
    const { canceled, filePaths } = await dialog.showOpenDialog(mainWindow, {
      filters: [{ name: 'JSON / CSV / ZIP', extensions: ['json', 'csv', 'zip'] }],
      properties: ['openFile']
    });
    return canceled ? null : filePaths[0];
  });

  ipcMain.handle('open-import-folder-dialog', async () => {
    const { canceled, filePaths } = await dialog.showOpenDialog(mainWindow, {
      properties: ['openDirectory']
    });
    return canceled ? null : filePaths[0];
  });

  ipcMain.handle('open-json-dialog', async () => {
    const { canceled, filePaths } = await dialog.showOpenDialog(mainWindow, {
      filters: [{ name: 'JSON', extensions: ['json'] }],
      properties: ['openFile']
    });
    return canceled ? null : filePaths[0];
  });

  ipcMain.handle('save-json-dialog', async (event, { defaultName }) => {
    const downloadsPath = app.getPath('downloads');
    const { canceled, filePath } = await dialog.showSaveDialog(mainWindow, {
      defaultPath: require('path').join(downloadsPath, defaultName),
      filters: [{ name: 'JSON', extensions: ['json'] }]
    });
    return canceled ? null : filePath;
  });

  ipcMain.handle('open-dir-dialog', async () => {
    const { canceled, filePaths } = await dialog.showOpenDialog(mainWindow, {
      properties: ['openDirectory', 'createDirectory']
    });
    return canceled ? null : filePaths[0];
  });

  ipcMain.handle('open-rclone-terminal', async () => {
    function trySpawn(cmd, args, opts = {}) {
      return new Promise((resolve) => {
        try {
          const child = spawn(cmd, args, { detached: true, stdio: 'ignore', ...opts });
          child.on('error', () => resolve(false));
          child.unref();
          setTimeout(() => resolve(true), 200);
        } catch { resolve(false); }
      });
    }
    if (os.platform() === 'win32') {
      const rcloneCmd = getBundledRclone() || 'rclone';
      // Δοκιμή Windows Terminal πρώτα, μετά PowerShell, μετά cmd
      const attempts = [
        ['wt.exe', ['powershell', '-NoExit', '-Command', `& "${rcloneCmd}" config`]],
        ['powershell.exe', ['-NoExit', '-Command', `& "${rcloneCmd}" config`]],
        ['cmd.exe', ['/K', `"${rcloneCmd}" config`]],
      ];
      for (const [cmd, args] of attempts) {
        if (await trySpawn(cmd, args, { shell: false })) return { ok: true };
      }
      return { ok: false, error: 'Δεν βρέθηκε terminal — εκτελέστε χειροκίνητα: rclone config' };
    }
    const attempts = [
      ['alacritty', ['-e', 'rclone', 'config']],
      ['konsole',   ['-e', 'rclone', 'config']],
      ['kitty',     ['rclone', 'config']],
      ['gnome-terminal', ['--', 'rclone', 'config']],
      ['xfce4-terminal', ['-e', 'rclone config']],
      ['xterm',     ['-e', 'rclone config']],
    ];
    for (const [cmd, args] of attempts) {
      if (await trySpawn(cmd, args)) return { ok: true };
    }
    return { ok: false, error: 'Δεν βρέθηκε terminal — εκτελέστε χειροκίνητα: rclone config' };
  });

  ipcMain.handle('open-external', (_, url) => shell.openExternal(url));
  ipcMain.on('update-install', () => autoUpdater.quitAndInstall());
  registerVersionIPC();

  ipcMain.on('splash-close', () => splashWindow?.close());

  ipcMain.on('window-minimize', () => mainWindow?.minimize());
  ipcMain.on('window-maximize', () => {
    mainWindow?.isMaximized() ? mainWindow.unmaximize() : mainWindow?.maximize();
  });
  ipcMain.on('window-close', () => mainWindow?.close());
}

function checkForUpdatesManually() {
  const currentVersion = app.getVersion();
  const req = https.get({
    hostname: 'api.github.com',
    path: '/repos/papadcha/expvault/releases/latest',
    headers: { 'User-Agent': 'ExpVault-Updater' },
    timeout: 10000,
  }, (res) => {
    const chunks = [];
    res.on('data', chunk => chunks.push(chunk));
    res.on('end', () => {
      try {
        const release = JSON.parse(Buffer.concat(chunks).toString('utf-8'));
        // Αγνοούμε pre-release/build suffix (π.χ. "1.0.4-beta.1" → "1.0.4")
        const latest = release.tag_name?.replace(/^v/, '').split(/[-+]/)[0];
        if (!latest) return;
        const parseVer = (v) => (v || '').split('.').map(n => parseInt(n, 10) || 0);
        const [la, lb, lc] = parseVer(latest);
        const [ca, cb, cc] = parseVer(currentVersion);
        const isNewer = la > ca || (la === ca && lb > cb) || (la === ca && lb === cb && lc > cc);
        if (isNewer) {
          mainWindow?.webContents.send('update-status', {
            type: 'notify-only',
            version: latest,
            url: release.html_url,
          });
        }
      } catch (e) {
        console.error('[Updater] Parse error:', e.message);
      }
    });
  });
  req.on('error', err => console.error('[Updater] Network error:', err.message));
  req.on('timeout', () => req.destroy());
}

function setupAutoUpdater() {
  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;

  autoUpdater.on('update-available', (info) => {
    mainWindow?.webContents.send('update-status', { type: 'available', version: info.version });
  });

  autoUpdater.on('download-progress', (progress) => {
    mainWindow?.webContents.send('update-status', { type: 'progress', percent: Math.round(progress.percent) });
  });

  autoUpdater.on('update-downloaded', (info) => {
    mainWindow?.webContents.send('update-status', { type: 'downloaded', version: info.version });
  });

  autoUpdater.on('error', (err) => {
    console.error('[Updater] electron-updater error:', err.message);
    checkForUpdatesManually();
  });

  try {
    autoUpdater.checkForUpdates();
  } catch (e) {
    console.error('[Updater] checkForUpdates failed:', e.message);
    checkForUpdatesManually();
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1600, height: 900,
    minWidth: 1024, minHeight: 700,
    frame: false,
    titleBarStyle: 'hidden',
    backgroundColor: '#0f2040',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
    icon: path.join(__dirname, 'assets', 'icon.png'),
    show: false,
  });

  mainWindow.loadFile(path.join(__dirname, 'index.html'));
  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
    if (app.isPackaged) {
      if (IS_MAIN_LINE) {
        setTimeout(setupAutoUpdater, 3000);
        setTimeout(() => checkVersionNotice(mainWindow), 4000);
      } else {
        // ExpVault+/v2 — δικό του, ασφαλέστερο μηχανισμό, βλ. version-check.js.
        setTimeout(() => checkForUpdatesV2(mainWindow), 4000);
      }
    }
  });

  // ΔΙΟΡΘΩΘΗΚΕ 2026-09-08 (εντοπίστηκε πρώτα στο port, C:\intake-tool\main.js): το
  // preventDefault() γινόταν ΜΕΤΑ από ένα await (το get_backup_config), αλλά το
  // 'close' event του Electron είναι synchronous -- αν δεν καλέσεις preventDefault()
  // πριν επιστρέψει ο handler (πριν από οποιοδήποτε await), το Electron προχωράει στο
  // default close ΑΜΕΣΩΣ, αγνοώντας τελείως το async backup logic που ακολουθεί.
  // Επιβεβαιώθηκε στην πράξη (Playwright, throwaway test DB): το παράθυρο έκλεινε σε
  // <50ms, μηδέν backup, ανεξάρτητα από το αν υπήρχε configured path ή όχι.
  // Λύση: preventDefault() ΠΑΝΤΑ πρώτο πράγμα, synchronously· ο async έλεγχος του
  // config τρέχει μετά και αποφασίζει αν χρειάζεται πραγματικό backup πριν το
  // πραγματικό mainWindow.close() (bypassed δεύτερη φορά μέσω _closeInProgress).
  let _closeInProgress = false;
  let _closeStarted = false;
  mainWindow.on('close', (e) => {
    if (_closeInProgress) return;
    e.preventDefault();
    if (_closeStarted) return;   // δεύτερο πάτημα του Χ όσο τρέχει το κλείσιμο: αγνοείται (αλλιώς διπλό backup)
    _closeStarted = true;

    (async () => {
      // Σειρά κλεισίματος: ανέβασμα βάσης → backup → άφημα δικαιώματος → κλείσιμο.
      //  • αναγνώστης (δεν κρατά το δικαίωμα): κλείνει ΑΜΕΣΩΣ, χωρίς backup — δεν έχει αλλαγές να σώσει·
      //  • αποτυχία ανεβάσματος ή σύγκρουση: το δικαίωμα ΔΕΝ αφήνεται και η εφαρμογή το δείχνει πριν κλείσει.
      let prep = { role: 'single', upload: { ok: true } };
      mainWindow.webContents.send('backup-progress', 'wait');
      try { prep = await callPython('lease_close_prepare'); } catch (err) {
        console.error('[Lease] close_prepare απέτυχε:', err.message);
      }

      // Dev mode (npm start): ποτέ backup στην έξοδο — αλλιώς δεκάδες δοκιμαστικά
      // κλεισίματα την ημέρα εκτοπίζουν (max_keep) τα πραγματικά backups.
      // Επιπλέον, ο χρήστης μπορεί να το κλείσει από τη σελίδα Backup (backup_on_exit).
      let hasPaths = false;
      try {
        const cfg = await callPython('get_backup_config');
        // EXPVAULT_FORCE_EXIT_BACKUP=1 → επιτρέπει το backup στην έξοδο και σε dev
        // (για έλεγχο του handler του κλεισίματος χωρίς build).
        const allowExitBackup = app.isPackaged || process.env.EXPVAULT_FORCE_EXIT_BACKUP === '1';
        hasPaths = prep.role !== 'viewer' && allowExitBackup && cfg?.backup_on_exit !== false &&
                   Array.isArray(cfg?.paths) && cfg.paths.some(p => p);
      } catch {}

      if (hasPaths) {
        mainWindow.webContents.send('backup-progress', 'start');
        let complete = false;
        try {
          // Το run_backup δεν πετάει σφάλμα όταν αποτυγχάνει ένας προορισμός (π.χ. NAS εκτός)
          const r = await callPython('run_backup');
          complete = r?.ok && (r.results || []).every(x => x.ok && !x.warning);
        } catch (err) {
          console.error('[Backup] Error on close:', err.message);
        }
        mainWindow.webContents.send('backup-progress', complete ? 'done' : 'error');
        await new Promise(r => setTimeout(r, complete ? 900 : 3000));
      }

      // Άφημα του δικαιώματος καταχώρησης (μετά το backup), ώστε να μπορεί να πάρει άλλος αμέσως.
      if (prep.role !== 'viewer') {
        mainWindow.webContents.send('backup-progress', 'wait');
        let releaseError = prep.upload?.ok === false ? (prep.upload.error || 'Η βάση δεν ανέβηκε στον NAS.') : null;
        if (!releaseError) {
          try {
            const rel = await callPython('lease_release');
            if (rel?.release_error) releaseError = rel.release_error;
          } catch (err) {
            console.error('[Lease] release απέτυχε:', err.message);
          }
        }
        if (releaseError) {
          console.error('[Lease] το δικαίωμα ΔΕΝ αφέθηκε:', releaseError);
          mainWindow.webContents.send('backup-progress', 'error', closeReleaseMessage(releaseError));
          await new Promise(r => setTimeout(r, 7000));
        }
      }

      _closeInProgress = true;
      mainWindow.close();
    })();
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
    if (splashWindow && !splashWindow.isDestroyed()) splashWindow.close();
  });
}

// Μήνυμα όταν στο κλείσιμο δεν αφέθηκε το δικαίωμα: λέει ΤΟΝ ΛΟΓΟ και τι να κάνει ο χειριστής
// (σύγκρουση με νεότερη βάση ≠ NAS που δεν απαντά· σε κάθε περίπτωση οι αλλαγές είναι μόνο εδώ).
function closeReleaseMessage(reason) {
  const text = String(reason || '');
  if (/σύγκρουση/.test(text)) {
    return 'Το δικαίωμα καταχώρησης ΔΕΝ αφέθηκε: υπάρχει νεότερη βάση στον NAS (σύγκρουση) και η βάση αυτού του υπολογιστή δεν ανέβηκε. ' +
           'Στο επόμενο άνοιγμα θα ζητηθεί να επιλέξεις· η τοπική βάση κρατιέται ως αντίγραφο. Μην καταχωρείς από άλλον υπολογιστή μέχρι τότε.';
  }
  let why = text.replace(/^.*το δικαίωμα δεν αφέθηκε:\s*/, '').trim();
  if (/^Η βάση δεν ανέβηκε στον NAS\.?$/.test(why)) why = '';
  return 'Η βάση ΔΕΝ ανέβηκε στον NAS' + (why ? ` (${why})` : '') + ' και το δικαίωμα καταχώρησης παραμένει σε εσένα. ' +
         'Οι αλλαγές σου είναι μόνο σε αυτόν τον υπολογιστή — άνοιξε ξανά την εφαρμογή όταν επανέλθει ο NAS και μην καταχωρείς από άλλον υπολογιστή πριν.';
}

// Μόνο μία άδεια είναι σε ισχύ κάθε φορά — ίδια λογική με το js/adeies.js
// (renderer), αλλά διπλωμένη εδώ γιατί το splash window τρέχει στη main
// διεργασία, πριν καν φορτωθεί το index.html.
function pickActiveAdeia(adeies) {
  if (!adeies || !adeies.length) return null;
  const sorted = [...adeies].sort((a, b) => {
    const da = a.imerominia_ekdosis || '', db = b.imerominia_ekdosis || '';
    return da !== db ? db.localeCompare(da) : b.id - a.id;
  });
  // Σε ισχύ = δεν έχει παύσει (πρώτη από λήξη/ενημέρωση αρχής = telos_isxyos)· αλλιώς η πιο πρόσφατη
  // Πρώτα η πιο πρόσφατη έγκυρη (ημερομηνία παύσης που δεν πέρασε)· αλλιώς η πιο πρόσφατη με ημερομηνία (ληγμένη)· αλλιώς η πιο πρόσφατη
  const dated = sorted.filter(a => a.telos_isxyos);
  return dated.find(a => daysUntilDate(a.telos_isxyos) >= 0) || dated[0] || sorted[0];
}

function daysUntilDate(dateStr) {
  if (!dateStr) return null;
  const today = new Date(); today.setHours(0, 0, 0, 0);
  return Math.round((new Date(dateStr + 'T00:00:00') - today) / 86400000);
}

async function waitStartupCheck(maxMs = 6000) {
  const t0 = Date.now();
  while (Date.now() - t0 < maxMs) {
    try {
      const st = await callPython('lease_status');
      if (!st || st.mode !== 'checking') return;
    } catch (e) { return; }
    await new Promise(r => setTimeout(r, 300));
  }
}

function createSplashWindow() {
  splashWindow = new BrowserWindow({
    width: 440, height: 280,
    frame: false, resizable: false, movable: true,
    minimizable: false, maximizable: false, fullscreenable: false,
    alwaysOnTop: true, center: true, show: false, skipTaskbar: true,
    backgroundColor: '#0f2040',
    webPreferences: {
      preload: path.join(__dirname, 'splash-preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  splashWindow.loadFile(path.join(__dirname, 'splash.html'));
  splashWindow.once('ready-to-show', () => splashWindow?.show());
  splashWindow.on('closed', () => { splashWindow = null; });

  // Πρώτα ο πρώτος έλεγχος της εκκίνησης (lease_tick): αν ο άλλος υπολογιστής έχει νεότερη βάση, φορτώνεται εκεί —
  // αλλιώς το splash έδειχνε τις ημερομηνίες της προηγούμενης φοράς. Όριο αναμονής, ώστε ένας NAS που δεν απαντά να μην το καθυστερεί.
  waitStartupCheck().then(() => callPython('get_adeies')).then(adeies => {
    const active = pickActiveAdeia(adeies);
    if (!active) { splashWindow?.close(); return; }
    splashWindow?.webContents.send('adeia-info', {
      arithmos_adeias: active.arithmos_adeias,
      imerominia_lixis: active.telos_isxyos,
      days_left: daysUntilDate(active.telos_isxyos),
    });
  }).catch(e => {
    console.error('[Splash] Αποτυχία φόρτωσης άδειας:', e.message);
    splashWindow?.close();
  });
}

app.commandLine.appendSwitch('lang', 'el');

// Μία εμφάνιση της εφαρμογής ανά φάκελο δεδομένων: δύο εφαρμογές πάνω στην ίδια βάση θα έτρεχαν δύο bridges
// στο ίδιο SQLite και θα έπαιρναν και οι δύο το δικαίωμα καταχώρησης (ίδιο όνομα υπολογιστή/χρήστη).
// Το κλείδωμα του Electron είναι ανά userData, άρα εφαρμογές με διαφορετικό --user-data-dir (δοκιμές) δεν επηρεάζονται.
// Η δεύτερη εμφάνιση κλείνει αμέσως και φέρνει μπροστά το παράθυρο της πρώτης.
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
  });

  app.whenReady().then(() => {
    setupIPC();
    startBridge();
    startPresenceHeartbeat();
    createSplashWindow();
    createWindow();
  });
}

app.on('window-all-closed', () => {
  if (presenceInterval) clearInterval(presenceInterval);
  if (pollInterval) clearInterval(pollInterval);
  if (pythonProcess) {
    pythonProcess.stdin.end();
    pythonProcess.kill('SIGTERM');
  }
  setTimeout(() => app.quit(), 300);
});

app.on('activate', () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow();
});
