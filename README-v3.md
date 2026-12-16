# ExpVault — Πρόσθετα του branch `v3`

Αυτό το αρχείο περιγράφει **μόνο τις διαφορές** του `v3` πάνω από το `v2` (βλ. [README-v2.md](README-v2.md))
και τον κύριο [README.md](README.md). Δεν έχει κυκλοφορήσει ως GitHub release — ενεργή ανάπτυξη.

Δομή: `main` = η παλιά v1, παγωμένη (καμία αλλαγή)· `v2` = ExpVault+ (2.0.x), μόνο διορθώσεις ή απαραίτητες
προσθήκες, με ρητή εντολή· `v3` = προεπιλεγμένο branch, όλη η νέα ανάπτυξη (π.χ. κλείσιμο περιόδων/αδειών) και
αναβαθμίσεις εξαρτήσεων που δεν έχουν δοκιμαστεί ακόμα σε πραγματική εγκατάσταση.

---

## Νέο: βοήθεια σε ξεχωριστό παράθυρο + αντίγραφο άδειας (2026-11-30)

- **Βοήθεια:** το εικονίδιο ExpVault πάνω αριστερά (`#sidebar-logo-btn`) ανοίγει **ξεχωριστό παράθυρο** (`help.html` +
  `js/help.js`) με τον Οδηγό Χρήσης. Το IPC `get-user-guide` (`version-check.js`) ενώνει `ΟΔΗΓΟΣ_ΧΡΗΣΗΣ.md`,
  `ΟΔΗΓΟΣ_ΧΡΗΣΗΣ-v2.md` και `ΟΔΗΓΟΣ_ΧΡΗΣΗΣ-v3.md`· ο renderer markdown είναι αυτόνομος (escape πριν από κάθε markup).
  Το εικονίδιο **δεν** πηγαίνει πια στον Πίνακα Ελέγχου (παραμένει στο sidebar).
- **Αντίγραφο άδειας:** **ένα πολυσέλιδο PDF** ανά άδεια (≤ 30 MB, έλεγχος κατάληξης και `%PDF-`). Στη σελίδα Άδειες: **χρώμα κειμένου** στη γραμμή της
  λίστας (πράσινο σε ισχύ / κόκκινο ληγμένη — μόνο αν υπάρχουν αντίγραφο και ποσότητες· κλικ στη γραμμή ανοίγει την
  προεπισκόπηση, `get_adeies` → `plithos_posotiton`) και ενότητα **κάτω δεξιά στην κάρτα της λίστας** με
  Επισύναψη / Προεπισκόπηση / Αφαίρεση για την επιλεγμένη άδεια. Αντιγράφεται στο `<data>/adeies/adeia_<αριθμός άδειας>.pdf` (μετονομάζεται αυτόματα αν αλλάξει ο αριθμός)· η βάση
  κρατά μόνο το όνομα (`adeies.adeia_arxeio`, migration). Η προεπισκόπηση ανοίγει σε **ξεχωριστό παράθυρο** (viewer του Chromium).
- **Backup/restore** (`backup.py`, 2026-12-08): ο φάκελος `adeies` αντιγράφεται μόνο σε τοπικούς προορισμούς / NAS (όχι rclone), μόνο τα νέα/αλλαγμένα
  (μέγεθος + mtime), χωρίς διαγραφές· το παλιό μένει ως `<όνομα>__<timestamp>.pdf`. Το restore φέρνει όσα αναφέρει η βάση και λείπουν.
  Σε UNC ή αντιστοιχισμένο δίσκο γίνεται πρώτα δοκιμή σύνδεσης SMB (445, 4″), ώστε ένας NAS εκτός να μην κολλάει την εφαρμογή.

| Αρχείο | Ρόλος |
|---|---|
| `backend/adeia_files.py` | attach/get/remove του αντιγράφου (έλεγχος κατάληξης, μέγεθος, ατομική αντικατάσταση) |
| `backend/database.py` | migration `adeia_arxeio`, `get_adeia_exists`/`get_adeia_arxeio`/`set_adeia_arxeio` |
| `backend/bridge.py`, `main.js` | εντολές `attach_adeia_file`/`get_adeia_file`/`remove_adeia_file` (+ allowlist), `delete_adeia` σβήνει και το αρχείο |
| `main.js`, `preload.js` | IPC `open-adeia-file-dialog`, `open-adeia-preview`, `open-adeia-external`, `open-help-window` — η προεπισκόπηση δέχεται **μόνο** αρχεία μέσα στο `<data>/adeies` |
| `help.html`, `js/help.js`, `js/adeia-copy.js` | παράθυρο βοήθειας, renderer markdown, UI αντιγράφου |
| `backend/bridge.spec`, `scripts/smoke-test-bridge.mjs` | `hiddenimports` + έλεγχος attach/get/remove στο smoke-test του build |

