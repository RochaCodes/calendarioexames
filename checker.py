#!/usr/bin/env python3
"""Checker independente: verifica um calendário de exames regra a regra.

Aceita qualquer calendário: a saída do CPLEX ou um mapa feito à mão (por
exemplo, um mapa aprovado noutro ano). Para cada regra de docs/regras.md
calcula as violações, e no fim o valor do objetivo com os mesmos pesos
do modelo.

As regras estão escritas aqui de raiz, a partir das datas, sem usar o
modelo OPL nem os conjuntos que o .dat lhe passa. Cada regra fica assim
codificada duas vezes, de forma independente: se o modelo e o checker
discordarem, um dos dois tem um bug.

Uso:
    python checker.py Dados.xlsx calendario.csv [--sexta-segunda-seguidos]

calendario.csv tem as colunas UC;Data;Turno (data dd/mm/aaaa ou
aaaa-mm-dd; turno Manhã ou Tarde). O run_cplex.py escreve um em
saida/calendario.csv.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from itertools import combinations
from pathlib import Path

from instancia import (DIAS_SEMANA, MANHA, NOME_TURNO, TARDE, ErroDados,
                       Instancia, ler_excel, ler_turno)

REGRAS_HARD = ("R1_UmExame", "R2_Disponivel", "R3_DiaFixo", "R4_AnosSeguidos")
REGRAS_SOFT = ("S1_DiaSeguido", "S2_Ordem", "S3_Espacamento", "S4_DescansoCurto", "S5_TurnoUnico")


@dataclass(frozen=True)
class Marcacao:
    uc: str
    data: date
    turno: int


@dataclass(frozen=True)
class Violacao:
    regra: str
    descricao: str
    custo: int = 1
    ucs: tuple[str, ...] = ()  # UCs envolvidas (para a interface as destacar)


@dataclass
class Relatorio:
    violacoes: list[Violacao] = field(default_factory=list)
    espacamento: dict[int, int] = field(default_factory=dict)  # ano -> menor distância (dias)
    pesos: dict[str, int] = field(default_factory=dict)

    def de(self, regra: str) -> list[Violacao]:
        return [v for v in self.violacoes if v.regra == regra]

    @property
    def viavel(self) -> bool:
        return not any(v.regra in REGRAS_HARD for v in self.violacoes)

    @property
    def totais(self) -> dict[str, int]:
        t = {r: sum(v.custo for v in self.de(r)) for r in REGRAS_SOFT}
        t["S3_Espacamento"] = sum(self.espacamento.values())
        return t

    @property
    def objetivo(self) -> int:
        t = self.totais
        return sum(self.pesos[r] * t[r] for r in REGRAS_SOFT if r != "S3_Espacamento") \
            - self.pesos["S3_Espacamento"] * t["S3_Espacamento"]


def _anos_vizinhos(a: int, b: int, mesmo_ano: bool = True) -> bool:
    """Anos que não podem ter exames no mesmo dia: anos seguidos e, com a decisão I1, o mesmo ano."""
    return abs(a - b) == 1 or (mesmo_ano and a == b)


def _seguidos(d1: date, d2: date, sexta_segunda: bool) -> bool:
    """d2 é o dia a seguir a d1? Sexta -> segunda só conta se sexta_segunda."""
    salto = (d2 - d1).days
    return salto == 1 or (sexta_segunda and salto == 3 and d1.weekday() == 4)


def verificar(inst: Instancia, marcacoes: list[Marcacao], r4_mesmo_ano: bool | None = None) -> Relatorio:
    """Verifica o calendário regra a regra.

    As leituras das decisões de interpretação vêm da instância: inst.r4_mesmo_ano
    (I1), inst.s2_sentido (I2), calendario.sexta_segunda_seguidos (I3),
    inst.s1_s4_somam (I7), calendario.distancia_dias_uteis (I8),
    inst.s1_s4_por_grupo (I9) e inst.s2_sem_data_no_inicio (I10).
    r4_mesmo_ano, se for dado, sobrepõe-se ao da instância.
    """
    if r4_mesmo_ano is None:
        r4_mesmo_ano = inst.r4_mesmo_ano
    rel = Relatorio(pesos=dict(inst.pesos))
    add = rel.violacoes.append
    dias = set(inst.calendario.dias)
    sexta_segunda = inst.calendario.sexta_segunda_seguidos

    # R1: cada UC com exame final tem exatamente um exame; as outras nenhum.
    por_uc: dict[str, list[Marcacao]] = defaultdict(list)
    for m in marcacoes:
        por_uc[m.uc].append(m)
    for nome, ms in por_uc.items():
        u = inst.uc(nome)
        if u is None:
            add(Violacao("R1_UmExame", f"{nome}: não existe na lista de UCs.", ucs=(nome,)))
        elif not u.exame_final:
            add(Violacao("R1_UmExame", f"{nome}: está marcada, mas não tem exame final nesta época.", ucs=(nome,)))
        elif len(ms) > 1:
            add(Violacao("R1_UmExame", f"{nome}: tem {len(ms)} exames marcados.", len(ms) - 1, (nome,)))
    for u in inst.com_exame:
        if u.nome not in por_uc:
            add(Violacao("R1_UmExame", f"{u.nome}: não tem exame marcado.", ucs=(u.nome,)))

    # Daqui para a frente, só as marcações de UCs com exame (a primeira de cada).
    ex = {nome: ms[0] for nome, ms in por_uc.items() if (u := inst.uc(nome)) and u.exame_final}
    ano = {nome: inst.uc(nome).ano for nome in ex}

    # R2: o dia é da época e o ano da UC está disponível nesse turno.
    for nome, m in ex.items():
        if m.data not in dias:
            add(Violacao("R2_Disponivel", f"{nome}: {_dia(m.data)} não é um dia útil da época.", ucs=(nome,)))
        elif not inst.disponivel(ano[nome], inst.calendario.indice(m.data), m.turno):
            add(Violacao("R2_Disponivel", f"{nome}: o {ano[nome]}.º ano não pode ter exames em "
                                          f"{_dia(m.data)} de {NOME_TURNO[m.turno].lower()}.", ucs=(nome,)))

    # R3: dia fixo respeitado.
    for nome, m in ex.items():
        fixo = inst.uc(nome).dia_fixo
        if fixo and m.data != fixo:
            add(Violacao("R3_DiaFixo", f"{nome}: devia ser em {_dia(fixo)} e está em {_dia(m.data)}.", ucs=(nome,)))

    # R4: dois exames no mesmo dia só se os anos não forem o mesmo nem seguidos.
    for (n1, m1), (n2, m2) in combinations(sorted(ex.items()), 2):
        if m1.data == m2.data and _anos_vizinhos(ano[n1], ano[n2], r4_mesmo_ano):
            add(Violacao("R4_AnosSeguidos", f"{n1} ({ano[n1]}.º) e {n2} ({ano[n2]}.º) no mesmo dia, {_dia(m1.data)}.", ucs=(n1, n2)))

    # S1 e S4 contam no máximo uma vez por unidade e par de dias seguidos. Decisão I9:
    # as unidades são os grupos {a, a+1} (com um só ano, o grupo é esse ano), e um par
    # de exames de um ano do meio conta nos dois grupos; ou, na leitura b, os pares
    # de anos {a, b} com |a - b| <= 1, e cada par de exames conta uma vez.
    if inst.s1_s4_por_grupo:
        unidades = [("anos " + "/".join(f"{a}.º" for a in sorted(g) if a <= inst.anos), {(a, b) for a in g for b in g})
                    for g in ({g, g + 1} for g in range(1, max(inst.anos - 1, 1) + 1))]
    else:
        unidades = [(f"{a}.º ano" if a == b else f"anos {a}.º/{b}.º", {(a, b), (b, a)})
                    for a in range(1, inst.anos + 1) for b in (a, a + 1) if b <= inst.anos]
    por_data: dict[date, list[str]] = defaultdict(list)
    for n in sorted(ex):
        por_data[ex[n].data].append(n)
    pares_seguidos = [(d1, d2) for d1 in sorted(por_data) for d2 in sorted(por_data) if _seguidos(d1, d2, sexta_segunda)]

    for rotulo, pares_anos in unidades:
        for d1, d2 in pares_seguidos:
            pares = [(x, y) for x in por_data[d1] for y in por_data[d2] if (ano[x], ano[y]) in pares_anos]
            curto = [(x, y) for x, y in pares if ex[x].turno == TARDE and ex[y].turno == MANHA]
            # S1: exames da unidade em dias seguidos. Decisão I7: na leitura b, uma tarde
            # seguida da manhã seguinte conta só na S4.
            s1 = pares if inst.s1_s4_somam else [xy for xy in pares if xy not in curto]
            if s1:
                xs, ys = sorted({x for x, _ in s1}), sorted({y for _, y in s1})
                add(Violacao("S1_DiaSeguido", f"{rotulo}: {', '.join(xs)} em {_dia(d1)} e "
                                              f"{', '.join(ys)} em {_dia(d2)}.", ucs=tuple(xs + ys)))
            # S4: tarde de um dia seguida de manhã do dia seguinte, na mesma unidade.
            if curto:
                xs, ys = sorted({x for x, _ in curto}), sorted({y for _, y in curto})
                add(Violacao("S4_DescansoCurto", f"{rotulo}: {', '.join(xs)} em {_dia(d1)} à tarde e "
                                                 f"{', '.join(ys)} em {_dia(d2)} de manhã.", ucs=tuple(xs + ys)))

    # S2: a UC avaliada há mais tempo deve ter o exame antes (com s2_sentido = -1, a
    # avaliada mais recentemente; decisão I2). Custo = atraso + 1, em dias de
    # calendário ou em dias úteis (decisão I8). Sem data da última avaliação, a UC
    # fica de fora ou conta como avaliada no início da época (decisão I10).
    pos = {n: inst.calendario.posicao(m.data) for n, m in ex.items()}
    aval = {n: inst.ultima_aval(inst.uc(n)) for n in ex}
    ordenaveis = [n for n in ex if aval[n] and not inst.uc(n).dia_fixo]

    def avaliada(n: str) -> str:
        return f"avaliada a {aval[n]:%d/%m}" if inst.uc(n).ultima_aval else "sem data de avaliação"

    for n1 in ordenaveis:
        for n2 in ordenaveis:
            antes = aval[n1] < aval[n2] if inst.s2_sentido == 1 else aval[n1] > aval[n2]
            if ano[n1] == ano[n2] and antes and pos[n1] >= pos[n2]:
                add(Violacao("S2_Ordem", f"{n1} ({avaliada(n1)}) devia vir antes de {n2} ({avaliada(n2)}).",
                             pos[n1] - pos[n2] + 1, (n1, n2)))

    # S3: menor distância entre dois exames do mesmo ano (dias de calendário ou úteis, decisão I8).
    for a in sorted(set(ano.values())):
        p = sorted(pos[n] for n in ex if ano[n] == a)
        if len(p) >= 2:
            rel.espacamento[a] = min(y - x for x, y in zip(p, p[1:]))

    # S5: mais de um exame no mesmo turno (qualquer ano).
    por_turno: dict[tuple[date, int], list[str]] = defaultdict(list)
    for n, m in ex.items():
        por_turno[(m.data, m.turno)].append(n)
    for (d, t), nomes in sorted(por_turno.items()):
        if len(nomes) > 1:
            add(Violacao("S5_TurnoUnico", f"{', '.join(sorted(nomes))} em {_dia(d)} de {NOME_TURNO[t].lower()}.",
                         len(nomes) - 1, tuple(sorted(nomes))))
    return rel


# ----------------------------------------------------------------------
# Leitura e relatório
# ----------------------------------------------------------------------

def _dia(d: date) -> str:
    return f"{DIAS_SEMANA[d.weekday()][:3].lower()} {d:%d/%m}"


def _ler_data(s: str) -> date:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(f"data inválida: {s!r} (usa dd/mm/aaaa ou aaaa-mm-dd)")


def ler_calendario_csv(caminho: Path) -> list[Marcacao]:
    texto = caminho.read_text(encoding="utf-8-sig")
    sep = ";" if texto.count(";") >= texto.count(",") else ","
    leitor = csv.DictReader(texto.splitlines(), delimiter=sep)
    em_falta = {"UC", "Data", "Turno"} - set(leitor.fieldnames or [])
    if em_falta:
        raise ErroDados(f"  - {caminho.name}: faltam as colunas {', '.join(sorted(em_falta))} "
                        "(o cabeçalho tem de ser UC;Data;Turno).")
    marcacoes, erros = [], []
    for i, linha in enumerate(leitor, start=2):
        try:
            uc = (linha["UC"] or "").strip()
            if not uc:
                raise ValueError("falta a UC")
            turno = ler_turno(linha["Turno"])
            if turno is None:
                raise ValueError("falta o turno")
            marcacoes.append(Marcacao(uc, _ler_data(linha["Data"] or ""), turno))
        except ValueError as e:
            erros.append(f"  - {caminho.name}, linha {i}: {e}")
    if erros:
        raise ErroDados("\n".join(erros))
    return marcacoes


def escrever_calendario_csv(marcacoes: list[Marcacao], caminho: Path) -> None:
    with open(caminho, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["UC", "Data", "Turno"])
        for m in sorted(marcacoes, key=lambda m: (m.data, m.turno, m.uc)):
            w.writerow([m.uc, f"{m.data:%d/%m/%Y}", NOME_TURNO[m.turno]])


def imprimir(inst: Instancia, marcacoes: list[Marcacao], rel: Relatorio) -> None:
    anos = range(1, inst.anos + 1)
    celula: dict[tuple[date, int], list[str]] = defaultdict(list)
    for m in marcacoes:
        u = inst.uc(m.uc)
        if u:
            celula[(m.data, u.ano)].append(f"{m.uc} ({NOME_TURNO[m.turno][0]})")
    larg = max([12] + [len(", ".join(v)) + 2 for v in celula.values()])
    print(f"{'Dia':<11}" + "".join(f"{f'{a}.º ano':<{larg}}" for a in anos))
    for d in inst.calendario.dias:
        print(f"{_dia(d):<11}" + "".join(f"{', '.join(celula.get((d, a), ['-'])):<{larg}}" for a in anos))
    fora = sorted({m.data for m in marcacoes} - set(inst.calendario.dias))
    for d in fora:
        print(f"{_dia(d):<11}" + "".join(f"{', '.join(celula.get((d, a), ['-'])):<{larg}}" for a in anos)
              + "  <- fora da época")

    print("\nRegras hard:")
    for r in REGRAS_HARD:
        vs = rel.de(r)
        print(f"  {r:<17} {'ok' if not vs else f'{len(vs)} violação(ões)'}")
        for v in vs:
            print(f"      {v.descricao}")
    print("\nRegras soft (custo x peso):")
    t = rel.totais
    for r in REGRAS_SOFT:
        if r == "S3_Espacamento":
            por_ano = ", ".join(f"{a}.º ano {d}" for a, d in rel.espacamento.items()) or "nenhum ano com 2 exames"
            print(f"  {r:<17} {t[r]:>3} x -{rel.pesos[r]}   (menor distância em dias: {por_ano})")
            continue
        print(f"  {r:<17} {t[r]:>3} x {rel.pesos[r]}")
        for v in rel.de(r):
            print(f"      {v.descricao}" + (f"  [custo {v.custo}]" if v.custo != 1 else ""))
    print(f"\nObjetivo = {rel.objetivo}" + ("" if rel.viavel else "   (calendário INVIÁVEL: viola regras hard)"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verifica um calendário de exames regra a regra.")
    ap.add_argument("excel", type=Path, help="Excel com a folha 'input' (a instância)")
    ap.add_argument("calendario", type=Path, help="CSV com as colunas UC;Data;Turno")
    ap.add_argument("--sexta-segunda-seguidos", action="store_true",
                    help="sexta -> segunda conta como dias seguidos (S1, S4)")
    args = ap.parse_args(argv)
    try:
        inst = ler_excel(args.excel, args.sexta_segunda_seguidos)
        marcacoes = ler_calendario_csv(args.calendario)
    except ErroDados as e:
        print(f"ERRO nos dados:\n{e}", file=sys.stderr)
        return 1
    for a in inst.avisos:
        print(f"Aviso: {a}")
    rel = verificar(inst, marcacoes)
    imprimir(inst, marcacoes, rel)
    return 0 if rel.viavel else 2


if __name__ == "__main__":
    sys.exit(main())
