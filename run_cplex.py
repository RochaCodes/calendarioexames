#!/usr/bin/env python3
"""Pipeline Excel -> CPLEX -> Excel.

  1. Lê e valida a folha "input" do Excel (instancia.py).
  2. Gera saida/_gerado.dat e corre `oplrun modelo/exames.mod`.
  3. Se não houver solução, corre o conflict refiner e diz que regras estão em conflito.
  4. Escreve o calendário (com datas) na folha "output" do Excel e em saida/calendario.csv.
  5. Verifica o calendário com o checker e compara-o com os totais do modelo.

Uso:
    python run_cplex.py                       # procura Dados.xlsx nos sítios habituais
    python run_cplex.py caminho/Dados.xlsx
    python run_cplex.py Dados.xlsx --so-dat --dat dados/exemplo.dat

Variáveis de ambiente opcionais:
    OPLRUN      caminho do executável oplrun
    DADOS_XLSX  caminho do Excel de entrada
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import checker
from instancia import DIAS_SEMANA, NOME_TURNO, ErroDados, Instancia, escrever_dat, ler_excel

PROJETO = Path(__file__).resolve().parent
MODELO = PROJETO / "modelo" / "exames.mod"
SAIDA = PROJETO / "saida"
FOLHA_OUTPUT = "output"


# ----------------------------------------------------------------------
# Localizar o oplrun e o Excel
# ----------------------------------------------------------------------

def encontrar_oplrun() -> str | None:
    if (env := os.environ.get("OPLRUN")) and Path(env).exists():
        return env
    if no_path := shutil.which("oplrun"):
        return no_path
    padroes = [
        r"C:\Program Files\IBM\ILOG\CPLEX_Studio*\opl\bin\x64_win64\oplrun.exe",
        "/Applications/CPLEX_Studio*/opl/bin/*/oplrun",
        str(Path.home() / "Applications" / "CPLEX_Studio*" / "opl" / "bin" / "*" / "oplrun"),  # o .pkg 22.2 instala aqui
        "/opt/ibm/ILOG/CPLEX_Studio*/opl/bin/x86-64_linux/oplrun",
    ]
    candidatos = sorted((c for p in padroes for c in glob.glob(p)), reverse=True)  # versão mais recente primeiro
    return candidatos[0] if candidatos else None


def encontrar_excel(arg: Path | None) -> Path:
    if arg:
        return arg.expanduser().resolve()
    if env := os.environ.get("DADOS_XLSX"):
        return Path(env).expanduser().resolve()
    for c in [PROJETO / "Dados.xlsx", Path.home() / "Downloads" / "Dados.xlsx", Path.home() / "Desktop" / "Dados.xlsx"]:
        if c.exists():
            return c
    sys.exit("ERRO: Dados.xlsx não encontrado. Passa o caminho como argumento.")


# ----------------------------------------------------------------------
# Correr o modelo
# ----------------------------------------------------------------------

@dataclass
class Resultado:
    marcacoes: list[checker.Marcacao]
    totais: dict[str, float]    # valor de cada regra soft e do objetivo, segundo o modelo


def correr_modelo(inst: Instancia, pasta: Path, oplrun: str, origem: str = "") -> Resultado | None:
    """Escreve o .dat em `pasta`, corre o oplrun e lê a solução. None = sem solução."""
    pasta.mkdir(parents=True, exist_ok=True)
    dat, csv_res, csv_tot = pasta / "_gerado.dat", pasta / "resultado.csv", pasta / "totais.csv"
    escrever_dat(inst, dat, origem)
    for f in (csv_res, csv_tot):
        f.unlink(missing_ok=True)

    # O OPL resolve caminhos relativos a partir da pasta do .mod; por isso passa-se a pasta de saída.
    saida_opl = pasta.resolve().as_posix() + "/"
    proc = subprocess.run([oplrun, "-D", f"PastaSaida={saida_opl}", str(MODELO), str(dat)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    (pasta / "oplrun.log").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    # Sem solução, o oplrun sai com 0 ou com 1 conforme o caso; só a mensagem é fiável.
    if "<<< no solution" in proc.stdout:
        return None
    if proc.returncode != 0 or not csv_res.exists():
        raise RuntimeError(f"o oplrun terminou com código {proc.returncode} (log em {pasta / 'oplrun.log'}):\n"
                           + (proc.stdout + proc.stderr)[-3000:])

    cal = inst.calendario
    with open(csv_res, encoding="utf-8") as f:
        marcacoes = [checker.Marcacao(r["UC"], cal.data(int(r["Dia"])), int(r["Turno"]))
                     for r in csv.DictReader(f, delimiter=";")]
    with open(csv_tot, encoding="utf-8") as f:
        totais = {r["Regra"]: float(r["Valor"]) for r in csv.DictReader(f, delimiter=";")}
    return Resultado(marcacoes, totais)


def regras_em_conflito(pasta: Path, oplrun: str) -> list[str]:
    """Corre o conflict refiner do CPLEX e devolve as restrições em conflito, pelo nome."""
    proc = subprocess.run([oplrun, "-conflict", str(MODELO), str(pasta / "_gerado.dat")],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    (pasta / "conflito.log").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    # Linhas do tipo: R3_DiaFixo["AMI"] at 98:5-99:68 C:\...\exames.mod
    return re.findall(r"^([RS]\d_\w+(?:\[[^\]]*\])*) at ", proc.stdout, flags=re.MULTILINE)


def comparar(totais_modelo: dict[str, float], rel: checker.Relatorio) -> list[str]:
    """Compara os totais do modelo com os do checker.

    Numa solução ótima são iguais. Se o modelo não for ótimo, as penalizações do
    modelo podem ficar acima das reais (e o espaçamento abaixo): isso não é um
    bug. Ao contrário, sim: o modelo deixou passar uma violação que o checker vê.
    """
    problemas = []
    for regra, real in rel.totais.items():
        modelo = round(totais_modelo[regra])
        if modelo == real:
            continue
        if regra == "S3_Espacamento":
            tipo = "BUG: o modelo conta mais espaçamento do que o real" if modelo > real else "solução não ótima"
        else:
            tipo = "BUG: o modelo não vê violações que o checker vê" if modelo < real else \
                "solução não ótima ou folga nas penalizações"
        problemas.append(f"{regra}: modelo {modelo}, checker {real}  -> {tipo}")
    return problemas


# ----------------------------------------------------------------------
# Escrever os resultados
# ----------------------------------------------------------------------

def escrever_excel(caminho: Path, inst: Instancia, marcacoes: list[checker.Marcacao]) -> bool:
    import openpyxl

    wb = openpyxl.load_workbook(caminho)
    ws = wb[FOLHA_OUTPUT] if FOLHA_OUTPUT in wb.sheetnames else wb.create_sheet(FOLHA_OUTPUT)
    ws.delete_rows(1, ws.max_row)
    ws.append(["UC", "Ano", "Data", "Dia da semana", "Turno"])
    for m in sorted(marcacoes, key=lambda m: (m.data, m.turno, m.uc)):
        ws.append([m.uc, inst.uc(m.uc).ano, m.data, DIAS_SEMANA[m.data.weekday()], NOME_TURNO[m.turno]])
    for cel in ws["C"][1:]:
        cel.number_format = "dd/mm/yyyy"
    for col, largura in zip("ABCDE", [12, 6, 12, 15, 9]):
        ws.column_dimensions[col].width = largura
    try:
        wb.save(caminho)
        return True
    except PermissionError:
        print(f"AVISO: não consegui gravar {caminho.name} (está aberto no Excel?). "
              "O calendário ficou só no CSV.", file=sys.stderr)
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Gera o calendário de exames a partir do Excel.")
    ap.add_argument("excel", nargs="?", type=Path, help="Excel de entrada (por omissão, Dados.xlsx)")
    ap.add_argument("--sexta-segunda-seguidos", action="store_true",
                    help="sexta -> segunda conta como dias seguidos (S1, S4)")
    ap.add_argument("--so-dat", action="store_true", help="só gera o .dat, não corre o CPLEX")
    ap.add_argument("--dat", type=Path, help="onde escrever o .dat com --so-dat (por omissão, saida/_gerado.dat)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)  # para não se misturar com as mensagens de erro

    excel = encontrar_excel(args.excel)
    print(f"Excel  : {excel}")
    try:
        inst = ler_excel(excel, args.sexta_segunda_seguidos)
    except ErroDados as e:
        print(f"ERRO nos dados de {excel.name}:\n{e}", file=sys.stderr)
        return 1
    for a in inst.avisos:
        print(f"Aviso: {a}")
    cal = inst.calendario
    print(f"{len(inst.ucs)} UCs ({len(inst.com_exame)} com exame); época de {cal.dias[0]:%d/%m/%Y} "
          f"a {cal.dias[-1]:%d/%m/%Y} ({len(cal.dias)} dias úteis)")

    if args.so_dat:
        destino = args.dat or SAIDA / "_gerado.dat"
        destino.parent.mkdir(parents=True, exist_ok=True)
        escrever_dat(inst, destino, excel.name)
        print(f"Escrito {destino}")
        return 0

    oplrun = encontrar_oplrun()
    if not oplrun:
        print("ERRO: oplrun não encontrado. Define OPLRUN ou põe-no no PATH.", file=sys.stderr)
        return 1
    print(f"oplrun : {oplrun}")

    try:
        res = correr_modelo(inst, SAIDA, oplrun, excel.name)
    except RuntimeError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1
    if res is None:
        print("\nSem solução: as regras hard não se conseguem cumprir todas com estes dados.", file=sys.stderr)
        conflito = regras_em_conflito(SAIDA, oplrun)
        if conflito:
            print("Restrições em conflito (ver docs/regras.md):", file=sys.stderr)
            for c in conflito:
                print(f"  {c}", file=sys.stderr)
        print(f"Logs em {SAIDA}", file=sys.stderr)
        return 1

    checker.escrever_calendario_csv(res.marcacoes, SAIDA / "calendario.csv")
    gravou = escrever_excel(excel, inst, res.marcacoes)
    print(f"\n{len(res.marcacoes)} exames marcados -> "
          + (f"folha '{FOLHA_OUTPUT}' de {excel.name} e " if gravou else "") + f"{SAIDA / 'calendario.csv'}\n")

    rel = checker.verificar(inst, res.marcacoes)
    checker.imprimir(inst, res.marcacoes, rel)
    problemas = comparar(res.totais, rel)
    if not rel.viavel or problemas:
        print("\nATENÇÃO: o modelo e o checker não concordam:", file=sys.stderr)
        for p in problemas:
            print(f"  {p}", file=sys.stderr)
        if not rel.viavel:
            print("  o calendário do modelo viola regras hard segundo o checker -> BUG", file=sys.stderr)
        return 2
    print("O checker confirma os valores do modelo, regra a regra.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
