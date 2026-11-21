"""Catálogo de regras, lido de docs/regras.md.

O docs/regras.md é a fonte única do texto das regras: id, regra, tipo, peso,
fonte, decisões de interpretação e citação literal das fontes. A interface e
a validação leem-no daqui, para não haver duas versões do mesmo texto.

A cadeia de rastreabilidade de uma violação é:
    violação (checker) -> regra (id) -> fonte + citação -> decisões de interpretação
"""
from __future__ import annotations

import re
from pathlib import Path

REGRAS_MD = Path(__file__).resolve().parent / "docs" / "regras.md"
POR_PREENCHER = "por preencher"


def _sem_md(s: str) -> str:
    return re.sub(r"\*\*|`", "", s).strip()


def ler_regras(caminho: Path = REGRAS_MD) -> dict:
    """Devolve {"regras", "decisoes", "fontes", "citacoes", "emFalta"}.

    regras:   [{id, texto, tipo, peso, fonte, decisoes: [I1, ...], citacao}]
    decisoes: {I1: texto}
    fontes:   {E: descrição do documento}
    citacoes: {id da regra: citação literal da fonte}  (secção "Citações das fontes")
    emFalta:  regras das fontes que o modelo ainda não tem
    """
    texto = caminho.read_text(encoding="utf-8")
    seccoes = re.split(r"^## ", texto, flags=re.MULTILINE)

    def seccao(titulo: str) -> str:
        return next((s for s in seccoes if s.startswith(titulo)), "")

    def linhas_tabela(s: str) -> list[list[str]]:
        linhas = []
        for l in s.splitlines():
            if l.startswith("|") and not re.match(r"^\|[\s\-|]+\|$", l):
                linhas.append([c.strip() for c in l.strip().strip("|").split("|")])
        return linhas[1:]  # sem o cabeçalho

    citacoes = {}
    for m in re.finditer(r"^- `?(\w+)`?:\s*(.+)$", seccao("Citações das fontes"), flags=re.MULTILINE):
        citacoes[m.group(1)] = m.group(2).strip()

    regras = []
    for c in linhas_tabela(seccao("Regras no modelo")):
        if len(c) < 6:
            continue
        rid = _sem_md(c[0])
        regras.append({"id": rid, "texto": _sem_md(c[1]), "tipo": c[2], "peso": c[3], "fonte": c[4],
                       "decisoes": re.findall(r"I\d+", c[5]), "citacao": citacoes.get(rid, POR_PREENCHER)})

    decisoes = {}
    for m in re.finditer(r"^- \*\*(I\d+)\.\*\*\s+(.*?)(?=^- \*\*I\d+\.|\Z)",
                         seccao("Decisões de interpretação"), flags=re.MULTILINE | re.DOTALL):
        decisoes[m.group(1)] = _sem_md(" ".join(m.group(2).split()))

    fontes = {m.group(1): _sem_md(m.group(2))
              for m in re.finditer(r"^- \*\*\[(\w)\]\*\*:\s*(.*)$", texto, flags=re.MULTILINE)}

    em_falta = [{"regra": _sem_md(c[0]), "fonte": c[1], "nota": _sem_md(c[2])}
                for c in linhas_tabela(seccao("Regras das fontes que o modelo ainda não tem")) if len(c) >= 3]
    return {"regras": regras, "decisoes": decisoes, "fontes": fontes, "citacoes": citacoes, "emFalta": em_falta}


def regra(cat: dict, rid: str) -> dict:
    return next((r for r in cat["regras"] if r["id"] == rid),
                {"id": rid, "texto": rid, "tipo": "", "peso": "", "fonte": "", "decisoes": [], "citacao": POR_PREENCHER})
