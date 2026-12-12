# Wörterdatenbank aus den Wortdaten des Images neu aufbauen, ausgeführt im laufenden
# gswb-Container (./install.sh gswb-rebuild). Reihenfolge: erst aus einer Kopie der
# Vorlage importieren (scheitert die Prüfung, bleibt alles, wie es ist), dann die
# Redaktions-JSONs im Volume durch die Vorlage ersetzen. Wortlisten und Fehlermeldungen
# leert import_words.py --rebuild nicht.
import shutil
import subprocess
import sys
from pathlib import Path

seed = Path("/app/seed/import_words")
data = Path("/app/data")
target = data / "import_words"
fresh = data / ".import_words.neu"
old = data / ".import_words.alt"
database = data / "grundschul_woerterbuch.sqlite3"

if not seed.is_dir() or not any(seed.glob("*.json")):
    sys.exit("Dieses gswb-Image enthält keine Wortdaten (/app/seed/import_words); nichts geändert.")
for path in (fresh, old):
    shutil.rmtree(path, ignore_errors=True)
shutil.copytree(seed, fresh)
result = subprocess.run(
    [sys.executable, "/app/scripts/import_words.py", "--rebuild", "--database", str(database),
     "--import-dir", str(fresh), "--missing-relations-file", "/tmp/missing_relation_words.txt",
     "--missing-relations-report", "/tmp/missing_relation_report.json",
     "--missing-relations-next-file", "/tmp/missing_relation_words_next.txt"],
    capture_output=True, text=True)
if result.returncode != 0:
    shutil.rmtree(fresh, ignore_errors=True)
    sys.stderr.write(result.stderr[-8000:])
    sys.exit("Import abgebrochen; Datenbank und Wort-JSONs sind unverändert.")
if target.exists():
    target.rename(old)
fresh.rename(target)
shutil.rmtree(old, ignore_errors=True)
hints = sum(1 for line in result.stderr.splitlines() if line.startswith("Hinweis:"))
print(result.stdout.splitlines()[0] if result.stdout else "Import erfolgreich.")
print(f"Wort-JSONs der Redaktion ersetzt ({sum(1 for _ in target.glob('*.json'))} Dateien); {hints} Hinweise "
      "(meist Beziehungen auf noch fehlende Wörter).")
