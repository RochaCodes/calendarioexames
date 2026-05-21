#!/usr/bin/env python3
"""
Pipeline Excel <-> CPLEX

Funcionamento:
  1. Lê os dados de entrada da folha "input" de Dados.xlsx
  2. Gera um ficheiro .dat para o modelo OPL (_gerado.dat)
  3. Corre `oplrun FinalV1.mod _gerado.dat`
  4. Lê o ficheiro resultado.csv produzido pelo .mod
  5. Escreve o calendário (com datas reais) na folha "output" do Excel

Uso:
    python run_cplex.py                  # procura Dados.xlsx em locais conhecidos
    python run_cplex.py /caminho/para/Dados.xlsx

Variáveis de ambiente opcionais:
    OPLRUN      -> caminho explícito para o executável oplrun
    DADOS_XLSX  -> caminho explícito para o Excel de entrada
"""
from __future__ import annotations

import csv
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import openpyxl


# Caminhos base
PROJECT_DIR = Path(__file__).resolve().parent
MOD_FILE    = PROJECT_DIR / "FinalV1.mod"
DAT_FILE    = PROJECT_DIR / "_gerado.dat"
CSV_RESULT  = PROJECT_DIR / "resultado.csv"

# Folha "input": linhas 4-21 com dados.
# Lemos as colunas D e F (datas) em vez de E e G, que são fórmulas e ficam
# vazias se o Excel ainda não as recalculou.
ROW_START, ROW_END = 4, 21
COL_UC, COL_ANO, COL_EXAME = 1, 2, 3
COL_DATA_ATRIB, COL_DATA_AVAL = 4, 6
CELL_DATA_INICIO = "D1"

NUM_DIAS = 15  # 3 semanas úteis

DIAS_PT = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]


# --- localizar ferramentas externas ---------------------------------------

def find_oplrun() -> str:
    """Devolve o caminho do oplrun, ou aborta se não o encontrar."""
    if (env := os.environ.get("OPLRUN")) and Path(env).exists():
        return env
    if (on_path := shutil.which("oplrun")):
        return on_path

    candidatos = [
        r"C:\Program Files\IBM\ILOG\CPLEX_Studio221\opl\bin\x64_win64\oplrun.exe",
        r"C:\Program Files\IBM\ILOG\CPLEX_Studio2211\opl\bin\x64_win64\oplrun.exe",
        "/Applications/CPLEX_Studio221/opl/bin/x86-64_osx/oplrun",
        "/Applications/CPLEX_Studio2211/opl/bin/x86-64_osx/oplrun",
        "/Applications/CPLEX_Studio221/opl/bin/arm64_osx/oplrun",
        "/Applications/CPLEX_Studio2211/opl/bin/arm64_osx/oplrun",
    ]
    for c in candidatos:
        if Path(c).exists():
            return c

    sys.exit("ERRO: oplrun não encontrado. Define OPLRUN ou põe-no no PATH.")


def find_excel() -> Path:
    """Devolve o caminho do Dados.xlsx — argv, env, ou pastas habituais."""
    if len(sys.argv) > 1:
        return Path(sys.argv[1]).expanduser().resolve()
    if (env := os.environ.get("DADOS_XLSX")):
        return Path(env).expanduser().resolve()

    for c in [PROJECT_DIR / "Dados.xlsx",
              Path.home() / "Downloads" / "Dados.xlsx",
              Path.home() / "Desktop"   / "Dados.xlsx"]:
        if c.exists():
            return c

    sys.exit("ERRO: Dados.xlsx não encontrado. Passa o caminho como argumento.")


# --- helpers --------------------------------------------------------------

def opl_str_list(items):
    """Formato {"A","B"} para o OPL."""
    return "{ " + ", ".join(f'"{s}"' for s in items) + " }"


def opl_int_list(items):
    """Formato [1,2,3] para o OPL."""
    return "[" + ", ".join(str(int(v)) for v in items) + "]"


def cell_int(ws, row, col):
    """Inteiro da célula, ou 0 se vazia."""
    v = ws.cell(row=row, column=col).value
    if v is None or v == "":
        return 0
    return int(float(v))


def dia_util_para_data(d: int, inicio: datetime) -> datetime:
    """Índice de dia útil -> data real (salta fins-de-semana)."""
    semanas, resto = divmod(d - 1, 5)
    return inicio + timedelta(days=semanas * 7 + resto)


def data_para_indice_dia_util(data, inicio: datetime) -> int:
    """Data real -> índice de dia útil. 0 se vazia ou anterior/igual ao início."""
    if not isinstance(data, datetime) or data <= inicio:
        return 0
    delta = (data - inicio).days
    semanas, resto = divmod(delta, 7)
    if resto > 4:                # sábado/domingo: arredondar para a sexta
        resto = 4
    return semanas * 5 + resto + 1


