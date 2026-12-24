"""
bridge.py — Python IPC bridge για ExpVault
Διαβάζει JSON commands από stdin, εκτελεί, γράφει JSON response στο stdout.
"""
import sys
import io
import json
import os
import traceback

# UTF-8 για stdin/stdout/stderr — κρίσιμο στα Windows όπου το frozen exe
# διαφορετικά διαβάζει/γράφει με το locale codepage του συστήματος
# (π.χ. cp1252) αντί για UTF-8, αλλοιώνοντας κάθε ελληνικό κείμενο.
if hasattr(sys.stdin, 'buffer'):
    sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding='utf-8', errors='replace')
if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                   errors='replace', line_buffering=True)
if hasattr(sys.stderr, 'buffer'):
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8',
                                   errors='replace', line_buffering=True)

# Σε packaged mode, EXPVAULT_DATA_DIR δείχνει στο %APPDATA%/ExpVault
# Σε dev mode, χρησιμοποιούμε τον φάκελο δίπλα στο bridge.py
_data_dir = os.environ.get(
    'EXPVAULT_DATA_DIR',
    os.path.dirname(os.path.abspath(sys.executable if getattr(sys, 'frozen', False) else __file__))
)
os.makedirs(_data_dir, exist_ok=True)
DB_PATH = os.path.join(_data_dir, 'expvault.db')

import database
database.DB_NAME = DB_PATH
database.init_db()

import pdf_parser
import importlib
import exports
import backup
import adeia_files
import presence
import lease
import dbsync

# Προστασία κενής/αποκομμένης βάσης στο dbsync (κοινός κώδικας με το InvoiceBook — οι ρυθμίσεις ανά εφαρμογή μπαίνουν εδώ).
# Το ExpVault+ δεν έχει πίνακα εκδόσεων σχήματος, άρα δεν ορίζεται SCHEMA_CHECK.
dbsync.GUARD_TABLES = ('ylika', 'kiniseis')

# Ίδια συμπεριφορά με το InvoiceBook: το δικαίωμα καταχώρησης ΔΕΝ λήγει αυτόματα (μένει στον κάτοχο μέχρι κλείσιμο
# ή παράδοση), και στο κλείσιμο αποτυχία ανεβάσματος της βάσης (ή σύγκρουση) = το δικαίωμα δεν αφήνεται.
lease.AUTO_EXPIRE = False
lease.RELEASE_REQUIRES_UPLOAD = True

# Δικαίωμα καταχώρησης: όταν ο υπολογιστής ΔΕΝ το έχει (μόνο προβολή) επιτρέπονται μόνο οι εντολές
# ανάγνωσης και όσες δεν αγγίζουν τη βάση. Fail-closed: κάθε εντολή που δεν αναγνωρίζεται ως
# ανάγνωση απορρίπτεται, ώστε μια νέα εντολή εγγραφής να μην παρακάμπτει σιωπηλά τον έλεγχο.
_READ_PREFIXES = ('get_', 'list_', 'check_', 'export_', 'parse_', 'extract_', 'compare_',
                  'preview_', 'build_and_preview_')
_ALWAYS_ALLOWED = {'whoami', 'send_heartbeat', 'save_backup_config', 'run_backup', 'delete_remote',
                   'lease_tick', 'lease_status', 'lease_acquire', 'lease_takeover', 'lease_release',
                   'lease_request_takeover', 'lease_poll', 'lease_close_prepare', 'lease_handover_answer', 'lease_give_up', 'lease_hand_now',
                   'sync_load', 'sync_push_force'}


def _blocked_in_view_only(cmd):
    if cmd in _ALWAYS_ALLOWED or cmd.startswith(_READ_PREFIXES):
        return False
    return not lease.can_write()


def _view_only_message():
    st = lease.get_status()
    if st['mode'] == 'other' and st['holder']:
        return f"Μόνο προβολή — το δικαίωμα καταχώρησης το έχει ο {st['holder']}. Η αλλαγή δεν έγινε."
    if st['mode'] == 'unknown':
        return 'Μόνο προβολή — κανένας προορισμός (NAS/cloud) δεν απαντά και δεν μπορώ να επαληθεύσω ότι δεν γράφει άλλος. Η αλλαγή δεν έγινε.'
    return 'Μόνο προβολή — δεν έχεις το δικαίωμα καταχώρησης. Η αλλαγή δεν έγινε.'


