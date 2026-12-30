import os, shutil, json, re, socket, subprocess, sqlite3
from datetime import datetime
from pathlib import Path

import sys as _sys
_data_dir = os.environ.get(
    'EXPVAULT_DATA_DIR',
    str(Path(_sys.executable if getattr(_sys, 'frozen', False) else __file__).parent)
)
CONFIG_PATH = Path(_data_dir) / 'backup_config.json'
DB_PATH     = Path(_data_dir) / 'expvault.db'
TIMESTAMP_FMT = '%Y%m%d_%H%M%S'
PREFIX = 'expvault_backup_'
EXT    = '.db'
ADEIES_DIR = 'adeies'  # ίδιος υποφάκελος με το adeia_files._dir()

# Bundled rclone (βλ. EXPVAULT_RCLONE_PATH από main.js) — fallback στο
# rclone του system PATH αν δεν τρέχουμε packaged (ή σε Linux/Mac).
RCLONE_BIN = os.environ.get('EXPVAULT_RCLONE_PATH') or 'rclone'


def _load():
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, 'r', encoding='utf-8-sig') as f:   # -sig: δέχεται και BOM (PowerShell 5.1/Σημειωματάριο)
            content = f.read().strip()
            if content:
                return json.loads(content)
    return {'paths': ['', ''], 'max_keep': 30, 'last_backup': '', 'last_status': ''}


def _save(cfg):
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def _is_rclone(path: str) -> bool:
    # rclone paths look like "remote:some/path" — must contain ':' but not start with '/'.
    # Windows local paths (C:\..., C:/...) also contain ':' μετά το drive letter — πρέπει
    # να αποκλειστούν πρώτα, αλλιώς κάθε τοπικό Windows path περνάει λανθασμένα από rclone.
    if re.match(r'^[A-Za-z]:[\\/]', path):
        return False
    return ':' in path and not path.startswith('/')


def get_config():
    return _load()


def save_config(paths: list, max_keep: int = 30, backup_on_exit=None, heartbeat_paths=None):
    try:
        max_keep = int(max_keep)
    except (TypeError, ValueError):
        max_keep = 30
    max_keep = max(1, min(max_keep, 365))

    cfg = _load()
    cfg['paths']    = paths
    cfg['max_keep'] = max_keep
    if backup_on_exit is not None:
        cfg['backup_on_exit'] = bool(backup_on_exit)
    if heartbeat_paths is not None:
        # Προορισμοί ΜΟΝΟ για heartbeat/δικαίωμα (π.χ. δεύτερος NAS) — όχι backup/βάση/PDF. Χωρίς κενά και διπλότυπα.
        hb = []
        for p in heartbeat_paths:
            p = (p or '').strip()
            if p and p not in hb and p not in [x.strip() for x in paths if x]:
                hb.append(p)
        cfg['heartbeat_paths'] = hb
    _save(cfg)
    return cfg


def list_rclone_remotes() -> list:
    try:
        r = subprocess.run([RCLONE_BIN, 'listremotes'], capture_output=True, text=True, timeout=10)
        return [x.strip() for x in r.stdout.splitlines() if x.strip()]
    except Exception:
        return []


def list_remotes_detail() -> list:
    import configparser, sys
    candidates = [
        Path.home() / '.config' / 'rclone' / 'rclone.conf',
    ]
    if sys.platform == 'win32':
        appdata = os.environ.get('APPDATA', '')
        if appdata:
            candidates.insert(0, Path(appdata) / 'rclone' / 'rclone.conf')
    conf_path = next((p for p in candidates if p.exists()), None)
    if conf_path is None:
        return []
    cfg = configparser.ConfigParser()
    cfg.read(str(conf_path))
    result = []
    for name in cfg.sections():
        result.append({
            'name':     name,
            'remote':   name + ':',
            'type':     cfg[name].get('type', '?'),
            'provider': cfg[name].get('provider', ''),
        })
    return result


def delete_remote(name: str) -> dict:
    try:
        r = subprocess.run(
            [RCLONE_BIN, 'config', 'delete', name],
            capture_output=True, text=True, timeout=10
        )
        if r.returncode != 0:
            return {'ok': False, 'error': r.stderr.strip() or r.stdout.strip()}
        return {'ok': True}
    except Exception as e:
        return {'ok': False, 'error': str(e)}


