"""Αντίγραφο (σκαναρισμένο πολυσέλιδο PDF) της άδειας, αποθηκευμένο τοπικά.

Το αρχείο αντιγράφεται στον φάκελο δεδομένων (`<data_dir>/adeies/`) με όνομα που βγαίνει από τον αριθμό της άδειας
(`adeia_<αριθμός>.pdf`, με ασφαλείς χαρακτήρες· αν υπάρχει σύγκρουση προστίθεται `_<id>`). Αν αλλάξει ο αριθμός
της άδειας, το αρχείο μετονομάζεται αυτόματα στην επόμενη ανάγνωση (`get`). Η βάση κρατά μόνο το όνομα αρχείου (`adeies.adeia_arxeio`). Έτσι η προεπισκόπηση δεν
σπάει αν μετακινηθεί το πρωτότυπο, και δεν υπάρχει περίπτωση διαδρομής εκτός του φακέλου.

Σημείωση: το backup αντιγράφει αυτόν τον φάκελο μόνο σε τοπικούς προορισμούς / NAS, όχι σε rclone (βλ. `backup.py`).
"""
import os
import re
import shutil

import database

ALLOWED_EXT = {'.pdf'}
MAX_BYTES = 30 * 1024 * 1024  # 30 MB


def _dir() -> str:
    # Ίδιος φάκελος με τη βάση (το bridge ορίζει το database.DB_NAME σε απόλυτη διαδρομή)
    return os.path.join(os.path.dirname(os.path.abspath(database.DB_NAME)), 'adeies')


def _path_for(filename: str) -> str:
    # Μόνο όνομα αρχείου — ποτέ διαδρομή. Αποκλείει '..' και υποφακέλους.
    safe = os.path.basename(filename or '')
    if not safe or safe != filename:
        raise ValueError('Μη έγκυρο όνομα αρχείου.')
    return os.path.join(_dir(), safe)


def _safe(arithmos: str) -> str:
    # Μόνο γράμματα/ψηφία (και ελληνικά), '.', '-', '_' — όλα τα υπόλοιπα (π.χ. '/', ':', κενά) γίνονται '_'
    t = re.sub(r'[^\w.\-]+', '_', (arithmos or '').strip()).strip('._')
    return t or 'adeia'


def _target_name(adeia_id: int, ext: str) -> str:
    """Όνομα αρχείου από τον αριθμό της άδειας· με `_<id>` μόνο αν το πιάνει ήδη άλλη άδεια."""
    arithmos = database.get_adeia_arithmos(adeia_id) or ''
    base = f'adeia_{_safe(arithmos)}'
    name = f'{base}{ext}'
    owner = database.find_adeia_by_arxeio(name)
    if owner is not None and owner != adeia_id:
        name = f'{base}_{adeia_id}{ext}'
    return name


def remove_by_name(name: str):
    if not name:
        return
    try:
        os.remove(_path_for(name))
    except (OSError, ValueError):
        pass


def attach(adeia_id: int, src_path: str) -> dict:
    adeia_id = int(adeia_id)
    if not src_path or not os.path.isfile(src_path):
        raise ValueError('Το αρχείο δεν βρέθηκε.')
    ext = os.path.splitext(src_path)[1].lower()
    if ext not in ALLOWED_EXT:
        raise ValueError('Επιτρέπεται μόνο αρχείο PDF.')
    if os.path.getsize(src_path) > MAX_BYTES:
        raise ValueError('Το αρχείο ξεπερνά τα 30 MB.')
    with open(src_path, 'rb') as fh:
        if fh.read(5) != b'%PDF-':
            raise ValueError('Το αρχείο δεν είναι έγκυρο PDF.')
    if not database.get_adeia_exists(adeia_id):
        raise ValueError('Η άδεια δεν υπάρχει.')

    os.makedirs(_dir(), exist_ok=True)
    old = database.get_adeia_arxeio(adeia_id)
    name = _target_name(adeia_id, ext)
    dest = _path_for(name)
    tmp = dest + '.tmp'
    shutil.copyfile(src_path, tmp)
    os.replace(tmp, dest)            # ατομική αντικατάσταση — δεν μένει μισό αρχείο
    database.set_adeia_arxeio(adeia_id, name)
    if old and old != name:
        remove_by_name(old)          # προηγούμενο αρχείο με άλλο όνομα (π.χ. παλιός αριθμός)
    return get(adeia_id)


def get(adeia_id: int) -> dict:
    name = database.get_adeia_arxeio(int(adeia_id))
    if not name:
        return {'exists': False}
    try:
        path = _path_for(name)
    except ValueError:
        return {'exists': False}
    if os.path.isfile(path):
        # Αν ο αριθμός της άδειας άλλαξε (ή το αρχείο έχει παλιό όνομα adeia_<id>) → μετονομασία
        ext = os.path.splitext(name)[1].lower()
        want = _target_name(int(adeia_id), ext)
        if want != name:
            try:
                new_path = _path_for(want)
                os.replace(path, new_path)
                database.set_adeia_arxeio(int(adeia_id), want)
                name, path = want, new_path
            except OSError:
                pass
    if not os.path.isfile(path):
        return {'exists': False, 'missing': True, 'name': name}  # η βάση το θυμάται, το αρχείο χάθηκε
    ext = os.path.splitext(name)[1].lower()
    return {'exists': True, 'name': name, 'path': path, 'ext': ext.lstrip('.'),
            'kind': 'pdf' if ext == '.pdf' else 'image', 'size': os.path.getsize(path)}


ORPHAN_DIR = '_orphans'   # υποφάκελος μέσα στο adeies/· το backup/sync αντιγράφει μόνο τα *.pdf του πρώτου επιπέδου


def list_orphans() -> list:
    """PDF του φακέλου adeies/ που δεν τα χρησιμοποιεί πια καμία άδεια (π.χ. μετά από αλλαγή αριθμού).
    Μόνο ανάγνωση."""
    d = _dir()
    if not os.path.isdir(d):
        return []
    used = set(database.get_all_adeia_arxeia())
    out = []
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name)
        if (os.path.isfile(p) and os.path.splitext(name)[1].lower() in ALLOWED_EXT
                and name not in used):
            out.append({'name': name, 'size': os.path.getsize(p)})
    return out


def quarantine_orphans() -> dict:
    """Μετακινεί (ΔΕΝ διαγράφει) τα ορφανά PDF στο adeies/_orphans/. Ο χρήστης τα σβήνει χειροκίνητα αν θέλει."""
    orphans = list_orphans()
    if not orphans:
        return {'moved': []}
    qdir = os.path.join(_dir(), ORPHAN_DIR)
    os.makedirs(qdir, exist_ok=True)
    moved = []
    for o in orphans:
        src = os.path.join(_dir(), o['name'])
        dst = os.path.join(qdir, o['name'])
        if os.path.exists(dst):   # ποτέ αντικατάσταση: προστίθεται ώρα στο όνομα
            stem, ext = os.path.splitext(o['name'])
            dst = os.path.join(qdir, f"{stem}__{__import__('time').strftime('%Y%m%d_%H%M%S')}{ext}")
        os.replace(src, dst)
        moved.append(o['name'])
    return {'moved': moved}


def remove(adeia_id: int) -> dict:
    adeia_id = int(adeia_id)
    remove_by_name(database.get_adeia_arxeio(adeia_id))
    database.set_adeia_arxeio(adeia_id, None)
    return {'exists': False}
