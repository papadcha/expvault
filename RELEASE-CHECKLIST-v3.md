ΒΙΒΛΙΟ ΕΚΡΗΚΤΙΚΩΝ ΥΛΩΝ (EXPVAULT) — CHECKLIST ΓΙΑ ΚΥΚΛΟΦΟΡΙΑ ΤΟΥ v3
================================================================
Ενημερώθηκε: 2026-11-30 (αντικαθιστά το παλιό «merge v2 → main», που δεν ισχύει πια).

Πολιτική branches (βλ. CLAUDE.md): `main` = ExpVault 1.x **παγωμένο** · `v2` = ExpVault+ 2.0.x, μόνο
διορθώσεις ή απαραίτητες προσθήκες, με ρητή εντολή · `v3` = όλη η νέα ανάπτυξη. Το `RELEASE-CHECKLIST.md` είναι του παλιού v1 (main) και **δεν
εφαρμόζεται πια**.

## Τι είναι η «κυκλοφορία του v3»

**Δεν είναι merge στο `main`.** Το `v3` είναι η συνέχεια της ίδιας εφαρμογής ExpVault+ (`package.json` name
`expvaultplus`, appId `gr.latomeio.expvaultplus`) — οι εγκατεστημένες 2.0.x ενημερώνονται επιτόπου. Οι εγκατεστημένες
εφαρμογές έχουν **σκληρά κωδικοποιημένα** (στον κώδικα που ήδη τρέχει) τα εξής, άρα δεν αλλάζουν από εμάς:

| Τι διαβάζει η εγκατεστημένη 2.0.x | Πού |
|---|---|
| Manifest ενημερώσεων | `raw.githubusercontent.com/papadcha/expvault/v2/allowed-versions-v2.json` (branch **v2**) |
| Ιστορικό εκδόσεων στο modal | bundled αρχείο της **ίδιας της έκδοσης**: οι 2.0.x διαβάζουν `VERSIONS-v2.md`, οι 3.x `VERSIONS-v3.md` και από κάτω `VERSIONS-v2.md` (βλ. Α.5) |
| Μηχανισμός ενημέρωσης | `checkForUpdatesV2()` — **όχι** electron-updater, άρα δεν υπάρχει κίνδυνος αυτόματης εγκατάστασης |

Συνέπεια: **ακόμα και το release του v3 ανακοινώνεται μέσω του `allowed-versions-v2.json` στο branch `v2`.**
Το release (tag, installer) φτιάχνεται από το `v3`, το manifest ενημερώνεται στο `v2`.

## Α. Πριν το build

1. `git fetch --tags` και `git merge v2` στο `v3` — το `git log v3..v2 --oneline` πρέπει να είναι **κενό** (κάθε
   διόρθωση του v2 υπάρχει στο v3). Ποτέ merge `v3` → `v2`.
2. **Έλεγχος αλλαγής schema** (αποφασίζει το `safeDowngradeFloor`, βλ. Ε.2):
   ```
   git diff expvaultplus-v2.0.7 HEAD -- backend/database.py | grep -E "^\+.*(ALTER TABLE|CREATE TABLE)"
   ```
   (αντί για `expvaultplus-v2.0.7` βάλε το tag της τελευταίας δημοσιευμένης έκδοσης). Το κλείσιμο περιόδων/αδειών
   προσθέτει πίνακες → αναμένεται αλλαγή.
3. **Αριθμός έκδοσης** — απόφαση χειριστή: το `package.json` είναι ήδη `3.0.1` (2026-12-01). Μην
   ξαναχρησιμοποιήσεις υπάρχον αριθμό. Bump: `npm version X.Y.Z --no-git-tag-version` (ενημερώνει και
   `package-lock.json`).
4. **Εκκρεμότητες δοκιμών** από το `TODO-v3.md` να είναι κλειστές ή ρητά αποδεκτές:
   - pypdf 7.x σε **πραγματικό τιμολόγιο EpsilonNet** (το smoke-test δεν καλύπτει PDF import)
   - οπτικός έλεγχος PDF εξαγωγής (reportlab 5.1.x — στήλες NONEL, αριθμοί που σπάνε σε 2 γραμμές)
   - ο installer του v3 σε πραγματική εγκατάσταση **επάνω σε 2.0.x** (βλ. ΣΤ)