## Νέο: κλείσιμο περιόδων / αδειών (2026-12-01)

Σφράγιση ενός κύκλου του βιβλίου με δυνατότητα ανάκτησης. **Μία βάση, τίποτα δεν σβήνεται.**

- **Πίνακας `kleisimata`** (`backend/database.py`): `tipos` (`ADEIA` | `ETOS`), `adeia_id`, εύρος `apo`–`eos`, `mideniko`, `simeiosi`,
  `snapshot_json` (υπόλοιπα πριν το κλείσιμο), `katastasi` (`ENERGO` | `ANAKTIMENO`). Το `kiniseis` **δεν** έχει νέα στήλη: μια κίνηση
  είναι κλειδωμένη όταν την καλύπτει ενεργό κλείσιμο (ίδιο `adeia_id` ή τύπος `ETOS`, και `imerominia` μέσα στο εύρος).
- **Απόλυτο κλείδωμα:** το `_assert_unlocked` / `_assert_rows_unlocked` / `_assert_adeia_unlocked` καλούνται σε `add/update/delete_kinisi`,
  `update_agora_ref`, `batch_update_parstatiko`, `assign_epistrofi_parstatiko`, `delete_kiniseis_by_parstatiko`,
  `delete_parstatiko_with_related`, `update_adeia`, `set_adeia_katigoria`, `delete_adeia_yliko`, `delete_adeia`. Το `add_kinisi` ελέγχει **πριν**
  το `next_auxon()` ώστε να μη «καίγεται» αριθμός. Διόρθωση = ξεκλείδωμα → διόρθωση → νέο κλείσιμο.
- **Απόκρυψη:** το `get_kiniseis` κρύβει από προεπιλογή τις κλεισμένες κινήσεις (`include_closed=True` για εκτυπώσεις και ελέγχους). Οι εξαγωγές
  (PDF/Excel/Word/λίστα αγορών/Δελτίο) τις περιλαμβάνουν πάντα.
- **Μηδενισμός λήξης** (μόνο `ADEIA` που έχει λήξει): χωρίς ΕΠΙΣΤΡΟΦΗ/ΕΞΑΓΩΓΗ, το **υπόλοιπο** εμφανίζεται 0 όσο το κλείσιμο είναι ενεργό (`_MIDENISMOS_SQL` στις 5 συναρτήσεις υπολοίπων)·
  η «χρησιμοποιημένη» ποσότητα μένει η πραγματική χρήση (το `get_adeia_ylika` επιστρέφει και `mideniko`)· το `adeia_ylika` δεν αλλάζει, άρα το ξεκλείδωμα τα επαναφέρει. Τα low-balance alerts εξαιρούν κλεισμένες άδειες.
- **Backup πριν το κλείσιμο** με ετικέτα `close-ΕΤΟΣ` (`backup.run_all_backups(reason=…)`)· αν υπάρχουν φάκελοι backup και αποτύχουν, δεν κλείνει τίποτα.
  Τα τοπικά αρχεία `_close-` εξαιρούνται από το κυλιόμενο όριο.
- **Αύξων αριθμός:** συνεχίζει· αλλάζει μόνο χειροκίνητα (`set_auxon_counter`, με επιβεβαίωση).
- **UI:** φόρμα άδειας (🔒 Κλείσιμο / 🔓 Ξεκλείδωμα, `js/adeies.js`), κάρτα «Κλεισίματα περιόδων» με κλείσιμο έτους και αύξοντα (`js/kleisimata.js`),
  προειδοποίηση για ληγμένες άδειες με υπόλοιπο στον Πίνακα Ελέγχου, επιλογέας «Κλεισμένη περίοδος» στις εκτυπώσεις (`js/export.js`).
- Νέες εντολές bridge (και στο `ALLOWED_PYTHON_COMMANDS`): `close_period`, `reopen_period`, `get_kleisimata`, `get_auxon_counter`, `set_auxon_counter`.
- **Έλεγχοι:** το `scripts/smoke-test-bridge.mjs` καλύπτει πλέον κλείσιμο/κλείδωμα/απόκρυψη/μηδενισμό/ξεκλείδωμα/αύξοντα.

## Στήσιμο σε δεύτερο υπολογιστή (dev)

1. Προαπαιτούμενα: Git, **Node 26 LTS**, **Python 3.15** (στο PATH).
2. `git clone https://github.com/papadcha/expvault.git` → `cd expvault` → `git checkout v3` (ή `git pull` αν υπάρχει ήδη clone). Τα fonts και το
   `assets/rclone/rclone.exe` είναι μέσα στο repo.