# ── Έλεγχος δικτυακού προορισμού (NAS) ────────────────────────────────────────
# Αν ο NAS δεν απαντά, οι εντολές αρχείων των Windows μπορεί να κολλήσουν πολλή ώρα
# (π.χ. στο backup της εξόδου). Γι' αυτό γίνεται πρώτα σύντομη δοκιμή σύνδεσης SMB.

SMB_PORT = 445
SMB_TIMEOUT = 4  # δευτερόλεπτα


def _network_host(folder: str):
    """Ο server μιας UNC διαδρομής ή αντιστοιχισμένου δίσκου (Z:)· None για τοπικό δίσκο."""
    path = folder.replace('/', '\\')
    if os.name == 'nt' and re.match(r'^[A-Za-z]:', path):
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        size = ctypes.c_ulong(len(buf))
        rc = ctypes.windll.mpr.WNetGetConnectionW(path[:2], buf, ctypes.byref(size))
        if rc not in (0, 1201):  # 1201 = αντιστοιχισμένος αλλά αποσυνδεδεμένος
            return None
        path = buf.value
    if not path.startswith('\\\\') or path.startswith(('\\\\?\\', '\\\\.\\')):
        return None
    return path[2:].split('\\')[0] or None


def _unreachable_error(folder: str):
    """Μήνυμα σφάλματος αν ο δικτυακός προορισμός δεν απαντά, αλλιώς None."""
    host = _network_host(folder)
    if not host:
        return None
    try:
        with socket.create_connection((host, SMB_PORT), timeout=SMB_TIMEOUT):
            return None
    except OSError:
        return f'Ο NAS «{host}» δεν είναι προσβάσιμος — ελέγξτε το δίκτυο ή το Tailscale.'


def _folder_error(folder: str):
    """None αν ο φάκελος υπάρχει και ανοίγει· αλλιώς μήνυμα με τον ΠΡΑΓΜΑΤΙΚΟ λόγο.
    Το Path.exists() επιστρέφει False για ΚΑΘΕ σφάλμα (και άρνηση πρόσβασης), οπότε έλεγε «δεν βρέθηκε»
    ακόμα κι όταν ο φάκελος υπάρχει αλλά δεν ανοίγει (π.χ. εφαρμογή που ξεκίνησε ως διαχειριστής
    δεν βλέπει τις συνδέσεις δικτύου του χρήστη)."""
    try:
        os.stat(folder)
        return None
    except (FileNotFoundError, NotADirectoryError):
        return f'Ο φάκελος «{folder}» δεν βρέθηκε.'
    except PermissionError as e:
        return (f'Δεν επιτρέπεται η πρόσβαση στον φάκελο «{folder}» ({e.strerror or e}). '
                'Αν η εφαρμογή ξεκίνησε ως διαχειριστής, κλείστε την και ξεκινήστε την ως κανονικός χρήστης.')
    except OSError as e:
        return f'Ο φάκελος «{folder}» δεν είναι προσβάσιμος ({e.strerror or e}).'


# ── Αντίγραφα αδειών (PDF) ────────────────────────────────────────────────────
# Πάνε μόνο σε τοπικό φάκελο / NAS, ΠΟΤΕ σε rclone (cloud). Στον προορισμό δεν
# σβήνεται τίποτα: αν αλλάξει ένα PDF, το παλιό μένει με ημερομηνία στο όνομα.

def _same_file(a: Path, b: Path) -> bool:
    # Μέγεθος + ώρα τροποποίησης (το copy2 τη διατηρεί), ώστε να μη διαβάζεται
    # ολόκληρο το αρχείο μέσα από το δίκτυο σε κάθε backup.
    sa, sb = a.stat(), b.stat()
    return sa.st_size == sb.st_size and abs(sa.st_mtime - sb.st_mtime) < 2


def _copy_atomic(src: Path, dest: Path):
    tmp = dest.with_name(dest.name + '.tmp')
    shutil.copy2(src, tmp)
    os.replace(tmp, dest)


