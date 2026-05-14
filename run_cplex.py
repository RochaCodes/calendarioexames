#!/usr/bin/env python3
"""
Pipeline Excel <-> CPLEX (OPL) para o modelo FinalV1.mod.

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

Requisitos:
  - IBM ILOG CPLEX Optimization Studio 22.1+ (com `oplrun` instalado)
  - Python 3.8+ e openpyxl   (instalar com: pip install openpyxl)

Funciona em Windows e macOS (Intel ou Apple Silicon).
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

# ======================================================================
# Configuração
# ======================================================================
PROJECT_DIR = Path(__file__).resolve().parent
MOD_FILE    = PROJECT_DIR / "FinalV1.mod"
DAT_FILE    = PROJECT_DIR / "_gerado.dat"
CSV_RESULT  = PROJECT_DIR / "resultado.csv"

# Layout esperado da folha "input"
ROW_START, ROW_END = 4, 21          # linhas dos dados das UCs
COL_UC, COL_ANO, COL_EXAME = 1, 2, 3
COL_DIA_ATRIB, COL_ULTIMA  = 5, 7
CELL_DATA_INICIO = "D1"

# Parâmetros do modelo (podiam vir do Excel; por agora fixos como em FinalV1.dat)
NUM_DIAS = 15

DIAS_PT = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]


# ======================================================================
# Localização do oplrun e do Excel
# ======================================================================
def find_oplrun() -> str:
    env = os.environ.get("OPLRUN")
    if env and Path(env).exists():
        return env
    on_path = shutil.which("oplrun")
    if on_path:
        return on_path
    candidatos = [
        # Windows
        r"C:\Program Files\IBM\ILOG\CPLEX_Studio221\opl\bin\x64_win64\oplrun.exe",
        r"C:\Program Files\IBM\ILOG\CPLEX_Studio2211\opl\bin\x64_win64\oplrun.exe",
        r"C:\Program Files\IBM\ILOG\CPLEX_Studio2212\opl\bin\x64_win64\oplrun.exe",
        # macOS Intel
        "/Applications/CPLEX_Studio221/opl/bin/x86-64_osx/oplrun",
        "/Applications/CPLEX_Studio2211/opl/bin/x86-64_osx/oplrun",
        "/Applications/CPLEX_Studio2212/opl/bin/x86-64_osx/oplrun",
        # macOS Apple Silicon
        "/Applications/CPLEX_Studio221/opl/bin/arm64_osx/oplrun",
        "/Applications/CPLEX_Studio2211/opl/bin/arm64_osx/oplrun",
        "/Applications/CPLEX_Studio2212/opl/bin/arm64_osx/oplrun",
    ]
    for c in candidatos:
        if Path(c).exists():
            return c
    sys.exit(
        "ERRO: não encontrei o oplrun.\n"
        "  Define a variável de ambiente OPLRUN com o caminho completo,\n"
        "  ou adiciona a pasta bin do CPLEX ao PATH."
    )


def find_excel() -> Path:
    if len(sys.argv) > 1:
        return Path(sys.argv[1]).expanduser().resolve()
    env = os.environ.get("DADOS_XLSX")
    if env:
        return Path(env).expanduser().resolve()
    candidatos = [
        PROJECT_DIR / "Dados.xlsx",
        Path.home() / "Downloads" / "Dados.xlsx",
        Path.home() / "Desktop" / "Dados.xlsx",
    ]
    for c in candidatos:
        if c.exists():
            return c
    sys.exit(
        "ERRO: não encontrei Dados.xlsx.\n"
        "  Passa o caminho como argumento: python run_cplex.py caminho/para/Dados.xlsx"
    )


# ======================================================================
# Utilitários
# ======================================================================
def opl_str_list(items):
    return "{ " + ", ".join(f'"{s}"' for s in items) + " }"


def opl_int_list(items):
    return "[" + ", ".join(str(int(v)) for v in items) + "]"


def cell_int(ws, row, col, default=0):
    v = ws.cell(row=row, column=col).value
    if v is None:
        return default
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("="):
            # fórmula sem valor em cache — abrir o Excel uma vez para forçar cálculo
            return None
        try:
            return int(float(s))
        except ValueError:
            return default
    return int(v)


def dia_util_para_data(d: int, inicio: datetime) -> datetime:
    """Converte o índice de dia útil (1..N) em data real, saltando fins-de-semana."""
    semanas, resto = divmod(d - 1, 5)
    return inicio + timedelta(days=semanas * 7 + resto)


# ======================================================================
# Etapas do pipeline
# ======================================================================
def ler_input(xlsx_path: Path):
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    if "input" not in wb.sheetnames:
        sys.exit("ERRO: a folha 'input' não existe no Excel.")
    ws = wb["input"]

    data_inicio = ws[CELL_DATA_INICIO].value
    if not isinstance(data_inicio, datetime):
        sys.exit(f"ERRO: célula {CELL_DATA_INICIO} da folha 'input' não é uma data.")

    ucs, anos, exames, dia_atrib, ultima = [], [], [], [], []
    avisos_formula = False
    for r in range(ROW_START, ROW_END + 1):
        uc = ws.cell(r, COL_UC).value
        if uc is None or str(uc).strip() == "":
            break
        ucs.append(str(uc).strip())
        anos.append(cell_int(ws, r, COL_ANO))
        exames.append(cell_int(ws, r, COL_EXAME))
        d_atr = cell_int(ws, r, COL_DIA_ATRIB)
        u_ult = cell_int(ws, r, COL_ULTIMA)
        if d_atr is None or u_ult is None:
            avisos_formula = True
            d_atr = d_atr or 0
            u_ult = u_ult or 0
        dia_atrib.append(d_atr)
        ultima.append(u_ult)

    if avisos_formula:
        print(
            "AVISO: algumas células de fórmula (E ou G) não tinham valor em cache.\n"
            "       Abre o ficheiro no Excel e grava antes de correr o script, ou\n"
            "       converte essas colunas em valores numéricos diretos."
        )

    return data_inicio, ucs, anos, exames, dia_atrib, ultima


def escrever_dat(path: Path, ucs, anos, exames, dia_atrib, ultima):
    n_anos = max(anos)
    # Por defeito: 1º ano só pode ter exames a partir do dia 6 (semana 2).
    # Ajusta esta lógica se quiseres permitir/proibir mais dias.
    pode = []
    for a in range(1, n_anos + 1):
        if a == 1:
            pode.append([0]*5 + [1]*(NUM_DIAS - 5))
        else:
            pode.append([1]*NUM_DIAS)

    dias_lista = "{" + ",".join(str(i) for i in range(1, NUM_DIAS + 1)) + "}"
    with open(path, "w", encoding="utf-8") as f:
        f.write("// Ficheiro gerado automaticamente por run_cplex.py — NAO EDITAR\n\n")
        f.write(f"UCs = {opl_str_list(ucs)};\n")
        f.write(f"Dias = {dias_lista};\n")
        f.write(f"Anos = {n_anos};\n")
        f.write(f"Ano = {opl_int_list(anos)};\n")
        f.write(f"ExameFinal = {opl_int_list(exames)};\n")
        f.write(f"DiaAtribuido = {opl_int_list(dia_atrib)};\n")
        f.write(f"UltimaAval = {opl_int_list(ultima)};\n")
        f.write("PodeTerExame = [\n")
        for row in pode:
            f.write("  " + opl_int_list(row) + ",\n")
        f.write("];\n")


def correr_oplrun(oplrun: str) -> None:
    cmd = [oplrun, str(MOD_FILE), str(DAT_FILE)]
    print(">>> A correr:", " ".join(cmd))
    res = subprocess.run(cmd, cwd=PROJECT_DIR, text=True)
    if res.returncode != 0:
        sys.exit(f"oplrun terminou com código {res.returncode}.")


def ler_resultado(csv_path: Path):
    if not csv_path.exists():
        sys.exit(
            f"ERRO: o ficheiro {csv_path.name} não foi gerado pelo .mod.\n"
            "       Confirma que o bloco 'execute' do FinalV1.mod escreve resultado.csv."
        )
    marcacoes = []
    with open(csv_path, encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter=";")
        for row in reader:
            marcacoes.append((row["UC"], int(row["Dia"]), int(row["Turno"])))
    return marcacoes


def escrever_output(xlsx_path: Path, data_inicio: datetime, marcacoes):
    # Abrimos sem data_only para preservar fórmulas das outras folhas.
    wb = openpyxl.load_workbook(xlsx_path)
    if "output" not in wb.sheetnames:
        wb.create_sheet("output")
    ws = wb["output"]

    # Limpar conteúdo anterior
    if ws.max_row >= 1:
        ws.delete_rows(1, ws.max_row)

    ws.append(["UC", "Dia (índice)", "Data", "Dia da semana", "Turno"])
    for uc, dia, turno in sorted(marcacoes, key=lambda x: (x[1], x[2], x[0])):
        data = dia_util_para_data(dia, data_inicio)
        ws.append([
            uc,
            dia,
            data,
            DIAS_PT[data.weekday()],
            "Manhã" if turno == 1 else "Tarde",
        ])

    # Formatar coluna "Data" como dd/mm/aaaa
    for cell in ws["C"][1:]:
        cell.number_format = "dd/mm/yyyy"

    # Ajustar largura das colunas
    for col_letter, width in zip("ABCDE", [12, 14, 14, 16, 10]):
        ws.column_dimensions[col_letter].width = width

    wb.save(xlsx_path)


# ======================================================================
# Main
# ======================================================================
def main():
    excel_path = find_excel()
    if not MOD_FILE.exists():
        sys.exit(f"ERRO: não encontro {MOD_FILE}.")

    oplrun = find_oplrun()
    print(f"oplrun : {oplrun}")
    print(f"Excel  : {excel_path}")
    print(f"Modelo : {MOD_FILE}")

    data_inicio, ucs, anos, exames, dia_atrib, ultima = ler_input(excel_path)
    print(f"Lidos {len(ucs)} UCs. Data início = {data_inicio.date()}")

    escrever_dat(DAT_FILE, ucs, anos, exames, dia_atrib, ultima)
    print(f"Escrito {DAT_FILE.name}")

    # Apagar CSV antigo para detectar falhas
    if CSV_RESULT.exists():
        CSV_RESULT.unlink()

    correr_oplrun(oplrun)

    marcacoes = ler_resultado(CSV_RESULT)
    print(f"Lidas {len(marcacoes)} marcações de exames")

    escrever_output(excel_path, data_inicio, marcacoes)
    print(f"Atualizada folha 'output' em {excel_path}")
    print("Concluído.")


if __name__ == "__main__":
    main()
