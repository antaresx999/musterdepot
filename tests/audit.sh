#!/usr/bin/env bash
# Prüft die Abhängigkeiten aus requirements.txt gegen die Datenbank bekannter Sicherheitslücken (PyPI/OSV).
# Die Datei ist vollständig festgeschrieben – geprüft wird genau, was dasteht. Braucht Netz und «pip-audit»
# aus requirements-dev.txt. Rückgabe 0 = nichts bekannt, 1 = Lücken, 2 = nicht prüfbar.
#   tests/audit.sh            Zusammenfassung je Paket
#   tests/audit.sh -v         jede Meldung einzeln
cd "$(dirname "$0")/.."
PY=${PY:-venv/bin/python}
echo "== Abhängigkeiten auf bekannte Sicherheitslücken prüfen"
if ! "$PY" -c "import pip_audit" 2>/dev/null; then
  echo "NICHT GEPRÜFT: pip-audit fehlt ($PY -m pip install -r requirements-dev.txt)"; exit 2
fi
OUT=$(mktemp)
"$PY" -W ignore -m pip_audit --no-deps --disable-pip -r requirements.txt --progress-spinner off -f json >"$OUT" 2>/dev/null
RC=$?
if [[ ! -s "$OUT" ]]; then echo "NICHT GEPRÜFT: keine Antwort (kein Netz?)"; rm -f "$OUT"; exit 2; fi
"$PY" - "$OUT" "${1:-}" <<'PYEOF'
import json, sys
data = json.load(open(sys.argv[1]))
found = [(d["name"], d["version"], d.get("vulns") or []) for d in data.get("dependencies", []) if d.get("vulns")]
if not found:
    print("Keine bekannten Lücken in {} Paketen.".format(len(data.get("dependencies", []))))
for name, version, vulns in found:
    fixes = sorted({f for v in vulns for f in v.get("fix_versions", [])},
                   key=lambda s: [int(p) if p.isdigit() else 0 for p in s.split(".")])
    print("LÜCKEN {} {}: {} Meldungen, behoben ab {}".format(name, version, len(vulns), fixes[-1] if fixes else "?"))
    if sys.argv[2] == "-v":
        for v in vulns:
            print("    {} – {}".format(v["id"], " ".join((v.get("description") or "").split())[:160]))
PYEOF
rm -f "$OUT"
exit $([[ $RC -eq 0 ]] && echo 0 || echo 1)