def _backup_adeies(folder: Path, ts: str) -> list:
    """Αντιγράφει τα νέα/αλλαγμένα PDF στο <folder>/adeies. Επιστρέφει όσα απέτυχαν."""
    source = DB_PATH.parent / ADEIES_DIR
    if not source.is_dir():
        return []
    failed = []
    for pdf in sorted(source.glob('*.pdf')):
        try:
            target = folder / ADEIES_DIR
            target.mkdir(exist_ok=True)
            dest = target / pdf.name
            if dest.exists():
                if _same_file(pdf, dest):
                    continue
                # Ο προορισμός έχει ΝΕΟΤΕΡΟ αρχείο (π.χ. το ανέβασε άλλος υπολογιστής): δεν το αντικαθιστά το παλιότερο τοπικό.
                if pdf.stat().st_mtime <= dest.stat().st_mtime + 2:
                    continue
                shutil.copy2(dest, target / f'{dest.stem}__{ts}{dest.suffix}')
            _copy_atomic(pdf, dest)
        except OSError:
            failed.append(pdf.name)
    return failed


def _restore_adeies(folder: Path) -> list:
    """Φέρνει πίσω όσα PDF αναφέρει η (μόλις επαναφερμένη) βάση και λείπουν τοπικά.
    Υπάρχοντα τοπικά αρχεία δεν αντικαθίστανται. Επιστρέφει όσα δεν βρέθηκαν."""
    conn = sqlite3.connect(DB_PATH)
    try:
        names = [r[0] for r in conn.execute(
            "SELECT adeia_arxeio FROM adeies WHERE COALESCE(adeia_arxeio,'') <> ''")]
    except sqlite3.OperationalError:
        return []  # παλιά βάση χωρίς τη στήλη
    finally:
        conn.close()

    target = DB_PATH.parent / ADEIES_DIR
    failed = []
    for name in names:
        if os.path.basename(name) != name:
            continue
        src, dst = folder / ADEIES_DIR / name, target / name
        try:
            target.mkdir(exist_ok=True)
            if dst.exists():
                # Υπάρχει τοπικά: αντικαθίσταται ΜΟΝΟ αν το αρχείο της πηγής διαφέρει ΚΑΙ είναι νεότερο (ώρα τροποποίησης,
                # που το copy2 διατηρεί). Το τοπικό κρατιέται στο adeies/_orphans (δεν ανεβαίνει στον NAS).
                if not src.is_file() or _same_file(src, dst) or src.stat().st_mtime <= dst.stat().st_mtime + 2:
                    continue
                keep = target / '_orphans'
                keep.mkdir(exist_ok=True)
                shutil.copy2(dst, keep / f"{dst.stem}__{datetime.now().strftime(TIMESTAMP_FMT)}{dst.suffix}")
            _copy_atomic(src, dst)
        except OSError:
            failed.append(name)
    return failed


# ── Local backup ──────────────────────────────────────────────────────────────

def _host_tag() -> str:
    """Όνομα υπολογιστή για τα ονόματα των backup (μόνο [A-Za-z0-9-], έως 20 χαρακτήρες)· κενό αν δεν βγαίνει."""
    try:
        return re.sub(r'[^0-9A-Za-z\-]', '', socket.gethostname())[:20]
    except Exception:
        return ''


def _dest_name(ts: str, reason: str = None) -> str:
    """Ονομασία αρχείου backup: `expvault_backup_<ώρα>[_<υπολογιστής>][_<λόγος>].db`.
    Ο λόγος (π.χ. 'annual', 'adeia1', 'adeia2', 'close-…') ξεχωρίζει γιατί τρέχει το backup·
    ο υπολογιστής δείχνει από πού έγινε (χρήσιμο όταν πολλοί γράφουν στον ίδιο NAS).
    Η ώρα μένει πρώτη, ώστε η ταξινόμηση κατά όνομα να παραμένει χρονολογική."""
    parts = [ts]
    host = _host_tag()
    if host:
        parts.append(host)
    if reason:
        parts.append(reason)
    return f'{PREFIX}{"_".join(parts)}{EXT}'


