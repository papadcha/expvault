"""Αντίγραφο (σκαναρισμένο πολυσέλιδο PDF) της άδειας, αποθηκευμένο τοπικά.

Το αρχείο αντιγράφεται στον φάκελο δεδομένων (`<data_dir>/adeies/`) με όνομα που βγαίνει από το id της άδειας
(`adeia_<id>.<ext>`), και η βάση κρατά μόνο το όνομα αρχείου (`adeies.adeia_arxeio`). Έτσι η προεπισκόπηση δεν
σπάει αν μετακινηθεί το πρωτότυπο, και δεν υπάρχει περίπτωση διαδρομής εκτός του φακέλου.

Σημείωση: το backup της εφαρμογής αντιγράφει μόνο τη βάση, όχι αυτόν τον φάκελο.
"""
import os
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


def _remove_files_for(adeia_id: int, keep: str = None):
    d = _dir()
    if not os.path.isdir(d):
        return
    prefix = f'adeia_{int(adeia_id)}.'
    for f in os.listdir(d):
        if f.startswith(prefix) and f != keep:
            try:
                os.remove(os.path.join(d, f))
            except OSError:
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
    name = f'adeia_{adeia_id}{ext}'
    dest = _path_for(name)
    tmp = dest + '.tmp'
    shutil.copyfile(src_path, tmp)
    os.replace(tmp, dest)            # ατομική αντικατάσταση — δεν μένει μισό αρχείο
    _remove_files_for(adeia_id, keep=name)  # αν το προηγούμενο είχε άλλη κατάληξη
    database.set_adeia_arxeio(adeia_id, name)
    return get(adeia_id)


def get(adeia_id: int) -> dict:
    name = database.get_adeia_arxeio(int(adeia_id))
    if not name:
        return {'exists': False}
    try:
        path = _path_for(name)
    except ValueError:
        return {'exists': False}
    if not os.path.isfile(path):
        return {'exists': False, 'missing': True, 'name': name}  # η βάση το θυμάται, το αρχείο χάθηκε
    ext = os.path.splitext(name)[1].lower()
    return {'exists': True, 'name': name, 'path': path, 'ext': ext.lstrip('.'),
            'kind': 'pdf' if ext == '.pdf' else 'image', 'size': os.path.getsize(path)}


def remove(adeia_id: int) -> dict:
    adeia_id = int(adeia_id)
    _remove_files_for(adeia_id)
    database.set_adeia_arxeio(adeia_id, None)
    return {'exists': False}
