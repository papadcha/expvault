# Σχεδιασμός — κοινό δημόσιο repo δημοσιεύσεων και private repos κώδικα

Κατάσταση: **ΣΧΕΔΙΟ, ΔΕΝ ΥΛΟΠΟΙΕΙΤΑΙ.** Απόφαση του χειριστή 2026-12-25: γίνεται **σε επόμενη μεγάλη έκδοση**, αφού ολοκληρωθούν οι τρέχουσες μεταβολές στα υπάρχοντα projects. Μέχρι τότε δεν αλλάζει τίποτα (ούτε URL, ούτε visibility).
Το έγγραφο δεν περιέχει μυστικά, διευθύνσεις NAS ή ονόματα λογαριασμών και δεν πρέπει ποτέ να τα περιέχει (τα repos είναι δημόσια).

## 1. Στόχος

Τα repos **κώδικα** να μπορούν να γίνουν **private**, χωρίς να χαθούν οι ενημερώσεις και οι ανακοινώσεις («γνωστό πρόβλημα, χρησιμοποίησε την τάδε έκδοση») των εγκατεστημένων εφαρμογών. Τα δεδομένα δημοσίευσης (ποιες εκδόσεις επιτρέπονται, installers) ζουν σε **ένα μικρό δημόσιο repo**, κοινό για όλα τα projects.

## 2. Σημερινή κατάσταση (2026-12-25)

| Project | Repo κώδικα | Τι τραβά από το GitHub χωρίς token |
|---|---|---|
| ExpVault / ExpVault+ | public | `version-check.js`: `raw.githubusercontent.com/<repo>/main/allowed-versions.json` και `/v2/allowed-versions-v2.json`· `main.js`: `api.github.com/repos/<repo>/releases/latest`· `electron-updater` μέσω `package.json` → `build.publish` (μόνο εγκαταστάσεις 1.x πριν το 1.2.0). Αναφορές προβλημάτων με token μόνο-Issues (`github-token.json`, gitignored). |
| lab-galatista | public | `modules/update-check.js`: `raw.githubusercontent.com/<repo>/master/allowed-versions-v2.json` + σύνδεσμος στη σελίδα Release. Κανένα `electron-updater` (`--publish never`). Αναφορές προβλημάτων με token (`modules/problem-report.js`). |
| InvoiceBook | public | Από την **0.2.0**: `electron-updater` (`main.js` `setupAutoUpdater()`, έλεγχος ανά 4 ώρες) με `package.json` → `build.publish` στα GitHub Releases του δημόσιου repo. (Το τοπικό αντίγραφο παλιότερου checkout δεν το έδειχνε — να ελέγχεται πάντα το `origin`.) |
| intake-tool, report-tool, aimusix | private | Δεν συμμετέχουν. |

Σε private repo τα παραπάνω δίνουν 404 → οι εφαρμογές δεν βλέπουν ενημερώσεις ούτε ανακοινώσεις, χωρίς κανένα μήνυμα σφάλματος.

## 3. Προτεινόμενη αρχιτεκτονική

**Νέο δημόσιο repo** (όνομα προς απόφαση, π.χ. `releases`) που περιέχει **μόνο**:
- `allowed-versions/<project>.json` και `allowed-versions/<project>-v2.json` ανά project (ίδιο σχήμα με τα σημερινά αρχεία).
- GitHub **Releases** με τα installers και, όπου χρειάζεται, το `latest.yml` του `electron-updater`. Tags με πρόθεμα ανά project (π.χ. `expvaultplus-v3.0.0`, `lab-galatista-v2.4.0`) ώστε να μη μπλέκονται.
- Προαιρετικά: προορισμός για τις αναφορές προβλημάτων (Issues), ώστε το token μόνο-Issues να δείχνει σε δημόσιο repo.
- **Κανένας κώδικας, κανένα μυστικό.**

**Repos κώδικα** → private μετά τη μετάβαση. Οι δημοσιεύσεις (Releases, `allowed-versions`) πάνε στο νέο repo και όχι στο repo κώδικα.

## 4. Αλλαγές ανά project

**ExpVault (`v3`)**
- `version-check.js`: σταθερά `REPO` → νέο repo· νέα διαδρομή `allowed-versions/expvault*.json` (και για τα δύο αρχεία, branch `main` του νέου repo).
- `main.js` `checkForUpdatesManually()`: νέο URL Releases· φιλτράρισμα tags ανά project.
- `package.json` → `build.publish`: `owner`/`repo` του νέου repo.
- Αναφορά προβλημάτων: να αποφασιστεί προορισμός (§6).
- Docs: `RELEASE-CHECKLIST-v3.md` — οι δημοσιεύσεις γίνονται στο νέο repo· ενημέρωση `CLAUDE.md` (ενότητα Auto-update, Branch structure).
- Το `main` (1.x) και το `v2` (2.0.x) **δεν αλλάζουν** (παγωμένο / μόνο διορθώσεις με ρητή εντολή)· βλ. §5.

**lab-galatista**
- `modules/update-check.js`: URL → νέο repo, `allowed-versions/lab-galatista-v2.json`· σύνδεσμος Release → νέο repo.
- `modules/problem-report.js`: ανάλογα με την απόφαση του §6.
- Docs: `VERSIONS.md`/`CHANGELOG-v2.md`, οδηγίες release.
- Προσοχή: υπάρχει και branch `v1-maintenance`· οι 1.x εγκαταστάσεις έχουν το παλιό URL.

