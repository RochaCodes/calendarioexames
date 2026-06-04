"""Le a folha 'input' de Dados.xlsx e gera _gerado.dat para o CPLEX.
Usado por run_win.bat e run_mac.sh."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

try:
    import openpyxl
except ImportError:
    sys.exit("ERRO: instala openpyxl  ->  python -m pip install openpyxl")

# --- config ---------------------------------------------------------------
HERE      = Path(__file__).resolve().parent
xlsx      = HERE / "Dados.xlsx"
dat_out   = HERE / "_gerado.dat"

ROW_START, ROW_END = 4, 21
COL_UC, COL_ANO, COL_EXAME = 1, 2, 3
COL_DATA_ATRIB, COL_DATA_AVAL = 4, 6   # D = data atribuida, F = data avaliacao
CELL_DATA_INICIO = "D1"

NUM_DIAS = 15   # 3 semanas uteis


# --- helpers --------------------------------------------------------------
def cell_int(ws, row, col):
    v = ws.cell(row=row, column=col).value
    if v is None or v == "":
        return 0
    return int(float(v))


def data_para_indice_dia_util(data, inicio):
    """Data real -> indice de dia util. 0 se vazia ou anterior/igual ao inicio."""
    if not isinstance(data, datetime) or data <= inicio:
        return 0
    delta = (data - inicio).days
    semanas, resto = divmod(delta, 7)
    if resto > 4:
        resto = 4
    return semanas * 5 + resto + 1


def dias_entre(inicio, fim):
    if not isinstance(fim, datetime):
        return 0
    return (inicio - fim).days


def opl_str_list(items):
    return "{ " + ", ".join(f'"{s}"' for s in items) + " }"


def opl_int_list(items):
    return "[" + ", ".join(str(int(v)) for v in items) + "]"


# --- pipeline -------------------------------------------------------------
if not xlsx.exists():
    sys.exit(f"ERRO: {xlsx.name} nao encontrado em {HERE}.")

wb = openpyxl.load_workbook(xlsx, data_only=True)
if "input" not in wb.sheetnames:
    sys.exit("ERRO: folha 'input' nao existe no Excel.")
ws = wb["input"]

data_inicio = ws[CELL_DATA_INICIO].value
if not isinstance(data_inicio, datetime):
    sys.exit(f"ERRO: a celula {CELL_DATA_INICIO} tem de conter uma data.")

ucs, anos, exames, dia_atrib, ultima = [], [], [], [], []
for r in range(ROW_START, ROW_END + 1):
    uc = ws.cell(r, COL_UC).value
    if not uc:
        break
    ucs.append(str(uc).strip())
    anos.append(cell_int(ws, r, COL_ANO))
    exames.append(cell_int(ws, r, COL_EXAME))
    dia_atrib.append(data_para_indice_dia_util(ws.cell(r, COL_DATA_ATRIB).value, data_inicio))
    ultima.append(dias_entre(data_inicio, ws.cell(r, COL_DATA_AVAL).value))

# Matriz PodeTerExame: 1º ano sem exames na 1ª semana, outros livres
n_anos = max(anos)
pode = [
    [0]*5 + [1]*(NUM_DIAS - 5) if a == 1 else [1]*NUM_DIAS
    for a in range(1, n_anos + 1)
]

dias = "{" + ",".join(str(i) for i in range(1, NUM_DIAS + 1)) + "}"
linhas = [
    "// Gerado por xlsx_to_dat.py — NAO EDITAR\n",
    f"UCs = {opl_str_list(ucs)};",
    f"Dias = {dias};",
    f"Anos = {n_anos};",
    f"Ano = {opl_int_list(anos)};",
    f"ExameFinal = {opl_int_list(exames)};",
    f"DiaAtribuido = {opl_int_list(dia_atrib)};",
    f"UltimaAval = {opl_int_list(ultima)};",
    "PodeTerExame = [",
    *("  " + opl_int_list(row) + "," for row in pode),
    "];",
]
dat_out.write_text("\n".join(linhas), encoding="utf-8")

print(f"Escrito {dat_out.name}: {len(ucs)} UCs, inicio = {data_inicio.date()}")
