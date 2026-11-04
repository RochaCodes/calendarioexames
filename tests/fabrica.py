"""Construtores de instâncias pequenas para os testes."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from instancia import UC, Calendario, Instancia, dias_uteis

SEGUNDA = date(2026, 1, 5)


def dia(n: int) -> date:
    """n-ésimo dia útil a partir de segunda, 05/01/2026 (1 = seg, 5 = sex, 6 = seg seguinte)."""
    return dias_uteis(SEGUNDA, n=n)[-1]


def uc(nome: str, ano: int, fixo: date | None = None, aval: date | None = None, exame: bool = True) -> UC:
    return UC(nome, ano, exame, fixo, aval)


def instancia(ucs, n_dias: int = 10, bloqueios=(), sexta_segunda: bool = False) -> Instancia:
    return Instancia(list(ucs), Calendario(dias_uteis(SEGUNDA, n=n_dias), sexta_segunda), list(bloqueios))


def excel(caminho: Path, linhas, inicio=SEGUNDA, fim=None, indisponibilidade=None) -> Path:
    """Escreve um Excel no formato da folha "input". linhas = (UC, ano, exame, dia fixo, última avaliação)."""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "input"
    ws["D1"], ws["D2"] = inicio, fim
    for r, (nome, ano, exame, fixo, aval) in enumerate(linhas, start=4):
        for col, v in zip((1, 2, 3, 4, 6), (nome, ano, exame, fixo, aval)):
            ws.cell(r, col, v)
    if indisponibilidade is not None:
        wi = wb.create_sheet("indisponibilidade")
        wi.append(["Ano", "De", "Até", "Turno", "Nota"])
        for linha in indisponibilidade:
            wi.append(list(linha))
    wb.save(caminho)
    return caminho