3. `python -m pip install -r requirements.txt` (όχι σκέτο `pip` — το PowerShell μπορεί να μην το βρίσκει) και `npm install`.
4. `npm start`. Αν δεν ανοίγει: `node node_modules/electron/install.js` και ξανά `npm start`.
5. **Δεδομένα:** το `backend/expvault.db` ΔΕΝ είναι στο git (`*.db`) — η εφαρμογή φτιάχνει κενή βάση. Η παραγωγική βάση
   (`%APPDATA%\expvaultplus\expvault.db`) δεν συγχρονίζεται και δεν πρέπει να ανεβαίνει σε GitHub· αν χρειάζεται στο σπίτι, αντιγραφή με USB σε **αντίγραφο**.
6. **Πλαστά δεδομένα για να δεις τα κλεισίματα:** `python scripts/seed-demo-closures.py` (στη ρίζα του repo) βάζει στη dev βάση 10 άδειες
   `ΔΟΚΙΜΗ-01…10` και 5 κλεισίματα (2 ξεκλείδωτα). Αρνείται να τρέξει στην παραγωγική βάση και δεν ξαναγράφει αν υπάρχουν ήδη.
7. Build installer (μόνο Windows): `.\build.ps1` → `dist\ExpVault+ Setup 3.0.1.exe` (δεν είναι στο git).

## Αναβάθμιση εξαρτήσεων (2026-11-30)

| Εξάρτηση | v2 | v3 |
|---|---|---|
| Electron | 43.7.7 | **45.5.0** |
| electron-builder | 26.15.3 | **26.18.0** |
| electron-updater | 6.8.9 | **6.8.11** |
| reportlab | 5.0.1 | **5.1.2** |
| pypdf | 6.19.0 | **7.2.0** |
| rclone (bundled `assets/rclone/rclone.exe`) | 1.75.1 | **1.76.0** (SHA-256 από το `SHA256SUMS` του rclone.org· η PGP υπογραφή δεν επαληθεύτηκε) |

Εργαλεία build που δοκιμάστηκαν:
- **Python 3.15.2** — το `build.ps1` και το smoke-test του `bridge.exe` πέρασαν (PyInstaller 6.22.3, pillow 13, lxml 6.2.1).
- **Node 26.13.1 (LTS)**.
- Το `build.ps1` χρησιμοποιεί ό,τι `python` βρει στο PATH — το Python που χτίζει το `bridge.exe` μπαίνει μέσα στον installer.

### Τι δεν έχει δοκιμαστεί ακόμα
- Το **pypdf 7** σε πραγματικό τιμολόγιο EpsilonNet (το smoke-test δεν περιλαμβάνει PDF import).
- Οπτικός έλεγχος των PDF εξαγωγής με το reportlab 5.1.2 (σε προηγούμενη έκδοση οι αριθμοί στις στήλες NONEL
  έσπαγαν σε 2 γραμμές· το smoke-test ελέγχει μόνο ότι το αρχείο είναι έγκυρο).
- Εγκατάσταση και χρήση του installer του `v3` σε πραγματικό υπολογιστή.

### Ιστορικό εκδόσεων (modal στο sidebar)
- Νέο αρχείο `VERSIONS-v3.md` με τις εκδόσεις 3.x. Το `version-check.js` (`get-version-history`) το διαβάζει πρώτο και
  προσθέτει από κάτω το `VERSIONS-v2.md` (ιστορικό 2.x, χωρίς την κεφαλίδα του). Το `VERSIONS-v3.md` προστέθηκε στο
  `build.files` του `package.json`.
- Οι εγκατεστημένες 2.0.x δεν αλλάζουν: διαβάζουν το δικό τους bundled `VERSIONS-v2.md`. Έτσι οι διορθώσεις 2.0.x και
  το v3 δεν συγκρούονται στο ίδιο αρχείο.
- Οι αναβαθμίσεις 2.0.x → 3.x προσφέρονται μέσω του `allowed-versions-v2.json` (branch `v2`)· το
  `latestRecommendedVersion` ορίζει ποιος βλέπει banner. Οι εκδόσεις πρέπει να είναι απλές `X.Y.Z` (η σύγκριση είναι
  αριθμητική — ένα `3.0.0-dev.1` θα έδινε NaN).

### Ροή εργασίας μεταξύ branches
- Οι διορθώσεις γίνονται στο `v2` και περνούν στο `v3` με `git merge v2` (όχι cherry-pick).
- Μετά από αλλαγή branch τρέξε `npm install` (το κάνει και το `build.ps1`). Αν δεν ανοίγει η dev με `npm start`,
  τρέξε `node node_modules/electron/install.js` για να κατέβει το σωστό Electron.