**InvoiceBook**
- `package.json` → `build.publish`: `owner`/`repo` του νέου repo δημοσιεύσεων (το `electron-updater` ψάχνει εκεί `latest.yml` και installer).
- Ίδια μεταβατική έκδοση με τα άλλα (§5): οι εγκατεστημένες 0.2.x έχουν το παλιό repo μέσα στο .exe.
- Δεν έχει δικό του `allowed-versions`· δεν χρειάζεται αλλαγή στον έλεγχο εκδόσεων.

## 5. Μετάβαση (η παγίδα: το URL είναι μέσα στο .exe)

Οι ήδη εγκατεστημένες εφαρμογές έχουν το **παλιό** URL μέσα στο εκτελέσιμο. Σειρά:

1. **Δημιουργία** του νέου δημόσιου repo και αντιγραφή των σημερινών `allowed-versions*.json`.
2. **Μεταβατική έκδοση** κάθε project που ψάχνει το **νέο** repo· τη δημοσιεύεις και από τα δύο μέρη: στο **παλιό** repo (που μένει **public**) ώστε οι παλιές εγκαταστάσεις να τη βρουν, και στο νέο.
3. **Αναμονή** μέχρι να την πάρουν όλοι οι υπολογιστές (έλεγχος εγκατεστημένης έκδοσης σε κάθε έναν).
4. Μόνο τότε το repo κώδικα γίνεται **private**· το νέο repo γίνεται η μοναδική πηγή.
5. Το `v3` του ExpVault είναι φυσική «μεταβατική έκδοση» για τα 2.0.x → 3.x· το lab-galatista χρειάζεται δική του.

Εγκαταστάσεις που **δεν μπορούν** να μάθουν το νέο URL: ExpVault 1.x (`main`, παγωμένο, με `electron-updater`) και ό,τι παλιότερο στο lab-galatista. Πριν το private: να επιβεβαιωθεί ότι δεν υπάρχουν ή να ενημερωθούν χειροκίνητα. Αλλιώς σταματούν σιωπηλά να ενημερώνονται.

## 6. Ανοιχτές αποφάσεις

- [ ] Όνομα του νέου repo.
- [ ] Πού πηγαίνουν οι αναφορές προβλημάτων (Issues) όταν το repo κώδικα γίνει private — νέο repo ή ξεχωριστό; Το token μόνο-Issues πρέπει να αλλάξει (νέο scope, rotation, νέο release).
- [ ] Αν τα installers μένουν σε Releases του νέου repo ή αλλού.
- [ ] Αν κρατιέται αντίγραφο των `allowed-versions*.json` και στο παλιό repo μετά τη μετάβαση (για όσους δεν ενημερώθηκαν).
- [ ] Πόσες εγκαταστάσεις υπάρχουν εκτός των υπολογιστών του χειριστή (καθορίζει αν χρειάζεται όλη η διαδικασία ή αρκεί χειροκίνητη ενημέρωση).

## 7. Κανόνες

- Δεν γράφονται στα repos διευθύνσεις NAS, ονόματα λογαριασμών ή κωδικοί· ισχύει και για το νέο repo.
- Η αλλαγή visibility και η δημιουργία repo γίνονται από τον χειριστή· ο Claude δεν τα κάνει.
- **Σε κάθε αλλαγή έκδοσης** (νέα έκδοση, αλλαγή `allowed-versions`, ανάκληση/προ-έκδοση) ελέγχονται και **τα υπόλοιπα συμμετέχοντα εργαλεία (ExpVault, lab-galatista, InvoiceBook) και οι εκδόσεις τους**:
  - η τρέχουσα δημοσιευμένη έκδοση και η εγκατεστημένη κάθε project (ώστε να μη μείνει υπολογιστής πίσω πριν από αλλαγή URL ή visibility)·
  - ότι τα `allowed-versions/<project>*.json` του repo δημοσιεύσεων αντιστοιχούν στα Releases που υπάρχουν πραγματικά (όνομα αρχείου, tag, `latest.yml`)·
  - τα κοινά αντίγραφα κώδικα (`lease.py`, `presence.py`, `dbsync.py` ανάμεσα σε ExpVault και InvoiceBook) να μένουν συγχρονισμένα, και τυχόν αλλαγή να περνά και στο άλλο repo·
  - οι **εξαρτήσεις** κάθε project (Electron, `electron-builder`, `electron-updater`, rclone, Python/PyInstaller και οι βιβλιοθήκες του bridge όπως reportlab/pypdf): να καταγράφονται οι εκδόσεις σε όλα τα projects και να ελέγχεται ότι δεν αποκλίνουν χωρίς λόγο· ιδιαίτερα ό,τι επηρεάζει τη δημοσίευση/ενημέρωση (`electron-updater`, `electron-builder`, μορφή `latest.yml`) και ό,τι είναι κοινός κώδικας (rclone για heartbeat/lease, Python του `bridge.exe`)·
  - όσο υπάρχει η μετάβαση (§5), ότι δημοσιεύεται και στα δύο repos.
  Το βήμα αυτό να μπει και στο `RELEASE-CHECKLIST-v3.md` όταν υλοποιηθεί το σχέδιο.
- Το έγγραφο ενημερώνεται εδώ (ExpVault `v3`) και ανακοινώνεται με σύντομη ενότητα στα TODO των άλλων δύο repos.