5. `VERSIONS-v3.md` (για εκδόσεις 3.x): νέα εγγραφή στην **κορυφή**, μορφή `vX.Y.Z — YYYY-MM-DD [pre-release]` +
   γραμμή 5+ παυλών, και ενημέρωση «Τελευταία ενημέρωση». Η εφαρμογή 3.x δείχνει πρώτα το `VERSIONS-v3.md` και μετά το
   `VERSIONS-v2.md` (ιστορικό 2.x, παραλείπεται η κεφαλίδα του). Τα δύο αρχεία είναι ξεχωριστά, άρα οι εγγραφές των
   διορθώσεων 2.0.x (`VERSIONS-v2.md`, branch `v2`) δεν συγκρούονται με του v3. Οι ήδη εγκατεστημένες 2.0.x δεν
   επηρεάζονται — δείχνουν πάντα το δικό τους bundled `VERSIONS-v2.md`. Για διόρθωση 2.0.x η εγγραφή μπαίνει στο
   `VERSIONS-v2.md` του `v2`.
6. Docs: `README-v3.md`/`TODO-v3.md`/`VERSIONS-v3.md`/`ΟΔΗΓΟΣ_ΧΡΗΣΗΣ-v2.md`/`DONE-v2.md` ενημερωμένα με ό,τι άλλαξε. Τα βασικά αρχεία
   (`README.md`, `ΟΔΗΓΟΣ_ΧΡΗΣΗΣ.md`, `VERSIONS.md`, `DONE.md`, `TODO.md`) **δεν** αγγίζονται — αντιστοιχούν στο
   παγωμένο `main`. Μόνη εξαίρεση ο σύνδεσμος Download του `README.md` (βλ. Ε.6).

## Β. Build

Με Python 3.15 και Node 26 LTS:
```powershell
.\build.ps1
```
- Αν το PowerShell δεν βρίσκει το `pip` (γνωστό, βλ. `TODO-v3.md`): `function pip { python -m pip @args }` πριν το
  `.\build.ps1`, ή βάλε πρώτο στο PATH ένα venv με το σωστό Python.
- Το build τρέχει το smoke-test του `bridge.exe` και **σταματά** αν αποτύχει.
- Μετά από αλλαγή branch: `npm install` (το κάνει και το `build.ps1`)· αν δεν ανοίγει η dev με `npm start`,
  `node node_modules/electron/install.js`.
- Ο installer **δεν είναι ψηφιακά υπογεγραμμένος** (`Get-AuthenticodeSignature` → `NotSigned`)· οι σημειώσεις του
  release πρέπει να το λένε (SmartScreen).

## Γ. Έλεγχος του installer πριν δημοσιευτεί

1. Όνομα αρχείου: το build βγάζει `dist\ExpVault+ Setup X.Y.Z.exe` (με κενά). Αντίγραψέ το ως
   `expvaultplus-setup-X.Y.Z.exe` — αυτό ανεβαίνει και αυτό μπαίνει στο `downloadUrl`.
2. Το SHA-512 του αρχείου πρέπει να ταιριάζει με το `dist\latest.yml`.
3. **Πριν ανοίξεις την εγκατεστημένη εφαρμογή με πραγματική βάση: κάνε αντίγραφο του `%APPDATA%\expvaultplus\`.**
   Το `run-expvault installed` δουλεύει στην **πραγματική** βάση.

## Δ. Δημοσίευση release (από το `v3`)

```bash
gh release create expvaultplus-vX.Y.Z "<φάκελος>/expvaultplus-setup-X.Y.Z.exe" \
  --target v3 --prerelease \
  --title "ExpVault+ vX.Y.Z (δοκιμαστικό, παράλληλο build)" --notes-file <notes.md>
```
- `--target v3` (όχι `v2`) — το tag πρέπει να δείχνει στον κώδικα που χτίστηκε. Πρώτα push του `v3`.
- **Πάντα `--prerelease`**: κρατά το «Latest» του GitHub στο v1.2.0 και δεν αγγίζει εγκαταστάσεις 1.1.x με
  παλιό electron-updater. Η αλλαγή σε κανονικό release είναι ξεχωριστή απόφαση (βλ. Η).
- Asset: **μόνο** το `.exe` (όπως τα προηγούμενα· δεν ανεβαίνει `latest.yml`, αφού δεν χρησιμοποιείται electron-updater).
- Επαλήθευση: `gh release view expvaultplus-vX.Y.Z --json isPrerelease,assets`, κατέβασμα του URL → HTTP 200,
  ίδιο μέγεθος και SHA-512 με το `latest.yml`.

## Ε. Manifest — `allowed-versions-v2.json` **στο branch `v2`**

Αυτό είναι το βήμα που κάνει την έκδοση να φανεί στους χρήστες. Γίνεται σε checkout του **`v2`** (όχι `v3`):
1. Πρόσθεσε εγγραφή στο τέλος του `versions[]`: `version`, `date`, `downloadUrl`
   (`https://github.com/papadcha/expvault/releases/download/expvaultplus-vX.Y.Z/expvaultplus-setup-X.Y.Z.exe`),
   `notes` (μία πρόταση).
