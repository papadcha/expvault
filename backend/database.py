import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime

def _clean_parst(s):
    """Κανονικοποίηση αρ. παραστατικού: αφαίρεση παύλας, π.χ. 'ΔΙΧΝ-19586' → 'ΔΙΧΝ 19586'."""
    if not s:
        return s
    return re.sub(r'\s*[-–]\s*', ' ', s).strip()

NOMIKES_KATIGORIES = [
    'Πυρίτιδα & Δυναμιτίδα', 'ANFO', 'Slurries', 'Γαλακτώματα',
    'Ζελατοδυναμίτιδα', 'Καψύλλια κοινά', 'Καψύλλια NONEL', 'Καψύλλια ηλεκτρικά',
    'Θρυαλλίδα κοινή', 'Θρυαλλίδα ακαριαία', 'Επιβραδυντές', 'Λοιπά εκρηκτικά',
]

MONADES_NOMIKON_KATIGORION = {
    'Πυρίτιδα & Δυναμιτίδα': 'kg',
    'ANFO':                   'kg',
    'Slurries':               'kg',
    'Γαλακτώματα':           'kg',
    'Ζελατοδυναμίτιδα':       'kg',
    'Καψύλλια κοινά':        'τεμ',
    'Καψύλλια NONEL':        'τεμ',
    'Καψύλλια ηλεκτρικά':    'τεμ',
    'Θρυαλλίδα κοινή':       'm',
    'Θρυαλλίδα ακαριαία':    'm',
    'Επιβραδυντές':          'τεμ',
    'Λοιπά εκρηκτικά':        'kg',
}

def classify_nomiki_katigoria(onoma):
    """Νόμιμη κατηγορία εκρηκτικού βάσει περιγραφής (βλ. κατηγοριες_εκρηκτικων.txt).
    ΗΛΕΚΤΡ ελέγχεται πρώτο γιατί 'ΗΛΕΚΤΡΙΚΟΙ ΠΥΡΟΚΡΟΤΗΤΕΣ' περιέχει και ΠΥΡΟΚΡ."""
    if not onoma:
        return None
    o = onoma.upper()
    if 'ΣΑΚΟΥΛ' in o or 'ΠΕΝΣ' in o or 'CRIMPER' in o:
        return None
    if 'SLURR' in o:
        return 'Slurries'
    if 'EM-EX' in o or 'EMEX' in o or 'ΓΑΛΑΚΤΩΜ' in o:
        return 'Γαλακτώματα'
    if 'POLADYN' in o or 'ΖΕΛΑΤ' in o:
        return 'Ζελατοδυναμίτιδα'
    if 'AN-FO' in o or 'ANFO' in o or 'ΠΕΤΡΑΜΜΩΝ' in o:
        return 'ANFO'
    if 'ΠΥΡΙΤ' in o or 'ΔΥΝΑΜΙΤ' in o:
        return 'Πυρίτιδα & Δυναμιτίδα'
    if 'ΕΠΙΒΡΑΔΥΝΤ' in o or 'ΕΠΙΒΡΑΔΥΝΣ' in o:
        return 'Επιβραδυντές'
    if 'ΗΛΕΚΤΡ' in o:
        return 'Καψύλλια ηλεκτρικά'
    if 'NONEL' in o:
        return 'Καψύλλια NONEL'
    if 'ΚΟΙΝΟΙ' in o or 'ΠΥΡΟΚΡ' in o:
        return 'Καψύλλια κοινά'
    if 'ΑΚΑΡ' in o:
        return 'Θρυαλλίδα ακαριαία'
    if 'ΒΡΑΔΥΚ' in o:
        return 'Θρυαλλίδα κοινή'
    return 'Λοιπά εκρηκτικά'

DB_NAME = 'expvault.db'