def _is_protected(name: str) -> bool:
    """Backups που δεν σβήνονται ποτέ από το κυλιόμενο όριο: κλεισίματος περιόδου (`_close-…`) και ετήσια (`_annual`)."""
    return '_close-' in name or name[:-len(EXT)].endswith('_annual')


def _do_local_backup(folder: str, max_keep: int, reason: str = None) -> dict:
    error = _unreachable_error(folder)
    if error:
        return {'ok': False, 'error': error, 'folder': folder}

    p = Path(folder)
    try:
        p.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        return {'ok': False, 'error': str(e), 'folder': folder}

    ts   = datetime.now().strftime(TIMESTAMP_FMT)
    dest = p / _dest_name(ts, reason)
    try:
        shutil.copy2(DB_PATH, dest)
    except Exception as e:
        return {'ok': False, 'error': str(e), 'folder': folder}

    # Τα backups κλεισίματος περιόδου (`_close-…`) και τα ετήσια (`_annual`) δεν σβήνονται ποτέ από το κυλιόμενο όριο
    backups = sorted(b for b in p.glob(f'{PREFIX}*{EXT}') if not _is_protected(b.name))
    for old in backups[:-max_keep]:
        try:
            old.unlink()
        except Exception:
            pass

    result = {'ok': True, 'path': str(dest), 'folder': folder}
    failed = _backup_adeies(p, ts)
    if failed:
        result['warning'] = f'Δεν αντιγράφηκαν στο {folder} τα αντίγραφα αδειών: {", ".join(failed)}'
    return result


def _list_local_backups(folder: str) -> list:
    error = _unreachable_error(folder)
    if error:
        raise OSError(error)
    p = Path(folder)
    if not p.exists():
        return []
    result = []
    for f in sorted(p.glob(f'{PREFIX}*{EXT}'), reverse=True):
        m = re.search(r'(\d{8}_\d{6})', f.name)
        if m:
            ts = datetime.strptime(m.group(1), TIMESTAMP_FMT)
            result.append({
                'name':    f.name,
                'path':    str(f),
                'ts':      ts.strftime('%d/%m/%Y %H:%M:%S'),
                'size_kb': round(f.stat().st_size / 1024, 1),
            })
    return result


# ── rclone backup ─────────────────────────────────────────────────────────────

def _do_rclone_backup(remote: str, max_keep: int, reason: str = None) -> dict:
    ts   = datetime.now().strftime(TIMESTAMP_FMT)
    dest = f"{remote.rstrip('/')}/{_dest_name(ts, reason)}"
    try:
        r = subprocess.run(
            [RCLONE_BIN, 'copyto', str(DB_PATH), dest],
            capture_output=True, text=True, timeout=120
        )
        if r.returncode != 0:
            return {'ok': False, 'error': r.stderr.strip() or r.stdout.strip(), 'folder': remote}
    except subprocess.TimeoutExpired:
        return {'ok': False, 'error': 'Timeout (120s)', 'folder': remote}
    except FileNotFoundError:
        return {'ok': False, 'error': 'rclone δεν βρέθηκε στο σύστημα', 'folder': remote}
    except Exception as e:
        return {'ok': False, 'error': str(e), 'folder': remote}

    # Prune oldest beyond max_keep
    try:
        ls = subprocess.run(
            [RCLONE_BIN, 'lsjson', remote, '--include', f'{PREFIX}*{EXT}'],
            capture_output=True, text=True, timeout=60
        )
        if ls.returncode == 0:
            files = sorted((x for x in json.loads(ls.stdout or '[]') if not _is_protected(x['Name'])),
                           key=lambda x: x['Name'])
            for old in files[:-max_keep]:
                subprocess.run(
                    [RCLONE_BIN, 'deletefile', f"{remote.rstrip('/')}/{old['Name']}"],
                    capture_output=True, timeout=30
                )
    except Exception:
        pass

    return {'ok': True, 'path': dest, 'folder': remote}