def dias_entre(inicio: datetime, fim: datetime) -> int:
    """Dias decorridos: equivalente a (inicio - fim) em dias."""
    if not isinstance(fim, datetime):
        return 0
    return (inicio - fim).days


# --- pipeline -------------------------------------------------------------

def ler_input(xlsx_path: Path):
    """Lê a folha 'input' e devolve (data_inicio, ucs, anos, exames, dia_atrib, ultima)."""
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    ws = wb["input"]

    data_inicio = ws[CELL_DATA_INICIO].value
    if not isinstance(data_inicio, datetime):
        sys.exit(f"ERRO: {CELL_DATA_INICIO} tem de conter uma data.")

    ucs, anos, exames, dia_atrib, ultima = [], [], [], [], []
    for r in range(ROW_START, ROW_END + 1):
        uc = ws.cell(r, COL_UC).value
        if not uc:
            break
        ucs.append(str(uc).strip())
        anos.append(cell_int(ws, r, COL_ANO))
        exames.append(cell_int(ws, r, COL_EXAME))

        # Convertemos as datas D e F nos inteiros que o modelo espera
        dia_atrib.append(data_para_indice_dia_util(ws.cell(r, COL_DATA_ATRIB).value, data_inicio))
        ultima.append(dias_entre(data_inicio, ws.cell(r, COL_DATA_AVAL).value))

    return data_inicio, ucs, anos, exames, dia_atrib, ultima


def escrever_dat(path: Path, ucs, anos, exames, dia_atrib, ultima):
    """Gera o .dat consumido pelo FinalV1.mod."""
    n_anos = max(anos)

    # PodeTerExame: 1º ano não tem exames nos dias 1-5 (semana de aulas),
    # os outros anos podem ter em qualquer dia.
    pode = [
        [0]*5 + [1]*(NUM_DIAS - 5) if a == 1 else [1]*NUM_DIAS
        for a in range(1, n_anos + 1)
    ]

    dias = "{" + ",".join(str(i) for i in range(1, NUM_DIAS + 1)) + "}"
    linhas = [
        "// Gerado por run_cplex.py — NAO EDITAR\n",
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
    path.write_text("\n".join(linhas), encoding="utf-8")


def correr_oplrun(oplrun: str) -> None:
    """Executa `oplrun FinalV1.mod _gerado.dat` e aborta se falhar."""
    print(">>> oplrun", MOD_FILE.name, DAT_FILE.name)
    res = subprocess.run([oplrun, str(MOD_FILE), str(DAT_FILE)],
                         cwd=PROJECT_DIR, text=True)
    if res.returncode != 0:
        sys.exit(f"oplrun saiu com código {res.returncode}.")


def ler_resultado(csv_path: Path):
    """Devolve [(uc, dia, turno), ...] a partir do resultado.csv."""
    if not csv_path.exists():
        sys.exit(f"ERRO: {csv_path.name} não foi gerado pelo CPLEX.")
    with open(csv_path, encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter=";")
        return [(row["UC"], int(row["Dia"]), int(row["Turno"])) for row in reader]


def escrever_output(xlsx_path: Path, data_inicio: datetime, marcacoes):
    """Despeja o calendário final na folha 'output' (substitui o conteúdo)."""
    wb = openpyxl.load_workbook(xlsx_path)
    ws = wb["output"] if "output" in wb.sheetnames else wb.create_sheet("output")

    if ws.max_row >= 1:
        ws.delete_rows(1, ws.max_row)

    ws.append(["UC", "Dia (índice)", "Data", "Dia da semana", "Turno"])
    for uc, dia, turno in sorted(marcacoes, key=lambda x: (x[1], x[2])):
        data = dia_util_para_data(dia, data_inicio)
        ws.append([uc, dia, data, DIAS_PT[data.weekday()],
                   "Manhã" if turno == 1 else "Tarde"])

    for cell in ws["C"][1:]:
        cell.number_format = "dd/mm/yyyy"
    for col, width in zip("ABCDE", [12, 14, 14, 16, 10]):
        ws.column_dimensions[col].width = width

    wb.save(xlsx_path)


# --- main -----------------------------------------------------------------

def main():
    excel_path = find_excel()
    oplrun     = find_oplrun()
    print(f"oplrun : {oplrun}")
    print(f"Excel  : {excel_path}")

    data_inicio, ucs, anos, exames, dia_atrib, ultima = ler_input(excel_path)
    print(f"Lidos {len(ucs)} UCs. Data início = {data_inicio.date()}")

    escrever_dat(DAT_FILE, ucs, anos, exames, dia_atrib, ultima)
    print(f"Escrito {DAT_FILE.name}")

    CSV_RESULT.unlink(missing_ok=True)
    correr_oplrun(oplrun)

    marcacoes = ler_resultado(CSV_RESULT)
    escrever_output(excel_path, data_inicio, marcacoes)
    print(f"Concluído. {len(marcacoes)} exames marcados em {excel_path}.")


if __name__ == "__main__":
    main()
