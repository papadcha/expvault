"""Hook PostToolUse (Edit|Write|MultiEdit): υπενθύμιση ότι τα lease/presence/dbsync είναι
κοινός κώδικας με το InvoiceBook και κάθε αλλαγή πρέπει να περνά και στο άλλο repo (βλ. CLAUDE.md)."""
import json
import sys

BS = chr(92)

try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)
path = ((data.get('tool_input') or {}).get('file_path') or '').replace(BS, '/')
if path.endswith(('backend/lease.py', 'backend/presence.py', 'backend/dbsync.py')):
    msg = ('ΠΡΟΣΟΧΗ: το αρχείο ' + path.rsplit('/', 1)[-1] + ' είναι κοινός κώδικας με το InvoiceBook '
           '(C:' + BS + 'invoices' + BS + 'backend, branch master) — προειδοποίησε τον χρήστη και '
           'πέρασε την ίδια αλλαγή και στο άλλο repo.')
    print(json.dumps({'systemMessage': msg,
                      'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': msg}},
                     ensure_ascii=False))