def _list_rclone_backups(remote: str) -> list:
    try:
        r = subprocess.run(
            [RCLONE_BIN, 'lsjson', remote, '--include', f'{PREFIX}*{EXT}'],
            capture_output=True, text=True, timeout=60
        )
        if r.returncode != 0:
            return []
        files = sorted(json.loads(r.stdout or '[]'), key=lambda x: x['Name'], reverse=True)
        result = []
        for f in files:
            m = re.search(r'(\d{8}_\d{6})', f['Name'])
            if m:
                ts = datetime.strptime(m.group(1), TIMESTAMP_FMT)
                result.append({
                    'name':    f['Name'],
                    'path':    f"{remote.rstrip('/')}/{f['Name']}",
                    'ts':      ts.strftime('%d/%m/%Y %H:%M:%S'),
                    'size_kb': round(f.get('Size', 0) / 1024, 1),
                })
        return result
    except Exception:
        return []


# ── Public API ────────────────────────────────────────────────────────────────

def do_backup(folder: str, max_keep: int = 30, reason: str = None) -> dict:
    if _is_rclone(folder):
        return _do_rclone_backup(folder, max_keep, reason)
    return _do_local_backup(folder, max_keep, reason)


def list_backups(folder: str) -> list:
    if _is_rclone(folder):
        return _list_rclone_backups(folder)
    return _list_local_backups(folder)


def _known_backup_paths() -> set:
    """Τα backup paths που η ίδια η εφαρμογή βλέπει μέσα στα configured backup
    paths — defense-in-depth ώστε το restore_backup να μην δέχεται αυθαίρετο
    path (π.χ. αν κάποιος καταφέρει να καλέσει απευθείας το IPC με δικό του
    payload), μόνο ό,τι η ίδια η εφαρμογή ήδη έδειξε ως δικό της backup."""
    cfg = _load()
    known = set()
    for folder in [p for p in cfg.get('paths', []) if p]:
        try:
            for b in list_backups(folder):
                known.add(b['path'])
        except OSError:
            continue  # ένας NAS εκτός δεν εμποδίζει restore από τον άλλο προορισμό
    return known


def _validate_sqlite_file(path: str) -> tuple:
    """PRAGMA integrity_check πάνω στο υποψήφιο αρχείο πριν εφαρμοστεί ως restore."""
    try:
        conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        try:
            row = conn.execute('PRAGMA integrity_check').fetchone()
            if not row or row[0] != 'ok':
                return False, 'Το αρχείο απέτυχε στον έλεγχο ακεραιότητας SQLite (integrity_check)'
            return True, ''
        finally:
            conn.close()
    except sqlite3.Error as e:
        return False, f'Μη έγκυρο αρχείο βάσης SQLite: {e}'


def restore_preview(path: str) -> dict:
    """Πριν την επαναφορά: πλήθη γραμμών (υλικά/κινήσεις) του αντιγράφου και της τρέχουσας βάσης, ώστε ο χειριστής να δει
    τι θα χάσει. Μόνο ανάγνωση. Για rclone remote δεν κατεβάζεται το αρχείο — χωρίς πλήθη."""
    if not _is_rclone(path):
        error = _unreachable_error(path)
        if error:
            return {'ok': False, 'error': error}
    if path not in _known_backup_paths():
        return {'ok': False, 'error': 'Μη αναγνωρισμένο backup path.'}
    try:
        import dbsync
    except Exception:
        return {'ok': True, 'counts': None, 'current': None}
    if _is_rclone(path) or not dbsync.GUARD_TABLES:
        return {'ok': True, 'counts': None, 'current': None}
    valid, err = _validate_sqlite_file(path)
    if not valid:
        return {'ok': False, 'error': err}
    import tempfile
    tmp_path = None
    try:
        # Αντίγραφο σε τοπικό προσωρινό αρχείο: το dbsync._counts ανοίγει με file: URI και αποτυγχάνει σε UNC (\\NAS\…)
        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as tmp:
            tmp_path = tmp.name
        shutil.copyfile(path, tmp_path)
        current = dbsync._counts(str(DB_PATH)) if DB_PATH.exists() else None
        return {'ok': True, 'counts': dbsync._counts(tmp_path), 'current': current}
    except Exception as e:
        return {'ok': True, 'counts': None, 'current': None, 'note': str(e)}
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


SAFETY_PREFIXES = {'prerestore': 'expvault_prerestore_', 'presync': 'expvault_presync_'}


