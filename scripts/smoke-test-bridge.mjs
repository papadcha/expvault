// Guards against the class of bug behind bridge.exe v1.0.4: bridge.spec's
// PyInstaller `excludes` silently drops a package a bundled dependency
// actually needs (PIL, required by reportlab 5.x), or a code path has a
// NameError that only fires at runtime — both invisible to `pip`/`node`
// and to a plain "does it launch" check. This spawns the freshly-built
// bridge.exe exactly like main.js does, against a throwaway fresh DB
// (also exercises the new-install migration path), and fires the exact
// commands that broke last time: Greek round-trip via stdin, and every
// document-export format. Run after PyInstaller, before packaging.
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync, existsSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const BRIDGE_EXE = process.argv[2] || join(import.meta.dirname, '..', 'backend', 'dist', 'bridge', 'bridge.exe');

if (!existsSync(BRIDGE_EXE)) {
  console.error(`smoke-test-bridge: δεν βρέθηκε το bridge.exe στο ${BRIDGE_EXE}`);
  process.exit(1);
}

const dataDir = mkdtempSync(join(tmpdir(), 'expvault-smoke-'));
const outDir  = mkdtempSync(join(tmpdir(), 'expvault-smoke-out-'));

const proc = spawn(BRIDGE_EXE, [], {
  stdio: ['pipe', 'pipe', 'pipe'],
  env: { ...process.env, EXPVAULT_DATA_DIR: dataDir },
});

let buffer = '';
const pending = new Map();
let reqId = 1;
let readyResolve;
const readyPromise = new Promise((r) => { readyResolve = r; });

let stderrBuf = '';
proc.stderr.on('data', (d) => { stderrBuf += d.toString('utf8'); });

proc.stdout.on('data', (data) => {
  buffer += data.toString('utf8');
  let idx;
  while ((idx = buffer.indexOf('\n')) >= 0) {
    const line = buffer.slice(0, idx).trim();
    buffer = buffer.slice(idx + 1);
    if (!line) continue;
    const msg = JSON.parse(line);
    if (msg.ready) { readyResolve(); continue; }
    const p = pending.get(msg.id);
    if (p) { pending.delete(msg.id); p(msg); }
  }
});

function call(cmd, payload = {}) {
  return new Promise((resolve, reject) => {
    const id = reqId++;
    pending.set(id, resolve);
    proc.stdin.write(JSON.stringify({ id, cmd, payload }) + '\n');
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); reject(new Error(`timeout: ${cmd}`)); } }, 10_000);
  });
}

const failures = [];
function check(label, cond) {
  if (!cond) failures.push(label);
  console.log(`  ${cond ? 'OK  ' : 'FAIL'} ${label}`);
}