@contextmanager
def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    with get_db() as conn:
        # Pre-flight migration: adeia_ylika παλιό σχήμα (yliko_id) → διαγράφεται και
        # ξαναδημιουργείται παρακάτω με nomiki_katigoria. Πρέπει να τρέξει πριν το CREATE TABLE.
        # Οι παλιές εγκεκριμένες ποσότητες σώζονται πρώτα (αθροιστικά ανά νόμιμη κατηγορία,
        # μέσω classify_nomiki_katigoria στο όνομα του υλικού) και ξαναγράφονται μετά το
        # CREATE TABLE παρακάτω — αλλιώς χάνονται οριστικά σε κάθε upgrade/restore παλιάς βάσης.
        migrated_adeia_ylika = []
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(adeia_ylika)").fetchall()]
            if cols and 'yliko_id' in cols:
                old_rows = conn.execute("""
                    SELECT ay.adeia_id, y.onoma, ay.egekrimeni_posotita
                    FROM adeia_ylika ay JOIN ylika y ON ay.yliko_id = y.id
                """).fetchall()
                aggregated = {}
                for adeia_id, onoma, posotita in old_rows:
                    kat = classify_nomiki_katigoria(onoma)
                    if kat is None:
                        continue  # αξεσουάρ (σακούλες/πένσες/crimpers) δεν έχουν νόμιμη κατηγορία/ποσόστωση
                    key = (adeia_id, kat)
                    aggregated[key] = aggregated.get(key, 0.0) + posotita
                migrated_adeia_ylika = [(adeia_id, kat, posot) for (adeia_id, kat), posot in aggregated.items()]
                conn.execute("DROP TABLE adeia_ylika")
        except Exception:
            pass

        # Βασικό σχήμα (πλήρες, με όλες τις στήλες που έχουν προστεθεί μέχρι σήμερα).
        # Πρέπει να τρέξει ΠΡΙΝ τα υπόλοιπα migrations, ώστε PRAGMA table_info να βρίσκει πάντα
        # τους πίνακες σε νέες εγκαταστάσεις (αλλιώς τα ALTER TABLE παρακάτω αποτυγχάνουν σιωπηλά).
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS ylika (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                onoma TEXT NOT NULL,
                diatomi_mm INTEGER,
                monada_metrisis TEXT NOT NULL,
                paratirishis TEXT,
                kategoria TEXT,
                export_group TEXT,
                nomiki_katigoria TEXT,
                UNIQUE(onoma, diatomi_mm)
            );

            CREATE TABLE IF NOT EXISTS promitheftes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                onoma TEXT NOT NULL UNIQUE,
                syntomografia TEXT
            );

            CREATE TABLE IF NOT EXISTS adeies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                arithmos_adeias TEXT NOT NULL UNIQUE,
                perigrafi TEXT,
                syntomografia_ekdousas TEXT,
                imerominia_ekdosis TEXT,
                imerominia_lixis TEXT
            );

            CREATE TABLE IF NOT EXISTS kiniseis (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                auxon_arithmos INTEGER NOT NULL,
                imerominia TEXT NOT NULL,
                tipos TEXT NOT NULL CHECK(tipos IN ('ΕΙΣΑΓΩΓΗ','ΚΑΤΑΝΑΛΩΣΗ','ΕΠΙΣΤΡΟΦΗ','ΕΞΑΓΩΓΗ')),
                yliko_id INTEGER NOT NULL REFERENCES ylika(id),
                posotita REAL NOT NULL CHECK(posotita > 0),
                arithmos_parstatikos TEXT,
                adeia_id INTEGER REFERENCES adeies(id),
                promitheftis_id INTEGER REFERENCES promitheftes(id),
                paratirishis TEXT,
                ypografi TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                agora_ref TEXT
            );

            CREATE TABLE IF NOT EXISTS auxon_counter (
                id INTEGER PRIMARY KEY CHECK(id=1),
                next_val INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS ypologismos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                parstatiko_agoras TEXT NOT NULL,
                imerominia_agoras TEXT NOT NULL,
                senario INTEGER NOT NULL CHECK(senario IN (1,2)),
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS ypologismos_grammes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ypologismos_id INTEGER NOT NULL REFERENCES ypologismos(id) ON DELETE CASCADE,
                yliko_id INTEGER NOT NULL REFERENCES ylika(id),
                posotita_agoras REAL NOT NULL DEFAULT 0,
                posotita_katanalosis REAL NOT NULL DEFAULT 0,
                posotita_epistrofis REAL NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS adeia_ylika (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                adeia_id INTEGER NOT NULL REFERENCES adeies(id) ON DELETE CASCADE,
                nomiki_katigoria TEXT NOT NULL,
                egekrimeni_posotita REAL NOT NULL,
                UNIQUE(adeia_id, nomiki_katigoria)
            );

            -- v3: κλείσιμο περιόδων. Μία βάση· ένα ΕΝΕΡΓΟ κλείσιμο κλειδώνει (και κρύβει) τις κινήσεις του
            -- εύρους [apo, eos] — ETOS: όλες· ADEIA: μόνο της άδειας. Ξεκλείδωμα = katastasi 'ANAKTIMENO'.
            CREATE TABLE IF NOT EXISTS kleisimata (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipos TEXT NOT NULL CHECK(tipos IN ('ADEIA','ETOS')),
                adeia_id INTEGER REFERENCES adeies(id),
                apo TEXT NOT NULL,
                eos TEXT NOT NULL,
                imerominia_kleisimatos TEXT NOT NULL,
                mideniko INTEGER NOT NULL DEFAULT 0,
                simeiosi TEXT,
                snapshot_json TEXT,
                katastasi TEXT NOT NULL DEFAULT 'ENERGO' CHECK(katastasi IN ('ENERGO','ANAKTIMENO')),
                imerominia_anaktisis TEXT
            );

            INSERT OR IGNORE INTO auxon_counter(id, next_val) VALUES (1, 1);
        ''')

        if migrated_adeia_ylika:
            conn.executemany(
                "INSERT INTO adeia_ylika (adeia_id, nomiki_katigoria, egekrimeni_posotita) VALUES (?, ?, ?)",
                migrated_adeia_ylika
            )

        # ── Migrations για παλιότερες εγκαταστάσεις (πίνακες προϋπάρχουν χωρίς κάποια στήλη) ──

        # Migration (2026-10-01): αποδεικτικό εισαγωγής — κάθε κίνηση που ήρθε από export του invoicebook
        # θυμάται από ποιο export (export_id) και ποιο τιμολόγιο (source_ref) προήλθε, ώστε το ExpVault+
        # να μπορεί να βγάλει αρχείο-απόδειξη που το invoicebook φορτώνει και επαληθεύει.
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(kiniseis)").fetchall()]
            if cols and 'export_id' not in cols:
                conn.execute("ALTER TABLE kiniseis ADD COLUMN export_id TEXT")
            if cols and 'source_ref' not in cols:
                conn.execute("ALTER TABLE kiniseis ADD COLUMN source_ref TEXT")
        except Exception:
            pass
        # Migration: agora_ref για επιστροφές
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(kiniseis)").fetchall()]
            if cols and 'agora_ref' not in cols:
                conn.execute("ALTER TABLE kiniseis ADD COLUMN agora_ref TEXT")
                # Auto-migration: κάθε ΕΠΙΣΤΡΟΦΗ → αμέσως προηγούμενη αγορά με κοινά υλικά
                epistrofes = conn.execute(
                    "SELECT id, arithmos_parstatikos, auxon_arithmos, yliko_id FROM kiniseis WHERE tipos='ΕΠΙΣΤΡΟΦΗ' ORDER BY auxon_arithmos"
                ).fetchall()
                for epi in epistrofes:
                    agora = conn.execute(
                        """SELECT arithmos_parstatikos FROM kiniseis
                           WHERE tipos='ΕΙΣΑΓΩΓΗ' AND yliko_id=? AND auxon_arithmos<?
                           ORDER BY auxon_arithmos DESC LIMIT 1""",
                        (epi[3], epi[2])
                    ).fetchone()
                    if agora:
                        conn.execute("UPDATE kiniseis SET agora_ref=? WHERE id=?", (agora[0], epi[0]))
        except Exception:
            pass
        # Migration: agora_ref για καταναλώσεις (χωρίς παραστατικό)
        try:
            katanalosis = conn.execute(
                "SELECT id, yliko_id, auxon_arithmos FROM kiniseis WHERE tipos='ΚΑΤΑΝΑΛΩΣΗ' AND (agora_ref IS NULL OR agora_ref='') ORDER BY auxon_arithmos"
            ).fetchall()
            for kat in katanalosis:
                agora = conn.execute(
                    """SELECT arithmos_parstatikos FROM kiniseis
                       WHERE tipos='ΕΙΣΑΓΩΓΗ' AND yliko_id=? AND auxon_arithmos<?
                         AND arithmos_parstatikos IS NOT NULL AND arithmos_parstatikos!=''
                       ORDER BY auxon_arithmos DESC LIMIT 1""",
                    (kat[1], kat[2])
                ).fetchone()
                if agora:
                    conn.execute("UPDATE kiniseis SET agora_ref=? WHERE id=?", (agora[0], kat[0]))
        except Exception:
            pass
        # Migration: kategoria στα ylika
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(ylika)").fetchall()]
            if cols and 'kategoria' not in cols:
                conn.execute("ALTER TABLE ylika ADD COLUMN kategoria TEXT")
        except Exception:
            pass
        # Migration: export_group στα ylika
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(ylika)").fetchall()]
            if cols and 'export_group' not in cols:
                conn.execute("ALTER TABLE ylika ADD COLUMN export_group TEXT")
                # Αυτόματη συμπλήρωση από kategoria + όνομα
                conn.execute("""UPDATE ylika SET export_group=CASE
                    WHEN kategoria='SNAPLINE' THEN 'NONEL SNAPLINE'
                    WHEN kategoria='LP'       THEN 'NONEL LP'
                    WHEN kategoria='UNIDET'   THEN 'NONEL UNIDET'
                    WHEN onoma LIKE '%POLADYN%'        THEN 'POLADYN'
                    WHEN onoma LIKE '%ΘΡΥΑΛΛΙΔΑ%'     THEN 'ΘΡΥΑΛΛΙΔΑ'
                    WHEN onoma LIKE '%ΠΥΡΟΚΡΟΤΗΤΕΣ%'  THEN 'ΠΥΡΟΚΡΟΤΗΤΕΣ'
                    ELSE NULL END""")
        except Exception:
            pass
        # Migration (2026-10-01): backfill export_group όπου λείπει — υλικά που δημιουργήθηκαν αυτόματα από το
        # import (js/pdf-import.js) δεν είχαν ομάδα και τα NONEL έβγαιναν επίπεδα στα εξαγόμενα βιβλία.
        try:
            for r in conn.execute("SELECT id, onoma FROM ylika WHERE export_group IS NULL OR export_group=''").fetchall():
                g = derive_export_group(r[1])
                if g:
                    conn.execute("UPDATE ylika SET export_group=? WHERE id=?", (g, r[0]))
        except Exception:
            pass
        # Migration: nomiki_katigoria στα ylika (νόμιμη κατηγορία για Δελτίο Δραστηριότητας)
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(ylika)").fetchall()]
            if cols and 'nomiki_katigoria' not in cols:
                conn.execute("ALTER TABLE ylika ADD COLUMN nomiki_katigoria TEXT")
                for r in conn.execute("SELECT id, onoma FROM ylika").fetchall():
                    conn.execute("UPDATE ylika SET nomiki_katigoria=? WHERE id=?",
                                 (classify_nomiki_katigoria(r[1]), r[0]))
        except Exception:
            pass
        # Migration: διαχωρισμός καψυλλίων + μετονομασία Ζελατινοδυναμιτίδα → Ζελατοδυναμίτιδα
        try:
            for r in conn.execute(
                """SELECT id, onoma FROM ylika WHERE nomiki_katigoria IN
                   ('Καψύλια κοινά + NONEL', 'Ζελατινοδυναμιτίδα')"""
            ).fetchall():
                conn.execute("UPDATE ylika SET nomiki_katigoria=? WHERE id=?",
                             (classify_nomiki_katigoria(r[1]), r[0]))
        except Exception:
            pass
        # Migration: syntomografia στους promitheftes
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(promitheftes)").fetchall()]
            if cols and 'syntomografia' not in cols:
                conn.execute("ALTER TABLE promitheftes ADD COLUMN syntomografia TEXT")
        except Exception:
            pass
        # Migration: εκδούσα αρχή + ημερομηνίες άδειας
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(adeies)").fetchall()]
            if cols and 'syntomografia_ekdousas' not in cols:
                conn.execute("ALTER TABLE adeies ADD COLUMN syntomografia_ekdousas TEXT")
            if cols and 'imerominia_ekdosis' not in cols:
                conn.execute("ALTER TABLE adeies ADD COLUMN imerominia_ekdosis TEXT")
            if cols and 'imerominia_lixis' not in cols:
                conn.execute("ALTER TABLE adeies ADD COLUMN imerominia_lixis TEXT")
            # v3: ημερομηνία ενημέρωσης της αρχής — η άδεια παύει να ισχύει με την πρώτη από (λήξη, ενημέρωση)
            if cols and 'imerominia_enimerosis' not in cols:
                conn.execute("ALTER TABLE adeies ADD COLUMN imerominia_enimerosis TEXT")
            # v3: όνομα αρχείου του τοπικού αντιγράφου (σκαν) της άδειας — βλ. backend/adeia_files.py
            if cols and 'adeia_arxeio' not in cols:
                conn.execute("ALTER TABLE adeies ADD COLUMN adeia_arxeio TEXT")
        except Exception:
            pass

def next_auxon():
    with get_db() as conn:
        row = conn.execute("SELECT next_val FROM auxon_counter WHERE id=1").fetchone()
        val = row[0]
        conn.execute("UPDATE auxon_counter SET next_val=? WHERE id=1", (val+1,))
        return val

def get_auxon_counter():
    with get_db() as conn:
        return conn.execute("SELECT next_val FROM auxon_counter WHERE id=1").fetchone()[0]

def set_auxon_counter(value):
    """Χειροκίνητη αλλαγή του επόμενου αύξοντα αριθμού (απόφαση του χειριστή — δεν γίνεται ποτέ αυτόματα)."""
    value = int(value)
    if value < 1:
        raise ValueError("Ο αύξων αριθμός πρέπει να είναι τουλάχιστον 1.")
    with get_db() as conn:
        conn.execute("UPDATE auxon_counter SET next_val=? WHERE id=1", (value,))
    return value

# ─── ΚΛΕΙΣΙΜΟ ΠΕΡΙΟΔΩΝ (v3) ───────────────────────────────────────────────────

_LOCK_MSG = "Η περίοδος είναι κλειστή (κλείσιμο #{id}: {apo} – {eos}). Ξεκλειδώστε την πρώτα για να κάνετε αλλαγές."

def _assert_unlocked(conn, adeia_id, imerominia):
    """Ρίχνει ValueError αν ενεργό κλείσιμο καλύπτει (adeia_id, imerominia)."""
    if not imerominia:
        return
    r = conn.execute("""
        SELECT id, apo, eos FROM kleisimata
        WHERE katastasi='ENERGO' AND apo<=? AND eos>=? AND (tipos='ETOS' OR adeia_id=?)
        LIMIT 1
    """, (imerominia, imerominia, adeia_id or None)).fetchone()
    if r:
        raise ValueError(_LOCK_MSG.format(id=r[0], apo=r[1], eos=r[2]))

def _assert_rows_unlocked(conn, where_sql, params=()):
    """Ρίχνει ValueError αν κάποια από τις κινήσεις που επιλέγει το where_sql (πάνω στο alias k)
    καλύπτεται από ενεργό κλείσιμο."""
    r = conn.execute(f"""
        SELECT c.id, c.apo, c.eos FROM kiniseis k
        JOIN kleisimata c ON c.katastasi='ENERGO' AND k.imerominia BETWEEN c.apo AND c.eos
                         AND (c.tipos='ETOS' OR c.adeia_id=k.adeia_id)
        WHERE {where_sql} LIMIT 1
    """, params).fetchone()
    if r:
        raise ValueError(_LOCK_MSG.format(id=r[0], apo=r[1], eos=r[2]))

def _assert_adeia_unlocked(conn, adeia_id):
    """Άδεια με ενεργό κλείσιμο τύπου ADEIA: δεν αλλάζουν τα στοιχεία/ποσότητές της."""
    r = conn.execute(
        "SELECT id, apo, eos FROM kleisimata WHERE katastasi='ENERGO' AND tipos='ADEIA' AND adeia_id=? LIMIT 1",
        (adeia_id,)).fetchone()
    if r:
        raise ValueError("Η άδεια είναι κλεισμένη (κλείσιμο #%d). Ξεκλειδώστε την πρώτα." % r[0])

def _valid_date(s):
    from datetime import date
    try:
        return date.fromisoformat(s).isoformat()
    except Exception:
        raise ValueError("Μη έγκυρη ημερομηνία: %r (αναμένεται ΕΕΕΕ-ΜΜ-ΗΗ)" % (s,))

def close_period(tipos, adeia_id, apo, eos, mideniko=False, simeiosi=None):
    """Κλείνει (σφραγίζει) ένα εύρος. tipos 'ETOS' (όλες οι άδειες) ή 'ADEIA' (μία άδεια).
    mideniko: μόνο για ADEIA που έχει λήξει — τα υπόλοιπά της εμφανίζονται 0 όσο το κλείσιμο είναι
    ενεργό (το adeia_ylika δεν αλλάζει, άρα το ξεκλείδωμα τα επαναφέρει). Κρατά στιγμιότυπο υπολοίπων."""
    import json
    from datetime import date
    if tipos not in ('ADEIA', 'ETOS'):
        raise ValueError("Άγνωστος τύπος κλεισίματος.")
    apo, eos = _valid_date(apo), _valid_date(eos)
    if apo > eos:
        raise ValueError("Η αρχή του εύρους είναι μετά το τέλος.")
    adeia_id = int(adeia_id) if adeia_id else None
    mideniko = bool(mideniko)
    if tipos == 'ETOS':
        adeia_id = None
        if mideniko:
            raise ValueError("Μηδενισμός επιτρέπεται μόνο στο κλείσιμο άδειας.")
    elif not adeia_id:
        raise ValueError("Το κλείσιμο άδειας απαιτεί άδεια.")
    with get_db() as conn:
        if tipos == 'ADEIA':
            a = conn.execute("SELECT imerominia_lixis, imerominia_enimerosis FROM adeies WHERE id=?", (adeia_id,)).fetchone()
            if not a:
                raise ValueError("Η άδεια δεν βρέθηκε.")
            telos = telos_isxyos(a[0], a[1])
            if mideniko and not (telos and telos < date.today().isoformat()):
                raise ValueError("Μηδενισμός επιτρέπεται μόνο σε άδεια που έχει λήξει.")
        # Επικάλυψη με ενεργό κλείσιμο του ίδιου πεδίου εφαρμογής
        ov = conn.execute("""
            SELECT id FROM kleisimata
            WHERE katastasi='ENERGO' AND apo<=? AND eos>=?
              AND (tipos='ETOS' OR ?='ETOS' OR adeia_id=?)
            LIMIT 1
        """, (eos, apo, tipos, adeia_id)).fetchone()
        if ov:
            raise ValueError("Το εύρος επικαλύπτεται με ενεργό κλείσιμο #%d." % ov[0])
    # Στιγμιότυπο υπολοίπων ΠΡΙΝ το κλείσιμο/μηδενισμό
    ypoloipa = [y for y in get_adeies_ypoloipa() if tipos == 'ETOS' or y['adeia_id'] == adeia_id]
    with get_db() as conn:
        n = conn.execute("""
            SELECT COUNT(*) FROM kiniseis WHERE imerominia BETWEEN ? AND ?
              AND (?='ETOS' OR adeia_id=?)
        """, (apo, eos, tipos, adeia_id)).fetchone()[0]
        snap = json.dumps({'ypoloipa': ypoloipa, 'plithos_kiniseon': n}, ensure_ascii=False)
        cur = conn.execute("""
            INSERT INTO kleisimata(tipos, adeia_id, apo, eos, imerominia_kleisimatos, mideniko, simeiosi, snapshot_json)
            VALUES(?,?,?,?,?,?,?,?)
        """, (tipos, adeia_id, apo, eos, date.today().isoformat(), int(mideniko), (simeiosi or None), snap))
        return cur.lastrowid

def reopen_period(id):
    """Ξεκλείδωμα (ανάκτηση) κλεισμένης περιόδου — δεν σβήνεται τίποτα."""
    from datetime import date
    with get_db() as conn:
        r = conn.execute("SELECT katastasi FROM kleisimata WHERE id=?", (id,)).fetchone()
        if not r:
            raise ValueError("Το κλείσιμο δεν βρέθηκε.")
        if r[0] != 'ENERGO':
            raise ValueError("Το κλείσιμο είναι ήδη ξεκλείδωτο.")
        conn.execute("UPDATE kleisimata SET katastasi='ANAKTIMENO', imerominia_anaktisis=? WHERE id=?",
                     (date.today().isoformat(), id))

def get_kleisimata(adeia_id=None):
    import json
    q = """SELECT c.*, a.arithmos_adeias FROM kleisimata c LEFT JOIN adeies a ON a.id=c.adeia_id"""
    params = []
    if adeia_id:
        q += " WHERE c.adeia_id=?"; params.append(adeia_id)
    q += " ORDER BY c.id DESC"
    with get_db() as conn:
        out = []
        for r in conn.execute(q, params).fetchall():
            d = dict(r)
            try:
                d['snapshot'] = json.loads(d.pop('snapshot_json') or 'null')
            except Exception:
                d['snapshot'] = None
            out.append(d)
        return out

# ─── ΥΛΙΚΑ ───────────────────────────────────────────────────────────────────

def get_all_ylika():
    with get_db() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM ylika ORDER BY onoma").fetchall()]

def derive_export_group(onoma):
    """Το export_group (ομαδοποίηση στηλών των εξαγωγών) από το όνομα του υλικού, όταν δεν δίνεται ρητά·
    ίδιοι κανόνες με την παλιά migration από το `kategoria`. Υλικά χωρίς ομάδα (ANFO, EM-EX…) → None."""
    o = (onoma or '').upper()
    if o.startswith('NONEL SNAPLINE'):
        return 'NONEL SNAPLINE'
    if o.startswith('NONEL UNIDET'):
        return 'NONEL UNIDET'
    if o.startswith('NONEL LP'):
        return 'NONEL LP'
    if 'POLADYN' in o:
        return 'POLADYN'
    if 'ΘΡΥΑΛΛΙΔΑ' in o:
        return 'ΘΡΥΑΛΛΙΔΑ'
    return None


def add_yliko(onoma, diatomi_mm, monada, paratirishis, export_group=None, export_subgroup=None, nomiki_katigoria=None):
    with get_db() as conn:
        existing = conn.execute(
            "SELECT id FROM ylika WHERE UPPER(onoma)=UPPER(?) AND (diatomi_mm IS ? OR diatomi_mm=?)",
            (onoma.upper(), diatomi_mm, diatomi_mm)
        ).fetchone()
        if existing:
            return existing[0]
        nomiki_katigoria = nomiki_katigoria or classify_nomiki_katigoria(onoma)
        export_group = export_group or derive_export_group(onoma)
        conn.execute(
            "INSERT INTO ylika(onoma,diatomi_mm,monada_metrisis,paratirishis,export_group,nomiki_katigoria) VALUES(?,?,?,?,?,?)",
            (onoma.upper(), diatomi_mm or None, monada, paratirishis or None, export_group, nomiki_katigoria))

def update_yliko(id, onoma, diatomi_mm, monada, paratirishis, export_group=None, export_subgroup=None, nomiki_katigoria=None):
    with get_db() as conn:
        nomiki_katigoria = nomiki_katigoria or classify_nomiki_katigoria(onoma)
        export_group = export_group or derive_export_group(onoma)
        conn.execute(
            "UPDATE ylika SET onoma=?,diatomi_mm=?,monada_metrisis=?,paratirishis=?,export_group=?,nomiki_katigoria=? WHERE id=?",
            (onoma.upper(), diatomi_mm or None, monada, paratirishis or None, export_group, nomiki_katigoria, id))

def delete_yliko(id):
    with get_db() as conn:
        c1 = conn.execute("SELECT COUNT(*) FROM kiniseis WHERE yliko_id=?", (id,)).fetchone()[0]
        if c1 > 0:
            raise ValueError("Το υλικό χρησιμοποιείται σε κινήσεις και δεν μπορεί να διαγραφεί.")
        conn.execute("DELETE FROM ylika WHERE id=?", (id,))

# ─── ΠΡΟΜΗΘΕΥΤΕΣ ─────────────────────────────────────────────────────────────

def get_all_promitheftes():
    with get_db() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM promitheftes ORDER BY onoma").fetchall()]

def add_promitheftis(onoma, syntomografia=None):
    with get_db() as conn:
        conn.execute("INSERT INTO promitheftes(onoma, syntomografia) VALUES(?,?)", (onoma, syntomografia))

def update_promitheftis(id, onoma, syntomografia=None):
    with get_db() as conn:
        conn.execute("UPDATE promitheftes SET onoma=?, syntomografia=? WHERE id=?", (onoma, syntomografia, id))

def delete_promitheftis(id):
    with get_db() as conn:
        c = conn.execute("SELECT COUNT(*) FROM kiniseis WHERE promitheftis_id=?", (id,)).fetchone()[0]
        if c > 0:
            raise ValueError("Ο προμηθευτής έχει συνδεδεμένες κινήσεις.")
        conn.execute("DELETE FROM promitheftes WHERE id=?", (id,))

# ─── ΑΔΕΙΕΣ ──────────────────────────────────────────────────────────────────

def telos_isxyos(lixis, enimerosis):
    """Τελευταία ημέρα ισχύος άδειας = η ΠΡΩΤΗ από την ημερομηνία λήξης και την ημερομηνία ενημέρωσης της αρχής
    (ISO YYYY-MM-DD). None αν δεν υπάρχει καμία."""
    ds = [d for d in (lixis, enimerosis) if d]
    return min(ds) if ds else None

def get_all_adeies():
    with get_db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT a.*, (SELECT COUNT(*) FROM adeia_ylika ay WHERE ay.adeia_id = a.id) AS plithos_posotiton FROM adeies a ORDER BY a.arithmos_adeias").fetchall()]
    for r in rows:
        r['telos_isxyos'] = telos_isxyos(r.get('imerominia_lixis'), r.get('imerominia_enimerosis'))
    return rows

def _check_enimerosi(d):
    """Η ενημέρωση της αρχής είναι γεγονός που έχει ήδη γίνει (παύει αμέσως την άδεια)· δεν μπορεί να είναι μελλοντική."""
    if d and str(d) > datetime.now().strftime('%Y-%m-%d'):
        raise ValueError('Η ημερομηνία ενημέρωσης αρχής δεν μπορεί να είναι μελλοντική — καταχωρείται όταν έχει γίνει η ενημέρωση.')


def add_adeia(arithmos, perigrafi, syntomografia_ekdousas=None, imerominia_ekdosis=None, imerominia_lixis=None,
              imerominia_enimerosis=None):
    _check_enimerosi(imerominia_enimerosis)
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO adeies(arithmos_adeias,perigrafi,syntomografia_ekdousas,imerominia_ekdosis,imerominia_lixis,imerominia_enimerosis) VALUES(?,?,?,?,?,?)",
            (arithmos, perigrafi or None, syntomografia_ekdousas, imerominia_ekdosis or None, imerominia_lixis or None,
             imerominia_enimerosis or None)
        )
        return cur.lastrowid

def update_adeia(id, arithmos, perigrafi, syntomografia_ekdousas=None, imerominia_ekdosis=None, imerominia_lixis=None,
                 imerominia_enimerosis=None):
    _check_enimerosi(imerominia_enimerosis)
    with get_db() as conn:
        _assert_adeia_unlocked(conn, id)
        conn.execute(
            "UPDATE adeies SET arithmos_adeias=?,perigrafi=?,syntomografia_ekdousas=?,imerominia_ekdosis=?,imerominia_lixis=?,imerominia_enimerosis=? WHERE id=?",
            (arithmos, perigrafi or None, syntomografia_ekdousas, imerominia_ekdosis or None, imerominia_lixis or None,
             imerominia_enimerosis or None, id)
        )

# ─── ΥΠΟΛΟΙΠΑ ΑΔΕΙΩΝ: κοινά SQL κομμάτια (v3 — κλείσιμο περιόδων) ───────────────
# Άδεια με ΕΝΕΡΓΟ κλείσιμο με μηδενισμό: το ΥΠΟΛΟΙΠΟ της εμφανίζεται 0, ενώ η «χρησιμοποιημένη» μένει η πραγματική χρήση.
# Το adeia_ylika δεν αλλάζει, άρα το ξεκλείδωμα τα επαναφέρει.
_ZEROED_ADEIES_SQL = ("(SELECT adeia_id FROM kleisimata "
                      "WHERE katastasi='ENERGO' AND tipos='ADEIA' AND mideniko=1)")
_CLOSED_ADEIES_SQL = ("(SELECT adeia_id FROM kleisimata "
                      "WHERE katastasi='ENERGO' AND tipos='ADEIA')")

def _used_sql(used_alias='ks'):
    """Πραγματική χρήση (ΕΙΣΑΓΩΓΗ − ΕΠΙΣΤΡΟΦΗ) — δεν επηρεάζεται από τον μηδενισμό."""
    return f"COALESCE({used_alias}.xrisimopoiimeni, 0.0)"

# 1/0: η άδεια του ay έχει ενεργό κλείσιμο με μηδενισμό (το υπόλοιπο εμφανίζεται 0)
_MIDENISMOS_SQL = f"(ay.adeia_id IN {_ZEROED_ADEIES_SQL})"

def get_adeia_ylika(adeia_id):
    """Εγκεκριμένες ποσότητες ανά νόμιμη κατηγορία για μία άδεια, με χρησιμοποιημένη & υπόλοιπο.
    Χρησιμοποιημένη = ΕΙΣΑΓΩΓΗ − ΕΠΙΣΤΡΟΦΗ αθροιστικά για όλα τα υλικά της κατηγορίας."""
    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT ay.id, ay.adeia_id, ay.nomiki_katigoria, ay.egekrimeni_posotita,
                   {_used_sql('ks')} as xrisimopoiimeni, {_MIDENISMOS_SQL} AS mideniko
            FROM adeia_ylika ay
            LEFT JOIN (
                SELECT k.adeia_id, y.nomiki_katigoria,
                       SUM(CASE WHEN k.tipos='ΕΙΣΑΓΩΓΗ' THEN k.posotita
                                WHEN k.tipos='ΕΠΙΣΤΡΟΦΗ' THEN -k.posotita
                                ELSE 0 END) as xrisimopoiimeni
                FROM kiniseis k
                JOIN ylika y ON k.yliko_id = y.id
                WHERE k.tipos IN ('ΕΙΣΑΓΩΓΗ','ΕΠΙΣΤΡΟΦΗ')
                GROUP BY k.adeia_id, y.nomiki_katigoria
            ) ks ON ks.adeia_id = ay.adeia_id AND ks.nomiki_katigoria = ay.nomiki_katigoria
            WHERE ay.adeia_id = ?
            ORDER BY ay.nomiki_katigoria
        """, (adeia_id,)).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d['monada_metrisis'] = MONADES_NOMIKON_KATIGORION.get(d['nomiki_katigoria'], '')
            result.append(d)
        return result

def get_adeia_katigoria_remaining(adeia_id, nomiki_katigoria):
    """Υπόλοιπο εγκεκριμένης ποσότητας για συγκεκριμένη άδεια + κατηγορία."""
    with get_db() as conn:
        row = conn.execute(f"""
            SELECT ay.egekrimeni_posotita,
                   {_used_sql('ks')} as xrisimopoiimeni, {_MIDENISMOS_SQL} AS mideniko
            FROM adeia_ylika ay
            LEFT JOIN (
                SELECT k.adeia_id, y.nomiki_katigoria,
                       SUM(CASE WHEN k.tipos='ΕΙΣΑΓΩΓΗ' THEN k.posotita
                                WHEN k.tipos='ΕΠΙΣΤΡΟΦΗ' THEN -k.posotita
                                ELSE 0 END) as xrisimopoiimeni
                FROM kiniseis k
                JOIN ylika y ON k.yliko_id = y.id
                WHERE k.tipos IN ('ΕΙΣΑΓΩΓΗ','ΕΠΙΣΤΡΟΦΗ')
                GROUP BY k.adeia_id, y.nomiki_katigoria
            ) ks ON ks.adeia_id = ay.adeia_id AND ks.nomiki_katigoria = ay.nomiki_katigoria
            WHERE ay.adeia_id = ? AND ay.nomiki_katigoria = ?
        """, (adeia_id, nomiki_katigoria)).fetchone()
        if not row:
            return None
        r = dict(row)
        r['nomiki_katigoria'] = nomiki_katigoria
        r['monada_metrisis']  = MONADES_NOMIKON_KATIGORION.get(nomiki_katigoria, '')
        r['ypoloipo'] = 0.0 if r['mideniko'] else r['egekrimeni_posotita'] - r['xrisimopoiimeni']
        return r

def get_adeia_low_balance_alerts(adeia_id=None, threshold_multiplier=3.0):
    """Άδειες/κατηγορίες με υπόλοιπο κάτω από threshold_multiplier × τον μέσο όρο
    ποσότητας ανά αγορά (ΕΙΣΑΓΩΓΗ) της κατηγορίας. Κατηγορίες χωρίς ιστορικό
    αγορών αγνοούνται (δεν υπάρχει μέσος όρος για να κριθεί κατώφλι).
    Με adeia_id περιορίζεται σε μία άδεια (χρήση: αμέσως μετά από νέα καταχώρηση)."""
    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT ay.adeia_id, a.arithmos_adeias, ay.nomiki_katigoria, ay.egekrimeni_posotita,
                   COALESCE(used.xrisimopoiimeni, 0.0) AS xrisimopoiimeni,
                   avg_purch.meso_oro AS meso_oro_agoras
            FROM adeia_ylika ay
            JOIN adeies a ON a.id = ay.adeia_id
            LEFT JOIN (
                SELECT k.adeia_id, y.nomiki_katigoria,
                       SUM(CASE WHEN k.tipos='ΕΙΣΑΓΩΓΗ' THEN k.posotita
                                WHEN k.tipos='ΕΠΙΣΤΡΟΦΗ' THEN -k.posotita
                                ELSE 0 END) as xrisimopoiimeni
                FROM kiniseis k JOIN ylika y ON k.yliko_id = y.id
                WHERE k.tipos IN ('ΕΙΣΑΓΩΓΗ','ΕΠΙΣΤΡΟΦΗ')
                GROUP BY k.adeia_id, y.nomiki_katigoria
            ) used ON used.adeia_id = ay.adeia_id AND used.nomiki_katigoria = ay.nomiki_katigoria
            LEFT JOIN (
                SELECT k.adeia_id, y.nomiki_katigoria, AVG(k.posotita) as meso_oro
                FROM kiniseis k JOIN ylika y ON k.yliko_id = y.id
                WHERE k.tipos='ΕΙΣΑΓΩΓΗ'
                GROUP BY k.adeia_id, y.nomiki_katigoria
            ) avg_purch ON avg_purch.adeia_id = ay.adeia_id AND avg_purch.nomiki_katigoria = ay.nomiki_katigoria
            WHERE (:adeia_id IS NULL OR ay.adeia_id = :adeia_id)
              AND ay.adeia_id NOT IN {_CLOSED_ADEIES_SQL}
        """, {'adeia_id': adeia_id}).fetchall()

        alerts = []
        for row in rows:
            d = dict(row)
            if not d['meso_oro_agoras']:
                continue
            ypoloipo = d['egekrimeni_posotita'] - d['xrisimopoiimeni']
            if ypoloipo < threshold_multiplier * d['meso_oro_agoras']:
                alerts.append({
                    'adeia_id': d['adeia_id'],
                    'arithmos_adeias': d['arithmos_adeias'],
                    'nomiki_katigoria': d['nomiki_katigoria'],
                    'egekrimeni_posotita': d['egekrimeni_posotita'],
                    'ypoloipo': round(ypoloipo, 3),
                    'meso_oro_agoras': round(d['meso_oro_agoras'], 3),
                    'monada_metrisis': MONADES_NOMIKON_KATIGORION.get(d['nomiki_katigoria'], ''),
                })
        return alerts

def get_adeies_ypoloipa():
    """Υπόλοιπο (εγκεκριμένη - χρησιμοποιημένη) ανά άδεια/νόμιμη κατηγορία, για όλες τις
    άδειες που έχουν εγκεκριμένες ποσότητες. Χρήση: Πίνακας Ελέγχου."""
    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT ay.adeia_id, a.arithmos_adeias, ay.nomiki_katigoria, ay.egekrimeni_posotita,
                   {_used_sql('used')} AS xrisimopoiimeni, {_MIDENISMOS_SQL} AS mideniko
            FROM adeia_ylika ay
            JOIN adeies a ON a.id = ay.adeia_id
            LEFT JOIN (
                SELECT k.adeia_id, y.nomiki_katigoria,
                       SUM(CASE WHEN k.tipos='ΕΙΣΑΓΩΓΗ' THEN k.posotita
                                WHEN k.tipos='ΕΠΙΣΤΡΟΦΗ' THEN -k.posotita
                                ELSE 0 END) as xrisimopoiimeni
                FROM kiniseis k JOIN ylika y ON k.yliko_id = y.id
                WHERE k.tipos IN ('ΕΙΣΑΓΩΓΗ','ΕΠΙΣΤΡΟΦΗ')
                GROUP BY k.adeia_id, y.nomiki_katigoria
            ) used ON used.adeia_id = ay.adeia_id AND used.nomiki_katigoria = ay.nomiki_katigoria
            ORDER BY a.arithmos_adeias, ay.nomiki_katigoria
        """).fetchall()
        return [{
            'adeia_id': r['adeia_id'],
            'arithmos_adeias': r['arithmos_adeias'],
            'nomiki_katigoria': r['nomiki_katigoria'],
            'egekrimeni_posotita': r['egekrimeni_posotita'],
            'xrisimopoiimeni': round(r['xrisimopoiimeni'], 3),
            'ypoloipo': 0.0 if r['mideniko'] else round(r['egekrimeni_posotita'] - r['xrisimopoiimeni'], 3),
            'mideniko': bool(r['mideniko']),
            'monada_metrisis': MONADES_NOMIKON_KATIGORION.get(r['nomiki_katigoria'], ''),
        } for r in rows]

def get_adeia_ypoloipa_by_katigoria(adeia_id=None):
    """Εγκεκριμένη/χρησιμοποιημένη/υπόλοιπο αθροισμένα ανά νόμιμη κατηγορία — σε όλες τις
    άδειες, ή περιορισμένο σε μία (adeia_id). Τρέχον (όχι ανά περίοδο) υπόλοιπο άδειας.
    Χρήση: Δελτίο Δραστηριότητας."""
    with get_db() as conn:
        rows = conn.execute(f"""
            SELECT ay.nomiki_katigoria,
                   SUM(ay.egekrimeni_posotita) AS egekrimeni_posotita,
                   SUM({_used_sql('used')}) AS xrisimopoiimeni,
                   SUM(CASE WHEN {_MIDENISMOS_SQL} THEN 0.0
                            ELSE ay.egekrimeni_posotita - {_used_sql('used')} END) AS ypoloipo
            FROM adeia_ylika ay
            LEFT JOIN (
                SELECT k.adeia_id, y.nomiki_katigoria,
                       SUM(CASE WHEN k.tipos='ΕΙΣΑΓΩΓΗ' THEN k.posotita
                                WHEN k.tipos='ΕΠΙΣΤΡΟΦΗ' THEN -k.posotita
                                ELSE 0 END) as xrisimopoiimeni
                FROM kiniseis k JOIN ylika y ON k.yliko_id = y.id
                WHERE k.tipos IN ('ΕΙΣΑΓΩΓΗ','ΕΠΙΣΤΡΟΦΗ')
                GROUP BY k.adeia_id, y.nomiki_katigoria
            ) used ON used.adeia_id = ay.adeia_id AND used.nomiki_katigoria = ay.nomiki_katigoria
            WHERE (:adeia_id IS NULL OR ay.adeia_id = :adeia_id)
            GROUP BY ay.nomiki_katigoria
        """, {'adeia_id': adeia_id}).fetchall()
        result = {}
        for r in rows:
            egekrimeni = r['egekrimeni_posotita']
            xrisimopoiimeni = round(r['xrisimopoiimeni'], 3)
            result[r['nomiki_katigoria']] = {
                'egekrimeni_posotita': egekrimeni,
                'xrisimopoiimeni': xrisimopoiimeni,
                'ypoloipo': round(r['ypoloipo'], 3),
            }
        return result

def set_adeia_katigoria(adeia_id, nomiki_katigoria, egekrimeni_posotita):
    with get_db() as conn:
        _assert_adeia_unlocked(conn, adeia_id)
        conn.execute("""
            INSERT INTO adeia_ylika(adeia_id, nomiki_katigoria, egekrimeni_posotita)
            VALUES(?,?,?)
            ON CONFLICT(adeia_id, nomiki_katigoria) DO UPDATE SET egekrimeni_posotita=excluded.egekrimeni_posotita
        """, (adeia_id, nomiki_katigoria, egekrimeni_posotita))

def delete_adeia_yliko(id):
    with get_db() as conn:
        r = conn.execute("SELECT adeia_id FROM adeia_ylika WHERE id=?", (id,)).fetchone()
        if r:
            _assert_adeia_unlocked(conn, r[0])
        conn.execute("DELETE FROM adeia_ylika WHERE id=?", (id,))

def get_adeia_exists(id):
    with get_db() as conn:
        return conn.execute("SELECT 1 FROM adeies WHERE id=?", (id,)).fetchone() is not None

def get_adeia_arxeio(id):
    with get_db() as conn:
        r = conn.execute("SELECT adeia_arxeio FROM adeies WHERE id=?", (id,)).fetchone()
        return r[0] if r else None

def get_all_adeia_arxeia():
    """Τα ονόματα αρχείων PDF που αναφέρουν οι άδειες (για τον έλεγχο ορφανών)."""
    with get_db() as conn:
        return [r[0] for r in conn.execute(
            "SELECT adeia_arxeio FROM adeies WHERE COALESCE(adeia_arxeio,'') <> ''")]

def get_adeia_arithmos(id):
    with get_db() as conn:
        r = conn.execute("SELECT arithmos_adeias FROM adeies WHERE id=?", (id,)).fetchone()
        return r[0] if r else None

def find_adeia_by_arxeio(filename):
    with get_db() as conn:
        r = conn.execute("SELECT id FROM adeies WHERE adeia_arxeio=?", (filename,)).fetchone()
        return r[0] if r else None

def set_adeia_arxeio(id, filename):
    with get_db() as conn:
        conn.execute("UPDATE adeies SET adeia_arxeio=? WHERE id=?", (filename, id))
        # Η αντικατάσταση PDF με το ΙΔΙΟ όνομα δεν αλλάζει καμία τιμή· ο συγχρονισμός όμως ανεβάζει μόνο όταν αλλάξει το αρχείο
        # της βάσης. Αύξηση του user_version (δεν το χρησιμοποιεί τίποτε άλλο, χωρίς αλλαγή σχήματος) → η βάση «βρώμικη» → ανεβαίνει και το PDF.
        v = conn.execute("PRAGMA user_version").fetchone()[0]
        conn.execute(f"PRAGMA user_version = {(int(v) + 1) % 2147483647}")

def delete_adeia(id):
    with get_db() as conn:
        _assert_adeia_unlocked(conn, id)
        c =conn.execute("SELECT COUNT(*) FROM kiniseis WHERE adeia_id=?", (id,)).fetchone()[0]
        if c > 0:
            raise ValueError("Η άδεια χρησιμοποιείται σε κινήσεις.")
        conn.execute("DELETE FROM adeies WHERE id=?", (id,))

def check_parstatiko_exists(arithmos_parstatikos):
    """Ελέγχει αν παραστατικό υπάρχει ήδη στη βάση."""
    # _clean_parst εδώ επίσης — το add_kinisi αποθηκεύει κανονικοποιημένο
    # (παύλα -> κενό), οπότε χωρίς αυτό ένα "ΔΙΧΝ-19586" (με παύλα, όπως θα
    # το έγραφε φυσικά ο χειριστής ή θα το έβγαζε το parsing) δεν έβρισκε
    # ποτέ το ήδη αποθηκευμένο "ΔΙΧΝ 19586" — η προστασία από διπλοεγγραφή
    # δεν ενεργοποιούνταν ποτέ σε αυτό το πολύ κοινό σενάριο.
    arithmos_parstatikos = _clean_parst(arithmos_parstatikos)
    if not arithmos_parstatikos:
        return []
    with get_db() as conn:
        rows = conn.execute('''
            SELECT k.imerominia, k.tipos, y.onoma as yliko_onoma, k.posotita, y.monada_metrisis
            FROM kiniseis k
            JOIN ylika y ON k.yliko_id = y.id
            WHERE k.arithmos_parstatikos = ?
            ORDER BY k.imerominia
        ''', (arithmos_parstatikos,)).fetchall()
        return [dict(r) for r in rows]

# ─── ΚΙΝΗΣΕΙΣ ────────────────────────────────────────────────────────────────

def get_kiniseis(yliko_id=None, apo=None, eos=None, tipos=None, adeia_id=None, include_closed=False):
    """include_closed=False (προεπιλογή): οι κινήσεις κλεισμένων περιόδων κρύβονται από τις προβολές εργασίας.
    Οι εκτυπώσεις (read-only) περνούν include_closed=True."""
    sql = '''
        SELECT k.*, y.onoma as yliko_onoma, y.diatomi_mm, y.monada_metrisis, y.export_group, y.nomiki_katigoria,
               p.onoma as promitheftis_onoma, p.syntomografia as promitheftis_syntomografia, a.arithmos_adeias, a.perigrafi as ekdousa_archi, a.syntomografia_ekdousas
        FROM kiniseis k
        JOIN ylika y ON k.yliko_id = y.id
        LEFT JOIN promitheftes p ON k.promitheftis_id = p.id
        LEFT JOIN adeies a ON k.adeia_id = a.id
        WHERE 1=1
    '''
    params = []
    if yliko_id:
        sql += " AND k.yliko_id=?"; params.append(yliko_id)
    if apo:
        sql += " AND k.imerominia>=?"; params.append(apo)
    if eos:
        sql += " AND k.imerominia<=?"; params.append(eos)
    if tipos:
        sql += " AND k.tipos=?"; params.append(tipos)
    if adeia_id:
        sql += " AND k.adeia_id=?"; params.append(adeia_id)
    if not include_closed:
        sql += (" AND NOT EXISTS (SELECT 1 FROM kleisimata c WHERE c.katastasi='ENERGO'"
                " AND k.imerominia BETWEEN c.apo AND c.eos AND (c.tipos='ETOS' OR c.adeia_id=k.adeia_id))")
    sql += " ORDER BY k.auxon_arithmos ASC"
    with get_db() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]

def add_kinisi(imerominia, tipos, yliko_id, posotita, arithmos_parstatikos,
               adeia_id, promitheftis_id, paratirishis, ypografi, agora_ref=None,
               export_id=None, source_ref=None):
    arithmos_parstatikos = _clean_parst(arithmos_parstatikos)
    agora_ref = _clean_parst(agora_ref)
    # Δεν επιτρέπεται αποθήκευση αυτόματα υπολογισμένων καταναλώσεων
    if tipos == 'ΚΑΤΑΝΑΛΩΣΗ' and paratirishis == 'Αυτόματος υπολογισμός':
        raise ValueError("Απαγορεύεται η αποθήκευση αυτόματου υπολογισμού ως ΚΑΤΑΝΑΛΩΣΗ")
    # Έλεγχος κλειδώματος ΠΡΙΝ το next_auxon(), ώστε να μη «καίγεται» αριθμός
    with get_db() as conn:
        _assert_unlocked(conn, adeia_id, imerominia)
    auxon = next_auxon()
    with get_db() as conn:
        # Auto-link κατανάλωσης στην τελευταία αγορά του ίδιου υλικού
        if tipos == 'ΚΑΤΑΝΑΛΩΣΗ' and not agora_ref:
            last = conn.execute(
                """SELECT arithmos_parstatikos FROM kiniseis
                   WHERE tipos='ΕΙΣΑΓΩΓΗ' AND yliko_id=?
                     AND arithmos_parstatikos IS NOT NULL AND arithmos_parstatikos!=''
                   ORDER BY auxon_arithmos DESC LIMIT 1""",
                (yliko_id,)
            ).fetchone()
            if last:
                agora_ref = last[0]
        conn.execute('''
            INSERT INTO kiniseis(auxon_arithmos,imerominia,tipos,yliko_id,posotita,
                arithmos_parstatikos,adeia_id,promitheftis_id,paratirishis,ypografi,agora_ref,
                export_id,source_ref)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
        ''', (auxon, imerominia, tipos, yliko_id, posotita,
              arithmos_parstatikos or None, adeia_id or None,
              promitheftis_id or None, paratirishis or None, ypografi or None, agora_ref or None,
              (export_id or None), (str(source_ref) if source_ref else None)))

def get_import_receipt(export_id=None):
    """Αποδεικτικό εισαγωγής: όλες οι κινήσεις που ήρθαν από export του invoicebook (έχουν export_id),
    ομαδοποιημένες ανά export και ανά τιμολόγιο-πηγή. Προαιρετικά μόνο ένα export_id.
    Επιστρέφει {format, version, exports:[{export_id, documents:[{source_invoice_id, tipos,
    arithmos_parstatikos, imerominia, imported_at, lines:[{onoma, posotita}]}]}]} — αυτό διαβάζει το
    invoicebook για να σημειώσει ότι το export ΜΠΗΚΕ πράγματι στο νόμιμο βιβλίο."""
    from collections import OrderedDict
    from datetime import datetime
    q = """SELECT k.export_id, k.source_ref, k.tipos, k.arithmos_parstatikos, k.imerominia,
                   k.created_at, y.onoma, k.posotita
           FROM kiniseis k JOIN ylika y ON y.id = k.yliko_id
           WHERE k.export_id IS NOT NULL AND k.export_id <> ''"""
    params = []
    if export_id:
        q += " AND k.export_id = ?"
        params.append(export_id)
    q += " ORDER BY k.export_id, k.imerominia, k.auxon_arithmos"
    with get_db() as conn:
        rows = conn.execute(q, params).fetchall()
    exports = OrderedDict()
    for r in rows:
        eid, src, tipos, parst, imer, created, onoma, pos = r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]
        docs = exports.setdefault(eid, OrderedDict())
        key = (src, tipos, parst, imer)
        doc = docs.setdefault(key, {
            'source_invoice_id': src, 'tipos': tipos, 'arithmos_parstatikos': parst,
            'imerominia': imer, 'imported_at': created, 'lines': []})
        doc['lines'].append({'onoma': onoma, 'posotita': pos})
    return {
        'format': 'expvault-import-receipt', 'version': 1,
        'generated_at': datetime.now().isoformat(timespec='seconds'),
        'exports': [{'export_id': eid, 'documents': list(docs.values())} for eid, docs in exports.items()],
    }


def update_kinisi(id, imerominia, tipos, yliko_id, posotita, arithmos_parstatikos,
                  adeia_id, promitheftis_id, paratirishis, ypografi, agora_ref=None):
    arithmos_parstatikos = _clean_parst(arithmos_parstatikos)
    agora_ref = _clean_parst(agora_ref)
    with get_db() as conn:
        _assert_rows_unlocked(conn, "k.id=?", (id,))
        _assert_unlocked(conn, adeia_id, imerominia)
        conn.execute('''
            UPDATE kiniseis SET imerominia=?,tipos=?,yliko_id=?,posotita=?,
                arithmos_parstatikos=?,adeia_id=?,promitheftis_id=?,paratirishis=?,ypografi=?,agora_ref=?
            WHERE id=?
        ''', (imerominia, tipos, yliko_id, posotita, arithmos_parstatikos or None,
              adeia_id or None, promitheftis_id or None,
              paratirishis or None, ypografi or None, agora_ref or None, id))

def update_agora_ref(arithmos_parstatikos, agora_ref):
    # Ίδιο bug class με το check_parstatiko_exists: χωρίς _clean_parst εδώ, ένα
    # "ΔΙΧΝ-19586" (με παύλα) στο WHERE δεν ταιριάζει ποτέ με το ήδη
    # αποθηκευμένο "ΔΙΧΝ 19586" (κανονικοποιημένο από το add_kinisi) — η
    # UPDATE ταιριάζει 0 γραμμές σιωπηλά, καμία ένδειξη σφάλματος.
    arithmos_parstatikos = _clean_parst(arithmos_parstatikos)
    agora_ref = _clean_parst(agora_ref)
    with get_db() as conn:
        _assert_rows_unlocked(conn, "k.arithmos_parstatikos=? AND k.tipos='ΕΠΙΣΤΡΟΦΗ'", (arithmos_parstatikos,))
        conn.execute(
            "UPDATE kiniseis SET agora_ref=? WHERE arithmos_parstatikos=? AND tipos='ΕΠΙΣΤΡΟΦΗ'",
            (agora_ref or None, arithmos_parstatikos)
        )

def delete_kinisi(id):
    with get_db() as conn:
        _assert_rows_unlocked(conn, "k.id=?", (id,))
        conn.execute("DELETE FROM kiniseis WHERE id=?", (id,))

def get_last_eisagogi_parstatiko():
    """Επιστρέφει το τελευταίο παραστατικό ΕΙΣΑΓΩΓΗΣ."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT arithmos_parstatikos, imerominia FROM kiniseis WHERE tipos='ΕΙΣΑΓΩΓΗ' AND arithmos_parstatikos IS NOT NULL ORDER BY auxon_arithmos DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else {}

def batch_update_parstatiko(old_parst, new_parst=None, new_date=None,
                            new_adeia_id=None, new_promitheftis_id=None, new_agora_ref=None):
    """Μαζική ενημέρωση παραστατικού σε όλες τις κινήσεις."""
    new_parst = _clean_parst(new_parst) if new_parst else new_parst
    sets, vals = [], []
    if new_parst:
        sets.append('arithmos_parstatikos=?'); vals.append(new_parst)
    if new_date:
        sets.append('imerominia=?'); vals.append(new_date)
    if new_adeia_id is not None:
        sets.append('adeia_id=?'); vals.append(new_adeia_id if new_adeia_id != '' else None)
    if new_promitheftis_id is not None:
        sets.append('promitheftis_id=?'); vals.append(new_promitheftis_id if new_promitheftis_id != '' else None)
    if not sets:
        return 0
    vals.append(old_parst)
    with get_db() as conn:
        # Κλείδωμα: οι υπάρχουσες γραμμές, οι επιστροφές που θα αλλάξουν agora_ref, και οι νέες τιμές ημερομηνίας/άδειας
        _assert_rows_unlocked(conn, "k.arithmos_parstatikos=?", (old_parst,))
        if new_parst and new_parst != old_parst:
            _assert_rows_unlocked(conn, "k.agora_ref=? AND k.tipos='ΕΠΙΣΤΡΟΦΗ'", (old_parst,))
        if new_date or new_adeia_id is not None:
            for r in conn.execute("SELECT adeia_id, imerominia FROM kiniseis WHERE arithmos_parstatikos=?",
                                  (old_parst,)).fetchall():
                a = r[0] if new_adeia_id is None else (new_adeia_id or None)
                _assert_unlocked(conn, a, new_date or r[1])
        conn.execute(f"UPDATE kiniseis SET {', '.join(sets)} WHERE arithmos_parstatikos=?", vals)
        n = conn.execute("SELECT changes()").fetchone()[0]
        # Ενημέρωση agora_ref σε επιστροφές εντός του ίδιου παραστατικού
        if new_agora_ref is not None:
            target = new_parst or old_parst
            conn.execute(
                "UPDATE kiniseis SET agora_ref=? WHERE arithmos_parstatikos=? AND tipos='ΕΠΙΣΤΡΟΦΗ'",
                (new_agora_ref or None, target)
            )
        # Αν αλλάζει το όνομα αγοράς, ενημέρωσε και agora_ref linked επιστροφών
        if new_parst and new_parst != old_parst:
            conn.execute(
                "UPDATE kiniseis SET agora_ref=? WHERE agora_ref=? AND tipos='ΕΠΙΣΤΡΟΦΗ'",
                (new_parst, old_parst)
            )
        return n

# ─── ΥΠΟΛΟΙΠΑ ────────────────────────────────────────────────────────────────

def get_apothemates():
    with get_db() as conn:
        rows = conn.execute('''
            SELECT y.id, y.onoma, y.diatomi_mm, y.monada_metrisis,
                IFNULL(SUM(CASE WHEN k.tipos='ΕΙΣΑΓΩΓΗ' THEN k.posotita ELSE 0 END),0) as synolo_eisagogon,
                IFNULL(SUM(CASE WHEN k.tipos='ΚΑΤΑΝΑΛΩΣΗ' OR (k.tipos='ΕΞΑΓΩΓΗ' AND (k.arithmos_parstatikos IS NULL OR k.arithmos_parstatikos='')) THEN k.posotita ELSE 0 END),0) as katanalosi_xeirokiniti,
                IFNULL(SUM(CASE WHEN k.tipos='ΕΠΙΣΤΡΟΦΗ' OR (k.tipos='ΕΞΑΓΩΓΗ' AND k.arithmos_parstatikos IS NOT NULL AND k.arithmos_parstatikos!='') THEN k.posotita ELSE 0 END),0) as epistrofi_xeirokiniti
            FROM ylika y
            INNER JOIN kiniseis k ON y.id = k.yliko_id
            GROUP BY y.id
            HAVING synolo_eisagogon > 0
            ORDER BY y.onoma
        ''').fetchall()

        result = []
        for r in rows:
            d = dict(r)
            agores   = d['synolo_eisagogon']
            kat_xeir = d['katanalosi_xeirokiniti']
            epi_xeir = d['epistrofi_xeirokiniti']

            if kat_xeir > 0 and epi_xeir == 0:
                # Σενάριο 2: έχει κατανάλωση → υπολόγισε επιστροφή
                d['synolo_katanalosis'] = kat_xeir
                d['synolo_epistrofon']  = max(0.0, agores - kat_xeir)
            else:
                # Σενάριο 1: έχει επιστροφή (ή τίποτα) → υπολόγισε κατανάλωση
                d['synolo_epistrofon']  = epi_xeir
                d['synolo_katanalosis'] = max(0.0, agores - epi_xeir)

            d['ypoloipo'] = round(agores - d['synolo_katanalosis'] - d['synolo_epistrofon'], 6)
            result.append(d)
        return result

# ─── ΕΛΕΓΧΟΣ ΕΚΚΡΕΜΟΤΗΤΑΣ ────────────────────────────────────────────────────

def check_ekkremotita(yliko_id=None, imerominia=None, parstatiko=None):
    """
    Ελέγχει αν μετά από μια καταχώρηση υπάρχει εκκρεμότητα (λείπει η 3η κίνηση).
    Επιστρέφει dict με:
      - ekkremotita: bool
      - tipo: 'ΚΑΤΑΝΑΛΩΣΗ' ή 'ΕΠΙΣΤΡΟΦΗ' (τι λείπει)
      - yliko_id, yliko_onoma, monada
      - posotita: η υπολογισμένη ποσότητα που λείπει
      - imerominia, parstatiko: στοιχεία σχετικής αγοράς
    """
    parstatiko = _clean_parst(parstatiko) if parstatiko else parstatiko
    with get_db() as conn:
        # Πάρε όλες τις κινήσεις του υλικού για αυτή την ημερομηνία
        sql = '''
            SELECT k.tipos, k.posotita, k.arithmos_parstatikos,
                   k.imerominia, k.yliko_id, y.onoma, y.monada_metrisis
            FROM kiniseis k
            JOIN ylika y ON k.yliko_id = y.id
            WHERE 1=1
        '''
        params = []
        if yliko_id:
            sql += ' AND k.yliko_id=?'; params.append(yliko_id)
        if imerominia and not parstatiko:
            # Όταν υπάρχει parstatiko, αγνοούμε imerominia — οι επιστροφές
            # μπορεί να είναι σε διαφορετική ημερομηνία και βρίσκονται μέσω agora_ref
            sql += ' AND k.imerominia=?'; params.append(imerominia)
        if parstatiko:
            # Φίλτρο με agora_ref — συνδέει ΕΠΙΣΤΡΟΦΕΣ με την αγορά τους
            sql += """ AND (
                (k.tipos='ΕΙΣΑΓΩΓΗ' AND k.arithmos_parstatikos=?) OR
                (k.tipos='ΚΑΤΑΝΑΛΩΣΗ' AND k.arithmos_parstatikos=?) OR
                (k.tipos='ΕΠΙΣΤΡΟΦΗ' AND k.agora_ref=?)
            )"""
            params.extend([parstatiko, parstatiko, parstatiko])

        rows = conn.execute(sql, params).fetchall()
        if not rows:
            return {'ekkremotita': False}

        # Ομαδοποίηση ανά υλικό
        by_yliko = {}
        for r in rows:
            yid = r['yliko_id']
            t = r['tipos']
            rp = r['arithmos_parstatikos']

            if yid not in by_yliko:
                by_yliko[yid] = {
                    'yliko_id': yid,
                    'yliko_onoma': r['onoma'],
                    'monada': r['monada_metrisis'],
                    'imerominia': '',
                    'agores': 0, 'katanalosis': 0, 'epistrofes': 0
                }
            if t == 'ΕΙΣΑΓΩΓΗ':
                by_yliko[yid]['agores'] += r['posotita']
                if not by_yliko[yid]['imerominia']:
                    by_yliko[yid]['imerominia'] = r['imerominia']
            elif t == 'ΚΑΤΑΝΑΛΩΣΗ':
                by_yliko[yid]['katanalosis'] += r['posotita']
            elif t in ('ΕΠΙΣΤΡΟΦΗ', 'ΕΞΑΓΩΓΗ'):
                by_yliko[yid]['epistrofes'] += r['posotita']

        # Έλεγχος για κάθε υλικό
        ekkremotes = []
        for yid, d in by_yliko.items():
            agores = d['agores']
            kat    = d['katanalosis']
            epi    = d['epistrofes']

            if agores == 0:
                continue

            if kat == 0 and epi == 0:
                # Δεν έχει ούτε κατανάλωση ούτε επιστροφή — εκκρεμεί και τα δύο
                ekkremotes.append({**d, 'tipo': 'ΚΑΤΑΝΑΛΩΣΗ',
                                   'posotita': agores, 'ekkremotita': True})
            elif kat > 0 and epi == 0:
                # Σενάριο 2: λείπει επιστροφή
                ep_ypol = round(agores - kat, 6)
                if ep_ypol > 0:
                    ekkremotes.append({**d, 'tipo': 'ΕΠΙΣΤΡΟΦΗ',
                                       'posotita': ep_ypol, 'ekkremotita': True})
            elif epi > 0 and kat == 0:
                # Σενάριο 1: λείπει κατανάλωση
                kat_ypol = round(agores - epi, 6)
                if kat_ypol > 0:
                    ekkremotes.append({**d, 'tipo': 'ΚΑΤΑΝΑΛΩΣΗ',
                                       'posotita': kat_ypol, 'ekkremotita': True})

        if not ekkremotes:
            return {'ekkremotita': False}

        return {'ekkremotita': True, 'ekkremes': ekkremotes}

def get_agores_with_pending_epistrofes():
    """Επιστρέφει αγορές που έχουν τουλάχιστον μία επιστροφή χωρίς παραστατικό (εκκρεμής)."""
    with get_db() as conn:
        rows = conn.execute('''
            SELECT k.arithmos_parstatikos, MIN(k.imerominia) as imerominia
            FROM kiniseis k
            WHERE k.tipos = 'ΕΙΣΑΓΩΓΗ'
              AND k.arithmos_parstatikos IS NOT NULL AND k.arithmos_parstatikos != ''
              AND EXISTS (
                SELECT 1 FROM kiniseis e
                WHERE e.tipos = 'ΕΠΙΣΤΡΟΦΗ'
                  AND e.agora_ref = k.arithmos_parstatikos
                  AND (e.arithmos_parstatikos IS NULL OR e.arithmos_parstatikos = '')
              )
            GROUP BY k.arithmos_parstatikos
            ORDER BY k.arithmos_parstatikos
        ''').fetchall()
        return [dict(r) for r in rows]

def assign_epistrofi_parstatiko(agora_ref, new_parstatiko, new_date=None):
    """Αναθέτει παραστατικό+ημερομηνία σε επιστροφές linked με αγορά που δεν έχουν ακόμα παραστατικό."""
    agora_ref = _clean_parst(agora_ref)
    new_parstatiko = _clean_parst(new_parstatiko)
    with get_db() as conn:
        _assert_rows_unlocked(
            conn,
            "k.tipos='ΕΠΙΣΤΡΟΦΗ' AND k.agora_ref=? AND (k.arithmos_parstatikos IS NULL OR k.arithmos_parstatikos='')",
            (agora_ref,))
        if new_date:
            for r in conn.execute(
                    """SELECT adeia_id FROM kiniseis WHERE tipos='ΕΠΙΣΤΡΟΦΗ' AND agora_ref=?
                       AND (arithmos_parstatikos IS NULL OR arithmos_parstatikos='')""", (agora_ref,)).fetchall():
                _assert_unlocked(conn, r[0], new_date)
        if new_date:
            conn.execute(
                """UPDATE kiniseis SET arithmos_parstatikos=?, imerominia=?
                   WHERE tipos='ΕΠΙΣΤΡΟΦΗ' AND agora_ref=?
                     AND (arithmos_parstatikos IS NULL OR arithmos_parstatikos='')""",
                (new_parstatiko, new_date, agora_ref)
            )
        else:
            conn.execute(
                """UPDATE kiniseis SET arithmos_parstatikos=?
                   WHERE tipos='ΕΠΙΣΤΡΟΦΗ' AND agora_ref=?
                     AND (arithmos_parstatikos IS NULL OR arithmos_parstatikos='')""",
                (new_parstatiko, agora_ref)
            )
        return conn.execute("SELECT changes()").fetchone()[0]

def get_epistrofes_without_parstatiko(agora_ref):
    """Επιστρέφει επιστροφές χωρίς παραστατικό για συγκεκριμένη αγορά."""
    agora_ref = _clean_parst(agora_ref)
    with get_db() as conn:
        rows = conn.execute('''
            SELECT k.id, k.auxon_arithmos, k.imerominia, k.posotita,
                   y.onoma as yliko_onoma, y.diatomi_mm, y.monada_metrisis
            FROM kiniseis k JOIN ylika y ON k.yliko_id = y.id
            WHERE k.tipos='ΕΠΙΣΤΡΟΦΗ' AND k.agora_ref=?
              AND (k.arithmos_parstatikos IS NULL OR k.arithmos_parstatikos='')
            ORDER BY k.auxon_arithmos
        ''', (agora_ref,)).fetchall()
        return [dict(r) for r in rows]

def get_kiniseis_by_parstatiko_yliko(arithmos_parstatikos, yliko_id):
    """Επιστρέφει τις κινήσεις ενός υλικού που ανήκουν σε ένα παραστατικό (αγορά + κατανάλωση + επιστροφή)."""
    arithmos_parstatikos = _clean_parst(arithmos_parstatikos)
    with get_db() as conn:
        rows = conn.execute('''
            SELECT k.*, y.onoma as yliko_onoma, y.diatomi_mm, y.monada_metrisis,
                   p.onoma as promitheftis_onoma, a.arithmos_adeias
            FROM kiniseis k
            JOIN ylika y ON k.yliko_id = y.id
            LEFT JOIN promitheftes p ON k.promitheftis_id = p.id
            LEFT JOIN adeies a ON k.adeia_id = a.id
            WHERE k.yliko_id = ?
              AND (k.arithmos_parstatikos = ? OR k.agora_ref = ?)
            ORDER BY
              CASE k.tipos WHEN 'ΕΙΣΑΓΩΓΗ' THEN 1 WHEN 'ΚΑΤΑΝΑΛΩΣΗ' THEN 2 WHEN 'ΕΠΙΣΤΡΟΦΗ' THEN 3 ELSE 4 END,
              k.auxon_arithmos
        ''', (yliko_id, arithmos_parstatikos, arithmos_parstatikos)).fetchall()
        return [dict(r) for r in rows]

def delete_kiniseis_by_parstatiko(arithmos_parstatikos):
    """Διαγράφει όλες τις κινήσεις με συγκεκριμένο παραστατικό."""
    arithmos_parstatikos = _clean_parst(arithmos_parstatikos)
    with get_db() as conn:
        _assert_rows_unlocked(conn, "k.arithmos_parstatikos=?", (arithmos_parstatikos,))
        conn.execute(
            "DELETE FROM kiniseis WHERE arithmos_parstatikos=?",
            (arithmos_parstatikos,)
        )

def delete_parstatiko_with_related(arithmos_parstatikos, include_agora_ref=True):
    """Διαγράφει παραστατικό + επιστροφές συνδεδεμένες μέσω agora_ref."""
    arithmos_parstatikos = _clean_parst(arithmos_parstatikos)
    with get_db() as conn:
        _assert_rows_unlocked(conn, "k.arithmos_parstatikos=?", (arithmos_parstatikos,))
        if include_agora_ref:
            _assert_rows_unlocked(conn, "k.agora_ref=?", (arithmos_parstatikos,))
        conn.execute("DELETE FROM kiniseis WHERE arithmos_parstatikos=?", (arithmos_parstatikos,))
        if include_agora_ref:
            conn.execute("DELETE FROM kiniseis WHERE agora_ref=?", (arithmos_parstatikos,))

# ─── ΥΠΟΛΟΓΙΣΜΟΣ ─────────────────────────────────────────────────────────────

def save_ypologismos(parstatiko_agoras, imerominia_agoras, senario, grammes):
    """
    Αποθηκεύει υπολογισμό. Διαγράφει τυχόν παλιό για το ίδιο παραστατικό.
    grammes: list of {yliko_id, posotita_agoras, posotita_katanalosis, posotita_epistrofis}
    """
    with get_db() as conn:
        conn.execute("DELETE FROM ypologismos WHERE parstatiko_agoras=?", (parstatiko_agoras,))
        conn.execute(
            "INSERT INTO ypologismos(parstatiko_agoras, imerominia_agoras, senario) VALUES(?,?,?)",
            (parstatiko_agoras, imerominia_agoras, senario)
        )
        yid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        for g in grammes:
            conn.execute(
                "INSERT INTO ypologismos_grammes(ypologismos_id,yliko_id,posotita_agoras,posotita_katanalosis,posotita_epistrofis) VALUES(?,?,?,?,?)",
                (yid, g['yliko_id'], g['posotita_agoras'], g['posotita_katanalosis'], g['posotita_epistrofis'])
            )
        return yid

def get_ypologismos(parstatiko_agoras):
    """Επιστρέφει τον υπολογισμό για ένα παραστατικό."""
    with get_db() as conn:
        yp = conn.execute(
            "SELECT * FROM ypologismos WHERE parstatiko_agoras=?", (parstatiko_agoras,)
        ).fetchone()
        if not yp:
            return None
        grammes = conn.execute('''
            SELECT g.*, y.onoma as yliko_onoma, y.monada_metrisis
            FROM ypologismos_grammes g
            JOIN ylika y ON g.yliko_id = y.id
            WHERE g.ypologismos_id=?
        ''', (yp['id'],)).fetchall()
        return {**dict(yp), 'grammes': [dict(g) for g in grammes]}

def delete_ypologismos(parstatiko_agoras):
    with get_db() as conn:
        conn.execute("DELETE FROM ypologismos WHERE parstatiko_agoras=?", (parstatiko_agoras,))

def compare_ypologismos_with_vivlio(parstatiko_agoras):
    """
    Συγκρίνει τον υπολογισμό με τα δεδομένα του βιβλίου.
    Επιστρέφει {ok: bool, differences: list}
    """
    yp = get_ypologismos(parstatiko_agoras)
    if not yp:
        return {'ok': False, 'error': 'Δεν βρέθηκε υπολογισμός'}

    with get_db() as conn:
        # Πάρε κινήσεις από το βιβλίο για το ίδιο παραστατικό αγοράς
        kiniseis = conn.execute('''
            SELECT k.tipos, k.posotita, k.yliko_id, y.onoma, y.monada_metrisis
            FROM kiniseis k
            JOIN ylika y ON k.yliko_id = y.id
            WHERE k.arithmos_parstatikos=? OR k.yliko_id IN (
                SELECT yliko_id FROM ypologismos_grammes WHERE ypologismos_id=?
            )
        ''', (parstatiko_agoras, yp['id'])).fetchall()

        # Ομαδοποίηση ανά υλικό
        vivlio = {}
        for k in kiniseis:
            yid = k['yliko_id']
            if yid not in vivlio:
                vivlio[yid] = {'onoma': k['onoma'], 'monada': k['monada_metrisis'],
                               'agores': 0, 'katanalosis': 0, 'epistrofes': 0}
            if k['tipos'] == 'ΕΙΣΑΓΩΓΗ':
                vivlio[yid]['agores'] += k['posotita']
            elif k['tipos'] == 'ΚΑΤΑΝΑΛΩΣΗ':
                vivlio[yid]['katanalosis'] += k['posotita']
            elif k['tipos'] in ('ΕΠΙΣΤΡΟΦΗ', 'ΕΞΑΓΩΓΗ'):
                vivlio[yid]['epistrofes'] += k['posotita']

        differences = []
        for g in yp['grammes']:
            yid = g['yliko_id']
            v = vivlio.get(yid, {})
            kat_vivlio = v.get('katanalosis', 0) or (v.get('agores', 0) - v.get('epistrofes', 0))
            kat_yp = g['posotita_katanalosis']

            if abs(kat_vivlio - kat_yp) > 0.001:
                differences.append({
                    'yliko_onoma': g['yliko_onoma'],
                    'monada': g['monada_metrisis'],
                    'katanalosi_ypologistis': kat_yp,
                    'katanalosi_vivliou': kat_vivlio,
                    'diafora': round(kat_yp - kat_vivlio, 3)
                })

        return {'ok': len(differences) == 0, 'differences': differences}
