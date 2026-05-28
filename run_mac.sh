#!/usr/bin/env bash
# ======================================================
#  run_mac.sh - Lanca o FinalV3_mac.mod no macOS.
#  1) corre oplrun (gera resultado.csv)
#  2) converte resultado.csv -> Dados.xlsx (resultado_exames)
#     via python3 + openpyxl
# ======================================================
set -euo pipefail
cd "$(dirname "$0")"

# --- Localizar oplrun ------------------------------------------------
if [[ -n "${OPLRUN:-}" && -x "$OPLRUN" ]]; then
    :
elif command -v oplrun >/dev/null 2>&1; then
    OPLRUN="$(command -v oplrun)"
else
    for c in \
        "/Applications/CPLEX_Studio2211/opl/bin/arm64_osx/oplrun" \
        "/Applications/CPLEX_Studio2211/opl/bin/x86-64_osx/oplrun" \
        "/Applications/CPLEX_Studio221/opl/bin/arm64_osx/oplrun" \
        "/Applications/CPLEX_Studio221/opl/bin/x86-64_osx/oplrun" \
        "/Applications/CPLEX_Studio201/opl/bin/x86-64_osx/oplrun"; do
        if [[ -x "$c" ]]; then OPLRUN="$c"; break; fi
    done
fi

if [[ -z "${OPLRUN:-}" ]]; then
    echo "ERRO: oplrun nao encontrado. Define a variavel OPLRUN ou poe-no no PATH." >&2
    exit 1
fi

# --- Localizar python3 -----------------------------------------------
if ! command -v python3 >/dev/null 2>&1; then
    echo "ERRO: python3 nao encontrado. Instala com 'brew install python3'." >&2
    exit 1
fi

# --- Correr CPLEX ----------------------------------------------------
rm -f resultado.csv
echo ">>> $OPLRUN FinalV3_mac.mod FinalV3.dat"
"$OPLRUN" FinalV3_mac.mod FinalV3.dat

# --- Converter CSV para Excel ----------------------------------------
python3 - <<'PY'
import csv, sys
from pathlib import Path

try:
    import openpyxl
except ImportError:
    sys.exit("ERRO: instala openpyxl  ->  python3 -m pip install openpyxl")

HERE = Path.cwd()
xlsx = HERE / "Dados.xlsx"
csv_path = HERE / "resultado.csv"

if not csv_path.exists():
    sys.exit(f"ERRO: {csv_path.name} nao foi gerado pelo CPLEX.")
if not xlsx.exists():
    sys.exit(f"ERRO: {xlsx.name} nao encontrado em {HERE}.")

with open(csv_path, encoding="utf-8") as f:
    rows = list(csv.DictReader(f, delimiter=";"))

wb = openpyxl.load_workbook(xlsx)
sheet_name = "resultado_exames"
if sheet_name in wb.sheetnames:
    ws = wb[sheet_name]
    if ws.max_row >= 1:
        ws.delete_rows(1, ws.max_row)
else:
    ws = wb.create_sheet(sheet_name)

ws.append(["UC", "Dia", "Turno"])
for r in rows:
    turno = "Manha" if int(r["Turno"]) == 1 else "Tarde"
    ws.append([r["UC"], int(r["Dia"]), turno])

for col, width in zip("ABC", [12, 8, 10]):
    ws.column_dimensions[col].width = width

wb.save(xlsx)
print(f"Resultados escritos em {xlsx.name} (folha '{sheet_name}'): {len(rows)} linhas.")
PY

echo
echo "Concluido."
