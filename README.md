# Optimizing-the-exam-schedule

Modelo OPL/CPLEX para gerar o calendário de exames. O resultado é exportado
para `Dados.xlsx` (folha `resultado_exames`).

A exportação tem **duas variantes**, uma por sistema operativo, porque o driver
Excel do OPL só existe no Windows.

---

## Windows — Excel nativo (via CPLEX)

Ficheiros:

- `FinalV3_win.mod` — escreve directamente em `Dados.xlsx` usando
  `SheetConnection` + `to SheetWrite`.
- `run_win.bat` — lança o `oplrun`.

Como correr:
  run_win.bat


Requisitos:
- `Dados.xlsx` fechado durante a execução.

---

## macOS — CSV + Python

Ficheiros:

- `FinalV3_mac.mod` — escreve `resultado.csv` via `IloOplOutputFile`.
- `run_mac.sh` — corre o `oplrun` e depois converte o CSV em `Dados.xlsx`
  (folha `resultado_exames`) com `python3` + `openpyxl`.

Como correr:
  chmod +x run_mac.sh    # só na primeira vez
  ./run_mac.sh


Requisitos:
  python3 -m pip install openpyxl


## Ficheiros partilhados

- `FinalV3.dat` — dados de entrada do modelo.
- `Dados.xlsx` — destino dos resultados (folha `resultado_exames`).