def list_safety_copies() -> list:
    """Αντίγραφα ασφαλείας που φτιάχνει η εφαρμογή στο φάκελο δεδομένων πριν επαναφορά (prerestore) ή φόρτωση νεότερης
    βάσης NAS (presync). Πιο πρόσφατο πρώτο (το όνομα έχει ημερομηνία/ώρα)."""
    out = []
    for kind, prefix in SAFETY_PREFIXES.items():
        for p in sorted(DB_PATH.parent.glob(prefix + '*' + EXT), reverse=True):
            try:
                out.append({'kind': kind, 'name': p.name, 'size': p.stat().st_size})
            except OSError:
                pass
    return out


def prune_safety_copies(keep: int = 5) -> dict:
    """Διαγράφει τα παλαιότερα prerestore/presync και κρατά τα `keep` πιο πρόσφατα κάθε είδους. Δεν αγγίζει τίποτα άλλο."""
    try:
        keep = max(1, int(keep))
    except (TypeError, ValueError):
        keep = 5
    deleted, kept = [], 0
    for kind in SAFETY_PREFIXES:
        files = [c for c in list_safety_copies() if c['kind'] == kind]
        kept += len(files[:keep])
        for c in files[keep:]:
            try:
                (DB_PATH.parent / c['name']).unlink()
                deleted.append(c['name'])
            except OSError:
                pass
    return {'deleted': deleted, 'kept': kept}


def restore_backup(path: str) -> dict:
    if not _is_rclone(path):
        error = _unreachable_error(path)
        if error:
            return {'ok': False, 'error': error}
    if path not in _known_backup_paths():
        return {'ok': False, 'error': 'Μη αναγνωρισμένο backup path — επιτρέπεται restore μόνο από τα configured backup paths.'}

    import tempfile
    tmp_path = None
    try:
        if _is_rclone(path):
            with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as tmp:
                tmp_path = tmp.name
            r = subprocess.run(
                [RCLONE_BIN, 'copyto', path, tmp_path],
                capture_output=True, text=True, timeout=120
            )
            if r.returncode != 0:
                return {'ok': False, 'error': r.stderr.strip() or r.stdout.strip()}
            source_path = tmp_path
        else:
            source_path = path

        valid, err = _validate_sqlite_file(source_path)
        if not valid:
            return {'ok': False, 'error': err}

        # Auto-snapshot της τρέχουσας βάσης πριν το restore, δίχτυ ασφαλείας
        # αν το restore αποδειχτεί λάθος επιλογή αρχείου.
        if DB_PATH.exists():
            ts = datetime.now().strftime(TIMESTAMP_FMT)
            shutil.copy2(DB_PATH, DB_PATH.parent / f'expvault_prerestore_{ts}{EXT}')

        # Atomic αντικατάσταση: γράφε σε temp δίπλα στο DB_PATH, μετά os.replace().
        tmp_dest = DB_PATH.parent / f'.{DB_PATH.name}.tmp_restore'
        shutil.copy2(source_path, tmp_dest)
        os.replace(tmp_dest, DB_PATH)

        if not _is_rclone(path):
            failed = _restore_adeies(Path(path).parent)
            if failed:
                return {'ok': True, 'warning': 'Η βάση επανήλθε, αλλά δεν βρέθηκαν τα αντίγραφα αδειών: '
                                               + ', '.join(failed)}
        return {'ok': True}
    except Exception as e:
        return {'ok': False, 'error': str(e)}
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


def _db_is_blank() -> bool:
    """True αν η τρέχουσα βάση είναι κενή (όλοι οι GUARD_TABLES άδειοι) — π.χ. νέα εγκατάσταση πριν τραβήξει τη βάση του NAS."""
    try:
        import dbsync          # εδώ (όχι στην κορυφή): το dbsync εισάγει το backup
        return dbsync._is_blank()
    except Exception:
        return False