def _int_id(payload, key='id'):
    """Επιβεβαιώνει θετικό ακέραιο πριν φτάσει σε destructive delete εντολή —
    defense-in-depth έναντι type confusion από τον caller."""
    try:
        val = int(payload.get(key))
    except (TypeError, ValueError):
        raise ValueError(f"Μη έγκυρο {key}: αναμένεται ακέραιος")
    if val <= 0:
        raise ValueError(f"Μη έγκυρο {key}: αναμένεται θετικός ακέραιος")
    return val

def handle(cmd, payload):
    if _blocked_in_view_only(cmd):
        raise ValueError(_view_only_message())

    # ── ΥΛΙΚΑ ────────────────────────────────────────────────────────────────
    if cmd == 'get_ylika':
        return database.get_all_ylika()

    if cmd == 'add_yliko':
        database.add_yliko(payload['onoma'], payload.get('diatomi_mm'),
                           payload['monada_metrisis'], payload.get('paratirishis'), payload.get('export_group'), payload.get('export_subgroup'), payload.get('nomiki_katigoria'))
        return {'ok': True}

    if cmd == 'update_yliko':
        database.update_yliko(payload['id'], payload['onoma'], payload.get('diatomi_mm'),
                              payload['monada_metrisis'], payload.get('paratirishis'), payload.get('export_group'), payload.get('export_subgroup'), payload.get('nomiki_katigoria'))
        return {'ok': True}

    if cmd == 'delete_yliko':
        database.delete_yliko(_int_id(payload))
        return {'ok': True}

    # ── ΠΡΟΜΗΘΕΥΤΕΣ ──────────────────────────────────────────────────────────
    if cmd == 'get_promitheftes':
        return database.get_all_promitheftes()

    if cmd == 'add_promitheftis':
        database.add_promitheftis(payload['onoma'], payload.get('syntomografia'))
        return {'ok': True}

    if cmd == 'update_promitheftis':
        database.update_promitheftis(payload['id'], payload['onoma'], payload.get('syntomografia'))
        return {'ok': True}

    if cmd == 'delete_promitheftis':
        database.delete_promitheftis(_int_id(payload))
        return {'ok': True}

    # ── ΑΔΕΙΕΣ ───────────────────────────────────────────────────────────────
    if cmd == 'get_adeies':
        return database.get_all_adeies()

    if cmd == 'add_adeia':
        new_id = database.add_adeia(payload['arithmos_adeias'], payload.get('perigrafi'),
                                    payload.get('syntomografia_ekdousas'),
                                    payload.get('imerominia_ekdosis'), payload.get('imerominia_lixis'),
                                    payload.get('imerominia_enimerosis'))
        return {'ok': True, 'id': new_id}

    if cmd == 'update_adeia':
        database.update_adeia(payload['id'], payload['arithmos_adeias'], payload.get('perigrafi'),
                              payload.get('syntomografia_ekdousas'),
                              payload.get('imerominia_ekdosis'), payload.get('imerominia_lixis'),
                              payload.get('imerominia_enimerosis'))
        return {'ok': True}

    if cmd == 'get_adeia_ylika':
        return database.get_adeia_ylika(payload['adeia_id'])

    if cmd == 'get_adeies_ypoloipa':
        return database.get_adeies_ypoloipa()

    if cmd == 'get_adeia_katigoria_remaining':
        return database.get_adeia_katigoria_remaining(payload['adeia_id'], payload['nomiki_katigoria']) or {}

    if cmd == 'check_adeia_thresholds':
        return database.get_adeia_low_balance_alerts()

    if cmd == 'set_adeia_katigoria':
        database.set_adeia_katigoria(payload['adeia_id'], payload['nomiki_katigoria'], float(payload['egekrimeni_posotita']))
        return {'ok': True}

    if cmd == 'delete_adeia_yliko':
        database.delete_adeia_yliko(_int_id(payload))
        return {'ok': True}

    if cmd == 'attach_adeia_file':
        return adeia_files.attach(_int_id({'id': payload['adeia_id']}), payload['source_path'])

    if cmd == 'get_adeia_file':
        return adeia_files.get(_int_id({'id': payload['adeia_id']}))

    if cmd == 'get_restore_preview':
        return backup.restore_preview(payload['path'])

    if cmd == 'list_safety_copies':
        return backup.list_safety_copies()

    if cmd == 'prune_safety_copies':
        return backup.prune_safety_copies(payload.get('keep', 5))

    if cmd == 'list_orphan_adeia_files':
        return adeia_files.list_orphans()

    if cmd == 'quarantine_orphan_adeia_files':
        return adeia_files.quarantine_orphans()

    if cmd == 'remove_adeia_file':
        return adeia_files.remove(_int_id({'id': payload['adeia_id']}))

    if cmd == 'delete_adeia':
        _id = _int_id(payload)
        _old_file = database.get_adeia_arxeio(_id)   # πριν σβηστεί η γραμμή
        database.delete_adeia(_id)
        adeia_files.remove_by_name(_old_file)  # μόνο αν η διαγραφή πέτυχε (αλλιώς το delete_adeia σηκώνει εξαίρεση)
        return {'ok': True}

    # ── ΚΙΝΗΣΕΙΣ ─────────────────────────────────────────────────────────────
    if cmd == 'get_kiniseis':
        return database.get_kiniseis(
            yliko_id=payload.get('yliko_id'),
            apo=payload.get('apo'),
            eos=payload.get('eos'),
            tipos=payload.get('tipos'),
            adeia_id=payload.get('adeia_id'),
            include_closed=bool(payload.get('include_closed'))
        )

    if cmd == 'add_kinisi':
        database.add_kinisi(
            payload['imerominia'], payload['tipos'], payload['yliko_id'],
            float(payload['posotita']), payload.get('arithmos_parstatikos'),
            payload.get('adeia_id'), payload.get('promitheftis_id'),
            payload.get('paratirishis'), payload.get('ypografi'),
            agora_ref=payload.get('agora_ref'),
            export_id=payload.get('export_id'), source_ref=payload.get('source_ref')
        )
        result = {'ok': True}
        if payload.get('adeia_id'):
            alerts = database.get_adeia_low_balance_alerts(adeia_id=payload['adeia_id'])
            if alerts:
                result['adeia_alerts'] = alerts
        return result

    if cmd == 'update_kinisi':
        database.update_kinisi(
            payload['id'], payload['imerominia'], payload['tipos'],
            payload['yliko_id'], float(payload['posotita']),
            payload.get('arithmos_parstatikos'), payload.get('adeia_id'),
            payload.get('promitheftis_id'), payload.get('paratirishis'),
            payload.get('ypografi'), agora_ref=payload.get('agora_ref')
        )
        return {'ok': True}

    if cmd == 'update_agora_ref':
        database.update_agora_ref(payload['arithmos_parstatikos'], payload['agora_ref'])
        return {'ok': True}

    if cmd == 'delete_kinisi':
        database.delete_kinisi(_int_id(payload))
        return {'ok': True}

    if cmd == 'batch_update_parstatiko':
        n = database.batch_update_parstatiko(
            payload['old_parst'],
            payload.get('new_parst'),
            payload.get('new_date'),
            new_adeia_id=payload.get('new_adeia_id'),
            new_promitheftis_id=payload.get('new_promitheftis_id'),
            new_agora_ref=payload.get('new_agora_ref'),
        )
        return {'ok': True, 'updated': n}

    # ── ΑΠΟΘΕΜΑΤΑ ────────────────────────────────────────────────────────────
    if cmd == 'get_apothemates':
        return database.get_apothemates()

    # ── ΥΠΟΛΟΓΙΣΜΟΣ ──────────────────────────────────────────────────────────
    if cmd == 'save_ypologismos':
        yid = database.save_ypologismos(
            payload['parstatiko_agoras'], payload['imerominia_agoras'],
            payload['senario'], payload['grammes']
        )
        return {'ok': True, 'id': yid}

    if cmd == 'get_ypologismos':
        return database.get_ypologismos(payload['parstatiko_agoras']) or {}

    if cmd == 'delete_ypologismos':
        database.delete_ypologismos(payload['parstatiko_agoras'])
        return {'ok': True}

    if cmd == 'compare_ypologismos':
        return database.compare_ypologismos_with_vivlio(payload['parstatiko_agoras'])

    # ── ΕΛΕΓΧΟΣ ΠΑΡΑΣΤΑΤΙΚΟΥ ─────────────────────────────────────────────────
    if cmd == 'check_parstatiko':
        return database.check_parstatiko_exists(payload.get('arithmos_parstatikos'))

    if cmd == 'get_agores_with_pending_epistrofes':
        return database.get_agores_with_pending_epistrofes()

    if cmd == 'assign_epistrofi_parstatiko':
        n = database.assign_epistrofi_parstatiko(
            payload['agora_ref'], payload['new_parstatiko'], payload.get('new_date')
        )
        return {'ok': True, 'updated': n}

    if cmd == 'get_epistrofes_without_parstatiko':
        return database.get_epistrofes_without_parstatiko(payload['agora_ref'])

    if cmd == 'get_kiniseis_by_parstatiko_yliko':
        return database.get_kiniseis_by_parstatiko_yliko(
            payload['arithmos_parstatikos'], payload['yliko_id']
        )

    if cmd == 'delete_kiniseis_by_parstatiko':
        database.delete_kiniseis_by_parstatiko(payload.get('arithmos_parstatikos'))
        return {'ok': True}

    if cmd == 'delete_parstatiko_with_related':
        database.delete_parstatiko_with_related(
            payload['arithmos_parstatikos'],
            include_agora_ref=payload.get('include_agora_ref', True)
        )
        return {'ok': True}

    # ── ΕΛΕΓΧΟΣ ΕΚΚΡΕΜΟΤΗΤΑΣ ─────────────────────────────────────────────────
    if cmd == 'check_ekkremotita':
        return database.check_ekkremotita(
            payload.get('yliko_id'),
            payload.get('imerominia'),
            payload.get('parstatiko')
        )

    if cmd == 'get_last_eisagogi_parstatiko':
        return database.get_last_eisagogi_parstatiko()

    # ── PDF PARSER ────────────────────────────────────────────────────────────
    if cmd == 'parse_pdf':
        result = pdf_parser.parse_pdf(payload['path'])
        # Αν ο built-in parser δεν βρήκε υλικά, δοκίμασε τα αποθηκευμένα πρότυπα
        if not result['suggested'].get('grammes'):
            import pdf_templates
            tpl_result = pdf_templates.try_parse_with_templates(result['raw_text'])
            if tpl_result:
                result['suggested'].update(tpl_result)
                result['template_used'] = tpl_result.get('template_used', '')
        return {'ok': True, **result}

    if cmd == 'parse_import_data':
        import import_data
        path = payload['path']
        if os.path.isdir(path):
            items, errors = import_data.parse_folder(path)
        elif path.lower().endswith('.zip'):
            items, errors = import_data.parse_zip(path)
        else:
            items, errors = import_data.parse_single_file(path), []
        return {'ok': True, 'items': items, 'errors': errors}

    # ── PDF TEMPLATES ─────────────────────────────────────────────────────────
    if cmd == 'extract_pdf_text':
        raw_text = pdf_parser.extract_text_from_pdf(payload['path'])
        return {'ok': True, 'raw_text': raw_text}

    if cmd == 'list_pdf_templates':
        import pdf_templates
        return {'ok': True, 'templates': pdf_templates.list_templates_with_builtins()}

    if cmd == 'delete_pdf_template':
        import pdf_templates
        pdf_templates.delete_template(_int_id(payload))
        return {'ok': True}

    if cmd == 'preview_pdf_template':
        import pdf_templates
        result = pdf_templates.preview_pattern(
            payload['raw_text'],
            payload['item_pattern'],
            payload.get('parstatiko_pattern'),
            payload.get('imerominia_pattern'),
            payload.get('adeia_pattern'),
            payload.get('ekdousa_archi_pattern'),
            payload.get('promitheftis_pattern'),
            payload.get('tipos_keyword'),
        )
        return {'ok': True, **result}

    if cmd == 'save_pdf_template':
        import pdf_templates
        tid = pdf_templates.save_template(
            payload['name'],
            payload['item_pattern'],
            payload.get('parstatiko_pattern'),
            payload.get('imerominia_pattern'),
            payload.get('adeia_pattern'),
            payload.get('ekdousa_archi_pattern'),
            payload.get('promitheftis_pattern'),
            payload.get('tipos_keyword'),
            payload.get('match_keyword'),
        )
        return {'ok': True, 'id': tid}

    if cmd == 'export_pdf_templates':
        import pdf_templates
        count = pdf_templates.export_to_file(payload['path'])
        return {'ok': True, 'count': count}

    if cmd == 'import_pdf_templates':
        import pdf_templates
        result = pdf_templates.import_from_file(payload['path'])
        return {'ok': True, **result}

    if cmd == 'build_and_preview_pdf_template':
        import pdf_templates
        patterns = {}
        errors = []

        # Item pattern (onoma + posotita + optional monada)
        try:
            isel = payload['item_selection']
            patterns['item_pattern'] = pdf_templates.build_item_pattern(
                isel['line'],
                tuple(isel['onoma_range']),
                tuple(isel['posotita_range']),
                tuple(isel['monada_range']) if isel.get('monada_range') else None,
            )
        except Exception as e:
            errors.append(f'Γραμμή υλικού: {e}')
            patterns['item_pattern'] = ''

        # Header patterns
        raw_lines = payload.get('raw_text', '').split('\n')
        for field, pat_key in [
            ('parstatiko',    'parstatiko_pattern'),
            ('imerominia',    'imerominia_pattern'),
            ('adeia',         'adeia_pattern'),
            ('ekdousa_archi', 'ekdousa_archi_pattern'),
            ('promitheftis',  'promitheftis_pattern'),
        ]:
            sel = payload.get(f'{field}_selection')
            if sel:
                try:
                    # Βρίσκω την επόμενη γραμμή για context όταν η τιμή είναι μόνη
                    sel_line = sel['line'].strip()
                    next_ln = ''
                    for i, l in enumerate(raw_lines):
                        if l.strip() == sel_line:
                            if i + 1 < len(raw_lines):
                                next_ln = raw_lines[i + 1].strip()
                            break
                    patterns[pat_key] = pdf_templates.build_header_pattern(
                        sel['line'], tuple(sel['value_range']), next_line=next_ln
                    )
                except Exception as e:
                    errors.append(f'{field}: {e}')
                    patterns[pat_key] = None
            else:
                patterns[pat_key] = None

        patterns['tipos_keyword'] = payload.get('tipos_keyword') or None
        patterns['match_keyword'] = (payload.get('match_keyword') or '').strip() or None

        preview = {}
        if patterns.get('item_pattern') and payload.get('raw_text'):
            preview = pdf_templates.preview_pattern(payload['raw_text'], **patterns)

        return {'ok': True, 'patterns': patterns, 'preview': preview, 'errors': errors}

    if cmd == 'export_ypologismos_pdf':
        pdf = exports.export_ypologismos_pdf(
            payload['parstatiko_agoras'], payload['senario'], payload['grammes']
        )
        with open(payload['out_path'], 'wb') as f: f.write(pdf)
        return {'ok': True}

    # ── EXPORT PDF ────────────────────────────────────────────────────────────
    if cmd in ('export_pdf', 'export_excel', 'export_docx'):
        importlib.reload(exports)
    if cmd == 'export_pdf':
        kiniseis = database.get_kiniseis(
            yliko_id=payload.get('yliko_id'),
            apo=payload.get('apo'),
            eos=payload.get('eos'),
            adeia_id=payload.get('adeia_id'),
            include_closed=True
        )
        _mod = importlib.import_module('exports'); importlib.reload(_mod)
        try:
            data = _mod.export_pdf(kiniseis, payload.get('yliko_label','Όλα'), payload.get('period_label','—'), payload.get('font','iosevka'), payload.get('nonel_mode','detail'), payload.get('cover_page', False), payload.get('blank_pages', 0))
        except Exception as _e:
            import sys, traceback
            traceback.print_exc(file=sys.stderr)
            raise
        out_path = payload['out_path']
        with open(out_path, 'wb') as f:
            f.write(data)
        return {'ok': True, 'path': out_path}

    # ── EXPORT EXCEL ──────────────────────────────────────────────────────────
    if cmd == 'export_excel':
        kiniseis = database.get_kiniseis(
            yliko_id=payload.get('yliko_id'),
            apo=payload.get('apo'),
            eos=payload.get('eos'),
            adeia_id=payload.get('adeia_id'),
            include_closed=True
        )
        data = exports.export_excel(kiniseis, payload.get('yliko_label','Όλα'), payload.get('period_label','—'), payload.get('nonel_mode','detail'))
        out_path = payload['out_path']
        with open(out_path, 'wb') as f:
            f.write(data)
        return {'ok': True, 'path': out_path}

    # ── EXPORT DOCX ───────────────────────────────────────────────────────────
    if cmd == 'export_docx':
        kiniseis = database.get_kiniseis(
            yliko_id=payload.get('yliko_id'),
            apo=payload.get('apo'),
            eos=payload.get('eos'),
            adeia_id=payload.get('adeia_id'),
            include_closed=True
        )
        _mod = importlib.import_module('exports'); importlib.reload(_mod)
        data = _mod.export_docx(kiniseis, payload.get('yliko_label','Όλα'), payload.get('period_label','—'), payload.get('nonel_mode','detail'))
        out_path = payload['out_path']
        with open(out_path, 'wb') as f:
            f.write(data)
        return {'ok': True, 'path': out_path}

    # ── EXPORT LISTA AGORES ───────────────────────────────────────────────────
    if cmd == 'export_lista_agores':
        kiniseis = database.get_kiniseis(
            apo=payload.get('apo'),
            eos=payload.get('eos'),
            tipos='ΕΙΣΑΓΩΓΗ',
            include_closed=True
        )
        data = exports.export_lista_agores(
            kiniseis,
            payload.get('apo_label', ''),
            payload.get('eos_label', '')
        )
        out_path = payload['out_path']
        with open(out_path, 'wb') as f:
            f.write(data)
        return {'ok': True, 'path': out_path}

    # ── ΑΠΟΔΕΙΚΤΙΚΟ ΕΙΣΑΓΩΓΗΣ (για το invoicebook) ─────────────────────────────────
    if cmd == 'export_import_receipt':
        receipt = database.get_import_receipt(payload.get('export_id') or None)
        docs = sum(len(e['documents']) for e in receipt['exports'])
        if not docs:
            return {'ok': False, 'error': 'Δεν υπάρχουν κινήσεις με αναγνωριστικό export (δεν έγινε εισαγωγή από αρχείο του invoicebook).'}
        with open(payload['out_path'], 'w', encoding='utf-8') as f:
            json.dump(receipt, f, ensure_ascii=False, indent=2)
        return {'ok': True, 'path': payload['out_path'], 'exports': len(receipt['exports']), 'documents': docs,
                'lines': sum(len(d['lines']) for e in receipt['exports'] for d in e['documents'])}

    # ── ΔΕΛΤΙΟ ΔΡΑΣΤΗΡΙΟΤΗΤΑΣ ─────────────────────────────────────────────────
    if cmd in ('export_deltio_drastiriotitas_excel', 'export_deltio_drastiriotitas_pdf'):
        importlib.reload(exports)
        adeia_id = payload.get('adeia_id')
        kiniseis = database.get_kiniseis(
            apo=payload.get('apo'),
            eos=payload.get('eos'),
            adeia_id=adeia_id,
            include_closed=True
        )
        ypoloipa = database.get_adeia_ypoloipa_by_katigoria(adeia_id)
        fn = exports.export_deltio_drastiriotitas_excel if cmd.endswith('excel') else exports.export_deltio_drastiriotitas_pdf
        data = fn(kiniseis, payload.get('apo_label', ''), payload.get('eos_label', ''), payload.get('adeia_label'), ypoloipa)
        out_path = payload['out_path']
        with open(out_path, 'wb') as f:
            f.write(data)
        return {'ok': True, 'path': out_path}

    # ── BACKUP ───────────────────────────────────────────────────────────────
    if cmd == 'get_backup_config':
        return backup.get_config()

    if cmd == 'save_backup_config':
        return backup.save_config(payload['paths'], payload.get('max_keep', 30), payload.get('backup_on_exit'),
                                  payload.get('heartbeat_paths'))

    if cmd == 'run_backup':
        return backup.run_all_backups()

    # ── Κλείσιμο περιόδων (v3) ──
    if cmd == 'close_period':
        tipos = payload.get('tipos')
        # Το backup γίνεται ΠΡΙΝ το κλείσιμο και, αν αποτύχει, δεν κλείνει τίποτα
        label = f"close-{str(payload.get('eos') or '')[:4] or 'x'}"
        bk = backup.run_all_backups(reason=label)
        # (χωρίς ορισμένους φακέλους backup το `results` είναι κενό → προχωρά, με `backup.ok=false` στην απάντηση)
        if isinstance(bk, dict) and bk.get('ok') is False and bk.get('results'):
            return {'error': 'Το backup πριν το κλείσιμο απέτυχε — δεν έγινε κλείσιμο.'}
        new_id = database.close_period(tipos, payload.get('adeia_id'), payload.get('apo'),
                                       payload.get('eos'), payload.get('mideniko'), payload.get('simeiosi'))
        return {'id': new_id, 'backup': bk}

    if cmd == 'reopen_period':
        database.reopen_period(_int_id(payload))
        return {'ok': True}

    if cmd == 'get_kleisimata':
        return database.get_kleisimata(payload.get('adeia_id'))

    if cmd == 'get_auxon_counter':
        return database.get_auxon_counter()

    if cmd == 'set_auxon_counter':
        return database.set_auxon_counter(payload.get('value'))

    if cmd == 'check_startup_backups':
        annual = backup.check_annual_backup()
        level1 = database.get_adeia_low_balance_alerts(threshold_multiplier=3.0)
        level2 = database.get_adeia_low_balance_alerts(threshold_multiplier=1.0)
        adeia  = backup.check_adeia_backups(level1, level2)
        return {'annual': annual, 'adeia_notify': adeia['notify']}

    if cmd == 'list_backups':
        return backup.list_backups(payload['folder'])

    if cmd == 'restore_backup':
        return backup.restore_backup(payload['path'])

    if cmd == 'list_rclone_remotes':
        return backup.list_rclone_remotes()

    if cmd == 'list_remotes_detail':
        return backup.list_remotes_detail()

    if cmd == 'delete_remote':
        return backup.delete_remote(payload['name'])

    # ── PRESENCE ─────────────────────────────────────────────────────────────
    if cmd == 'send_heartbeat':
        return presence.send_heartbeat()

    if cmd == 'list_presence':
        return presence.list_presence()

    if cmd == 'get_presence_status':
        return presence.get_presence_status()

    if cmd == 'whoami':
        return presence.whoami()

    # ── ΔΙΚΑΙΩΜΑ ΚΑΤΑΧΩΡΗΣΗΣ (lease) ─────────────────────────────────────────
    if cmd == 'lease_status':
        return lease.get_status()

    if cmd == 'lease_tick':
        return lease.tick()

    if cmd == 'lease_acquire':
        return lease.acquire()

    if cmd == 'lease_takeover':
        return lease.takeover()

    if cmd == 'lease_release':
        return lease.release()

    if cmd == 'lease_close_prepare':
        return lease.close_prepare()

    if cmd == 'lease_request_takeover':
        return lease.request_takeover()

    if cmd == 'lease_handover_answer':
        return lease.answer_handover(bool((payload or {}).get('accept')))

    if cmd == 'lease_give_up':
        return lease.give_up()

    if cmd == 'lease_hand_now':
        return lease.hand_now()

    if cmd == 'lease_poll':
        return lease.poll()

    if cmd == 'sync_load':
        return lease.load_newer(force=bool((payload or {}).get('force')))

    if cmd == 'sync_push_force':
        return lease.force_push()

    return {'error': f'Άγνωστη εντολή: {cmd}'}


def main():
    # Σήμα ότι το bridge είναι έτοιμο
    print(json.dumps({'ready': True}), flush=True)

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            req_id = msg.get('id')
            cmd    = msg.get('cmd')
            payload = msg.get('payload', {})
            result = handle(cmd, payload)
            print(json.dumps({'id': req_id, 'result': result}), flush=True)
        except Exception as e:
            print(json.dumps({
                'id': msg.get('id') if 'msg' in dir() else None,
                'error': str(e),
                'trace': traceback.format_exc()
            }), flush=True)

if __name__ == '__main__':
    main()