try {
  const bootTimeout = setTimeout(() => { throw new Error('bridge δεν έστειλε {"ready":true} μέσα σε 10s — δες stderr:\n' + stderrBuf); }, 10_000);
  await readyPromise;
  clearTimeout(bootTimeout);
  console.log('bridge ready (νέα, άδεια βάση — δοκιμή του migration path σε "νέα εγκατάσταση")');

  // 1. Βασικό read σε άδεια βάση — πιάνει crashes στο migration path.
  const ylika = await call('get_ylika');
  check('get_ylika σε νέα βάση', !ylika.error);

  // 2. Ελληνικό round-trip μέσω stdin — bug: αλλοιωμένο κείμενο (cp1252 misdecode).
  const GREEK = 'ΔΟΚΙΜΗ Ζελατοδυναμίτιδα ΧΑΛΚΙΔΙΚΗΣ — Ωμέγα';
  const add = await call('add_promitheftis', { onoma: GREEK, syntomografia: 'SMOKE' });
  check('add_promitheftis (ελληνικό κείμενο)', !add.error);
  const proms = await call('get_promitheftes');
  const found = proms.result?.find((p) => p.syntomografia === 'SMOKE');
  check('ελληνικό κείμενο round-trip χωρίς αλλοίωση', found?.onoma === GREEK);
  if (found) await call('delete_promitheftis', { id: found.id });

  // 3. Presence module — εισάγεται σωστά (bridge.spec hiddenimports) και κάνει
  //    σωστά short-circuit χωρίς configured cloud remote, χωρίς δίκτυο.
  const hb = await call('send_heartbeat');
  check('send_heartbeat εισάγεται σωστά (skip χωρίς configured remote)', !hb.error && hb.result?.skipped === true);
  const pres = await call('list_presence');
  check('list_presence εισάγεται σωστά (άδεια λίστα χωρίς configured remote)', !pres.error && Array.isArray(pres.result) && pres.result.length === 0);

  // 3b. Αντίγραφο άδειας (v3): attach/get/remove — bug που πιάνει: ξεχασμένο hiddenimport 'adeia_files'
  //     (ModuleNotFoundError μόνο στο packaged exe) ή σπασμένο migration της στήλης adeia_arxeio.
  const adeiaAdd = await call('add_adeia', { arithmos_adeias: 'SMOKE-ADEIA' });
  const adeiaId = adeiaAdd.result?.id;
  const sample = join(outDir, 'adeia-sample.pdf');
  writeFileSync(sample, '%PDF-1.4\n%smoke\n');
  const att = await call('attach_adeia_file', { adeia_id: adeiaId, source_path: sample });
  check('attach_adeia_file αντιγράφει το αρχείο', !att.error && att.result?.exists === true && existsSync(att.result?.path || ''));
  const bad = await call('attach_adeia_file', { adeia_id: adeiaId, source_path: join(outDir, 'nofile.exe') });
  check('attach_adeia_file απορρίπτει μη έγκυρο αρχείο', !!bad.error);
  const rm = await call('remove_adeia_file', { adeia_id: adeiaId });
  check('remove_adeia_file σβήνει το αντίγραφο', !rm.error && rm.result?.exists === false && !existsSync(att.result?.path || 'x'));
  if (adeiaId) await call('delete_adeia', { id: adeiaId });

  // 3c. Κλείσιμο περιόδων (v3): πίνακας kleisimata, κλείδωμα, απόκρυψη, ξεκλείδωμα, μηδενισμός.
  //     Bug που πιάνει: σπασμένο migration/SQL μόνο στο packaged exe, ξεχασμένη εντολή στο bridge.
  await call('add_yliko', { onoma: 'SMOKE-YLIKO', monada_metrisis: 'kg', nomiki_katigoria: 'ANFO' });
  const ylikoId = (await call('get_ylika')).result?.find(y => y.onoma === 'SMOKE-YLIKO')?.id;
  const kAdeia = (await call('add_adeia', { arithmos_adeias: 'SMOKE-KLEISIMO', imerominia_ekdosis: '2020-01-01', imerominia_lixis: '2020-12-31' })).result?.id;
  await call('set_adeia_katigoria', { adeia_id: kAdeia, nomiki_katigoria: 'ANFO', egekrimeni_posotita: 100 });
  const addK = (d) => call('add_kinisi', { imerominia: d, tipos: 'ΕΙΣΑΓΩΓΗ', yliko_id: ylikoId, posotita: 40, arithmos_parstatikos: 'SMOKE-P', adeia_id: kAdeia });
  check('add_kinisi (πριν το κλείσιμο)', !(await addK('2020-06-01')).error);
  const counterBefore = (await call('get_auxon_counter')).result;
  const cl = await call('close_period', { tipos: 'ADEIA', adeia_id: kAdeia, apo: '2020-01-01', eos: '2020-12-31', mideniko: true, simeiosi: 'smoke' });
  check('close_period (άδεια ληγμένη, με μηδενισμό)', !cl.error && cl.result?.id > 0);
  check('add_kinisi σε κλεισμένη περίοδο απορρίπτεται', !!(await addK('2020-07-01')).error);
  check('ο αύξων αριθμός δεν «καίγεται» από απορριφθείσα κίνηση', (await call('get_auxon_counter')).result === counterBefore);
  check('get_kiniseis κρύβει κλεισμένες κινήσεις', (await call('get_kiniseis', { adeia_id: kAdeia })).result?.length === 0);
  check('get_kiniseis include_closed τις επιστρέφει', (await call('get_kiniseis', { adeia_id: kAdeia, include_closed: true })).result?.length === 1);
  check('μηδενισμός: υπόλοιπο άδειας = 0', (await call('get_adeies_ypoloipa')).result?.find(r => r.adeia_id === kAdeia)?.ypoloipo === 0);
  check('κλεισμένη άδεια δεν διαγράφεται', !!(await call('delete_adeia', { id: kAdeia })).error);
  check('get_kleisimata περιέχει στιγμιότυπο υπολοίπων', !!(await call('get_kleisimata')).result?.[0]?.snapshot);
  check('reopen_period', !(await call('reopen_period', { id: cl.result?.id })).error);
  check('μετά το ξεκλείδωμα: υπόλοιπο 60 και κινήσεις ορατές',
    (await call('get_adeies_ypoloipa')).result?.find(r => r.adeia_id === kAdeia)?.ypoloipo === 60
    && (await call('get_kiniseis', { adeia_id: kAdeia })).result?.length === 1);
  check('set_auxon_counter', (await call('set_auxon_counter', { value: counterBefore + 5 })).result === counterBefore + 5);

  // 4. Κάθε μορφή εξαγωγής εγγράφου — bug: ModuleNotFoundError / NameError
  //    μόνο στο packaged exe, αόρατο σε dev mode ή σε static analysis.
  const exportChecks = [
    ['export_excel', 'x.xlsx'],
    ['export_docx', 'x.docx'],
    ['export_lista_agores', 'x.pdf'],
    ['export_deltio_drastiriotitas_excel', 'x-deltio.xlsx'],
    ['export_deltio_drastiriotitas_pdf', 'x-deltio.pdf'],
  ];
  for (const [cmd, fname] of exportChecks) {
    const out_path = join(outDir, fname);
    const r = await call(cmd, { out_path });
    const ok = !r.error && existsSync(out_path) && statSync(out_path).size > 0;
    check(`${cmd} παράγει έγκυρο αρχείο`, ok);
    if (r.error) console.log(`       error: ${r.error}`);
  }
} catch (e) {
  console.error('smoke-test-bridge: εξαίρεση:', e.message);
  failures.push(e.message);
} finally {
  proc.kill();
  rmSync(dataDir, { recursive: true, force: true });
  rmSync(outDir, { recursive: true, force: true });
}

if (failures.length > 0) {
  console.error(`\nsmoke-test-bridge: ${failures.length} αποτυχία/ες — το bridge.exe ΔΕΝ είναι έτοιμο για installer:`);
  for (const f of failures) console.error(`  - ${f}`);
  process.exit(1);
}
console.log('\nsmoke-test-bridge: όλοι οι έλεγχοι πέρασαν.');
