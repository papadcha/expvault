# ExpVault — Πρόσθετα του branch `v3`

Αυτό το αρχείο περιγράφει **μόνο τις διαφορές** του `v3` πάνω από το `v2` (βλ. [README-v2.md](README-v2.md))
και τον κύριο [README.md](README.md). Δεν έχει κυκλοφορήσει ως GitHub release — ενεργή ανάπτυξη.

Δομή: `main` = σταθερή γραμμή (μόνο διορθώσεις/αναβαθμίσεις εξαρτήσεων)· `v2` = διορθώσεις και μικρές
βελτιώσεις της ExpVault+ (2.0.x)· `v3` = μεγάλες αλλαγές (π.χ. κλείσιμο περιόδων/αδειών) και αναβαθμίσεις
εξαρτήσεων που δεν έχουν δοκιμαστεί ακόμα σε πραγματική εγκατάσταση.

---

## Νέο: βοήθεια σε ξεχωριστό παράθυρο + αντίγραφο άδειας (2026-11-30)

- **Βοήθεια:** το εικονίδιο ExpVault πάνω αριστερά (`#sidebar-logo-btn`) ανοίγει **ξεχωριστό παράθυρο** (`help.html` +
  `js/help.js`) με τον Οδηγό Χρήσης. Το IPC `get-user-guide` (`version-check.js`) ενώνει `ΟΔΗΓΟΣ_ΧΡΗΣΗΣ.md`,
  `ΟΔΗΓΟΣ_ΧΡΗΣΗΣ-v2.md` και `ΟΔΗΓΟΣ_ΧΡΗΣΗΣ-v3.md`· ο renderer markdown είναι αυτόνομος (escape πριν από κάθε markup).
  Το εικονίδιο **δεν** πηγαίνει πια στον Πίνακα Ελέγχου (παραμένει στο sidebar).
- **Αντίγραφο άδειας:** **ένα πολυσέλιδο PDF** ανά άδεια (≤ 30 MB, έλεγχος κατάληξης και `%PDF-`). Στη σελίδα Άδειες: **χρώμα κειμένου** στη γραμμή της
  λίστας (πράσινο σε ισχύ / κόκκινο ληγμένη — μόνο αν υπάρχουν αντίγραφο και ποσότητες· κλικ στη γραμμή ανοίγει την
  προεπισκόπηση, `get_adeies` → `plithos_posotiton`) και ενότητα **κάτω δεξιά στην κάρτα της λίστας** με
  Επισύναψη / Προεπισκόπηση / Αφαίρεση για την επιλεγμένη άδεια. Αντιγράφεται στο `<data>/adeies/adeia_<id>.pdf`· η βάση
  κρατά μόνο το όνομα (`adeies.adeia_arxeio`, migration). Η προεπισκόπηση ανοίγει σε **ξεχωριστό παράθυρο** (viewer του Chromium).
- **Δεν περιλαμβάνεται στο backup** (το `backup.py` αντιγράφει μόνο τη βάση) — βλ. `TODO-v3.md`.

| Αρχείο | Ρόλος |
|---|---|
| `backend/adeia_files.py` | attach/get/remove του αντιγράφου (έλεγχος κατάληξης, μέγεθος, ατομική αντικατάσταση) |
| `backend/database.py` | migration `adeia_arxeio`, `get_adeia_exists`/`get_adeia_arxeio`/`set_adeia_arxeio` |
| `backend/bridge.py`, `main.js` | εντολές `attach_adeia_file`/`get_adeia_file`/`remove_adeia_file` (+ allowlist), `delete_adeia` σβήνει και το αρχείο |
| `main.js`, `preload.js` | IPC `open-adeia-file-dialog`, `open-adeia-preview`, `open-adeia-external`, `open-help-window` — η προεπισκόπηση δέχεται **μόνο** αρχεία μέσα στο `<data>/adeies` |
| `help.html`, `js/help.js`, `js/adeia-copy.js` | παράθυρο βοήθειας, renderer markdown, UI αντιγράφου |
| `backend/bridge.spec`, `scripts/smoke-test-bridge.mjs` | `hiddenimports` + έλεγχος attach/get/remove στο smoke-test του build |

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