2. **Αν το Α.2 βρήκε αλλαγή schema**: ο παλιός κώδικας δεν είναι επαληθευμένος με τη νέα βάση. Αντικατέστησε το
   `versions[]` ώστε να έχει **μόνο** τη νέα έκδοση, όρισε `safeDowngradeFloor` σε αυτήν και γράψε στο `notice` τι
   άλλαξε και γιατί δεν προτείνεται επιστροφή. **Αν όχι**: κράτα όλα τα προηγούμενα entries και μην αγγίξεις το floor.
3. Όρισε `latestRecommendedVersion` στη νέα έκδοση (εκτός αν είναι δοκιμαστική — τότε άφησέ το στην τελευταία σταθερή).
4. Commit + push στο `v2`. Το αρχείο δεν είναι bundled — διαβάζεται ζωντανά από το raw.githubusercontent.com, οπότε
   το push αρκεί (έλεγξε με `curl` ότι επιστρέφει τη νέα τιμή).
5. Γύρνα στο `v3` και κάνε `git merge v2` (να μην απομακρυνθούν τα δύο branches).
6. **Σύνδεσμος Download στο `README.md` του `v3`** (προεπιλεγμένο branch, η αρχική σελίδα του repo): άλλαξε την έκδοση
   στο κείμενο και στα δύο URL (installer και «Τι νέο», tag `expvaultplus-vX.Y.Z`). Commit + push στο `v3`. Ισχύει για
   κάθε release, και από `v2` και από `v3`. Αν η έκδοση είναι δοκιμαστική και το `latestRecommendedVersion` έμεινε
   στην προηγούμενη (Ε.3), ο σύνδεσμος μένει κι αυτός στην προηγούμενη.

## ΣΤ. Επαλήθευση σε πραγματική εγκατάσταση

- Από 2.0.x: εμφανίζεται το banner νέας έκδοσης και η εγκατάσταση πάνω στην υπάρχουσα δουλεύει (δεδομένα
  `%APPDATA%\expvaultplus` ανέγγιχτα, νέα migrations εφαρμόζονται).
- Το modal «Ιστορικό Εκδόσεων» δείχνει τη νέα εγγραφή και το σωστό «τρέχουσα έκδοση».
- Backup στην έξοδο (με και χωρίς το checkbox), PDF import, εξαγωγές PDF/Excel/Word.

## Ζ. Αν η έκδοση αποδειχτεί προβληματική

Επειδή η γραμμή ExpVault+ **δεν** έχει electron-updater, αρκεί το manifest (διαφορετικά από το v1):
1. Στο `allowed-versions-v2.json` (branch `v2`): `notice` με σύντομη περιγραφή, `latestRecommendedVersion` στην
   τελευταία καλή έκδοση, και η προβληματική εκτός `versions[]` (εμφανίζεται κόκκινη «δεν συνιστάται downgrade»).
2. Commit + push στο `v2`. Οι χρήστες βλέπουν το rollback banner στην επόμενη εκκίνηση (~4s μετά το άνοιγμα, μόνο
   σε packaged build).
3. Αν η νέα έκδοση άλλαξε το schema, το downgrade μπορεί να μην είναι ασφαλές — πρώτα αντίγραφο της βάσης.

## Η. Ό,τι δεν γίνεται σε αυτή τη διαδικασία (ξεχωριστές αποφάσεις)

- Σήμανση ως **κανονικό release / «Latest»** στο GitHub — επηρεάζει εγκαταστάσεις 1.1.x με παλιό electron-updater·
  δεν υπάρχει καταγραφή για το πόσες είναι.
- Μετονομασία της γραμμής σε «ExpVault» (αντικατάσταση της 1.x) ή αλλαγή τίτλων «δοκιμαστικό, παράλληλο build».
- Οποιαδήποτε αλλαγή στο `main` — είναι παγωμένο.

## Ρουτίνα για διορθώσεις 2.0.x (branch `v2`)

Ίδια βήματα Β–ΣΤ, με `--target v2`, bump `2.0.N`, εγγραφή στο `VERSIONS-v2.md` και `allowed-versions-v2.json` στο
`v2`, και μετά `git merge v2` στο `v3`. Το Α.2 (schema) συνήθως δεν χρειάζεται — οι διορθώσεις δεν αλλάζουν βάση.
