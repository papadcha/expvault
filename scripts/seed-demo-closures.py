"""Δημιουργεί ΠΛΑΣΤΑ δεδομένα δοκιμής για το κλείσιμο περιόδων: 10 άδειες ΔΟΚΙΜΗ-01…10 και 5 κλεισίματα.

Χρήση (από τη ρίζα του repo, ΜΟΝΟ σε dev βάση — ποτέ στην παραγωγική):
    python scripts/seed-demo-closures.py                 # backend/expvault.db
    python scripts/seed-demo-closures.py C:\\path\\x.db    # άλλη βάση δοκιμής

Δεν πειράζει άλλα δεδομένα· αν υπάρχουν ήδη άδειες ΔΟΚΙΜΗ-* σταματά. Για καθαρισμό: σβήσε τη βάση ή
διέγραψε τις άδειες ΔΟΚΙΜΗ-* μετά από ξεκλείδωμα των κλεισμάτων τους.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'backend'))
import database as d  # noqa: E402

db = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, '..', 'backend', 'expvault.db')
if os.path.abspath(db).lower().replace('/', '\\').endswith('expvaultplus\\expvault.db'):
    sys.exit('Αρνούμαι: αυτή μοιάζει με την παραγωγική βάση (expvaultplus).')
d.DB_NAME = db
d.init_db()

if any(a['arithmos_adeias'].startswith('ΔΟΚΙΜΗ-') for a in d.get_all_adeies()):
    sys.exit('Υπάρχουν ήδη άδειες ΔΟΚΙΜΗ-* — δεν έγινε τίποτα.')

ids = []
for i in range(1, 11):
    lixis = f"2025-{(i % 12) + 1:02d}-28" if i <= 5 else f"2027-{(i % 12) + 1:02d}-28"
    ekdosi = '2025-01-01' if i <= 5 else '2026-01-01'
    ids.append(d.add_adeia(f"ΔΟΚΙΜΗ-{i:02d}", f"Πλαστή άδεια δοκιμής {i}", "ΔΑ ΔΟΚ", ekdosi, lixis))
    d.set_adeia_katigoria(ids[-1], 'ANFO', 1000 * i)

c = [
    d.close_period('ADEIA', ids[0], '2025-01-01', '2025-12-31', True, 'πλαστό — μηδενισμός λήξης'),
    d.close_period('ADEIA', ids[1], '2025-01-01', '2025-12-31', True, 'πλαστό 2'),
    d.close_period('ADEIA', ids[5], '2026-01-01', '2026-12-31', False, 'πλαστό — χωρίς μηδενισμό'),
    d.close_period('ETOS', None, '2019-01-01', '2019-12-31', False, 'πλαστό έτος 2019'),
    d.close_period('ETOS', None, '2020-01-01', '2020-12-31', False,
                   'πλαστό έτος 2020 με πολύ μεγάλη σημείωση για να δω πώς κόβεται το κείμενο στη στήλη'),
]
d.reopen_period(c[1])   # ΔΟΚΙΜΗ-02: ξεκλείδωτο
d.reopen_period(c[3])   # έτος 2019: ξεκλείδωτο
print(f"OK: 10 άδειες, 5 κλεισίματα (2 ξεκλείδωτα) στη βάση {db}")