def run_all_backups(reason: str = None) -> dict:
    if _db_is_blank():
        # Backup κενής βάσης δεν έχει αξία (και το ετήσιο προστατεύεται για πάντα από το κυλιόμενο όριο)·
        # το ετήσιο ξαναδοκιμάζει στην επόμενη εκκίνηση, όταν υπάρχουν δεδομένα.
        return {'ok': False, 'skipped': True, 'blank': True, 'results': [],
                'error': 'Η βάση είναι κενή — δεν παίρνεται backup.'}
    cfg      = _load()
    paths    = [p for p in cfg.get('paths', []) if p]
    max_keep = cfg.get('max_keep', 30)

    if not paths:
        return {'ok': False, 'error': 'Δεν έχουν οριστεί φάκελοι backup', 'results': []}

    results = []
    any_ok  = False
    for p in paths:
        r = do_backup(p, max_keep, reason)
        results.append(r)
        if r['ok']:
            any_ok = True

    ts = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
    cfg['last_backup'] = ts
    cfg['last_status'] = 'ok' if any_ok else 'error'
    _save(cfg)

    return {'ok': any_ok, 'results': results, 'last_backup': ts}


# ── Startup-triggered backups: ετήσιο (ημερολογιακό) + ανά άδεια (event-driven) ──

def check_annual_backup() -> dict:
    """Τρέχει backup αν πέρασε >=365 μέρες από το τελευταίο ετήσιο (ή ποτέ δεν έτρεξε).
    Ελέγχεται στην εκκίνηση της εφαρμογής — δεν υπάρχει scheduler/cron, οπότε αν η
    εφαρμογή μείνει κλειστή πάνω από ένα χρόνο το backup απλώς καθυστερεί μέχρι το
    επόμενο άνοιγμα."""
    cfg  = _load()
    last = cfg.get('last_annual_backup', '')
    if last:
        try:
            if (datetime.now() - datetime.strptime(last, '%Y-%m-%d')).days < 365:
                return {'ran': False}
        except ValueError:
            pass  # άκυρη/παλιά τιμή -> τρέχει σαν να μην είχε ξανατρέξει

    result = run_all_backups(reason='annual')
    if not result['ok']:
        return {'ran': False, 'error': result.get('error')}

    cfg = _load()
    cfg['last_annual_backup'] = datetime.now().strftime('%Y-%m-%d')
    _save(cfg)
    return {'ran': True, 'result': result}


def check_adeia_backups(alerts_level1: list, alerts_level2: list) -> dict:
    """alerts_level1/alerts_level2: αποτέλεσμα του database.get_adeia_low_balance_alerts()
    με threshold_multiplier=3.0 και =1.0 αντίστοιχα. Backup #1 (χωρίς toast) όταν μπει
    στο level1, backup #2 (με toast — επιστρέφεται στο 'notify') όταν μπει στο level2.

    Μία φορά ανά (adeia_id, nomiki_katigoria) όσο παραμένει σε alert: μόλις το υπόλοιπο
    ξαναανέβει πάνω από level1 (3x μέσο όρο) — είτε από νέα ΕΠΙΣΤΡΟΦΗ είτε από αύξηση
    εγκεκριμένης ποσότητας — ο marker καθαρίζεται μόνος του, οπότε αν ξαναμπεί αργότερα
    σε alert (νέες αγορές, ή μείωση της έγκρισης) ξανατρέχει κανονικά."""
    cfg   = _load()
    state = dict(cfg.get('adeia_backup_state', {}))

    current = {f"{a['adeia_id']}:{a['nomiki_katigoria']}": a for a in alerts_level1}
    level2_keys = {f"{a['adeia_id']}:{a['nomiki_katigoria']}" for a in alerts_level2}

    notify = []
    changed = False

    for key in list(state.keys()):
        if key not in current:
            del state[key]
            changed = True

    for key, a in current.items():
        entry = state.get(key, {'backup1_done': False, 'backup2_done': False})
        is_level2 = key in level2_keys
        needs_run = (is_level2 and not entry.get('backup2_done')) or \
                    (not is_level2 and not entry.get('backup1_done'))

        if needs_run:
            result = run_all_backups(reason='adeia2' if is_level2 else 'adeia1')
            if result['ok']:
                entry['backup1_done'] = True
                if is_level2:
                    entry['backup2_done'] = True
                    notify.append(a)
            changed = True

        state[key] = entry

    if changed:
        cfg = _load()
        cfg['adeia_backup_state'] = state
        _save(cfg)

    return {'notify': notify}
