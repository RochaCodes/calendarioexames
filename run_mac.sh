#!/usr/bin/env bash
# ======================================================
#  run_mac.sh - Pipeline completa em macOS.
#  1) xlsx_to_dat.py: Dados.xlsx -> _gerado.dat
#  2) oplrun:         _gerado.dat -> resultado.csv
#  3) csv_to_xlsx.py: resultado.csv -> Dados.xlsx (resultado_exames)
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

# --- Excel -> .dat ---------------------------------------------------
python3 xlsx_to_dat.py

# --- Correr CPLEX ----------------------------------------------------
rm -f resultado.csv
echo ">>> $OPLRUN FinalV3_mac.mod _gerado.dat"
"$OPLRUN" FinalV3_mac.mod _gerado.dat

# --- CSV -> Excel ----------------------------------------------------
python3 csv_to_xlsx.py

echo
echo "Concluido."
