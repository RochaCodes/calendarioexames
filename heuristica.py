#!/usr/bin/env python3
"""Gerador rápido de calendários, sem CPLEX.

Serve para quando o CPLEX não está instalado (por exemplo, no computador do
secretariado). Não tem regras próprias: o critério é o do checker.py,
comparando primeiro as violações das regras hard e depois o objetivo (com
os mesmos pesos do modelo).

Funciona em dois passos:
  1. construção gulosa: marca primeiro as UCs com menos opções e põe cada uma
     no dia e turno que deixa o calendário melhor;
  2. melhoria local: muda um exame de sítio, ou troca dois exames, enquanto
     isso melhorar o calendário (até não haver melhoria ou acabar o tempo).

Ao contrário do CPLEX, não garante o ótimo nem prova que não há solução.
Se o resultado violar regras hard, pode ser que não haja mesmo solução, ou
que a heurística não a tenha encontrado.

Uso:
    python heuristica.py Dados.xlsx [--saida calendario.csv] [--segundos 10]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import checker
from instancia import TURNOS, ErroDados, Instancia, ler_excel


def _custo(inst: Instancia, ms: list[checker.Marcacao]) -> tuple[int, int]:
    rel = checker.verificar(inst, ms)
    hard = sum(v.custo for v in rel.violacoes if v.regra in checker.REGRAS_HARD)
    return hard, rel.objetivo


def _opcoes(inst: Instancia, nome: str) -> list[tuple]:
    """Dias e turnos possíveis para a UC: o dia fixo, se tiver; senão, os disponíveis para o ano."""
    u = inst.uc(nome)
    dias = [u.dia_fixo] if u.dia_fixo else list(inst.calendario.dias)
    opcoes = [(d, t) for d in dias for t in TURNOS
              if inst.disponivel(u.ano, inst.calendario.indice(d), t)]
    # Sem nenhuma opção disponível, deixa tentar todas (o checker mostra a violação R2).
    return opcoes or [(d, t) for d in dias for t in TURNOS]


def gerar(inst: Instancia, segundos: float = 10.0) -> list[checker.Marcacao]:
    fim = time.monotonic() + segundos
    opcoes = {u.nome: _opcoes(inst, u.nome) for u in inst.com_exame}
    atual: dict[str, checker.Marcacao] = {}

    def lista(sem: str | None = None) -> list[checker.Marcacao]:
        return [m for n, m in atual.items() if n != sem]

    # 1. Construção gulosa: as UCs com menos opções primeiro.
    ordem = sorted(opcoes, key=lambda n: (len(opcoes[n]), inst.uc(n).ano, n))
    for nome in ordem:
        melhor = None
        for d, t in opcoes[nome]:
            m = checker.Marcacao(nome, d, t)
            c = _custo(inst, lista() + [m])
            if melhor is None or c < melhor[0]:
                melhor = (c, m)
        atual[nome] = melhor[1]

    # 2. Melhoria local: mover um exame, ou trocar o dia/turno de dois exames.
    custo = _custo(inst, lista())
    melhorou = True
    while melhorou and time.monotonic() < fim:
        melhorou = False
        for nome in ordem:
            base = lista(sem=nome)
            for d, t in opcoes[nome]:
                m = checker.Marcacao(nome, d, t)
                if m == atual[nome]:
                    continue
                c = _custo(inst, base + [m])
                if c < custo:
                    atual[nome], custo, melhorou = m, c, True
                    base = lista(sem=nome)
            if time.monotonic() >= fim:
                break
        if melhorou or time.monotonic() >= fim:
            continue
        nomes = list(atual)
        for i, a in enumerate(nomes):
            for b in nomes[i + 1:]:
                ma, mb = atual[a], atual[b]
                if (ma.data, ma.turno) not in opcoes[b] or (mb.data, mb.turno) not in opcoes[a]:
                    continue
                novo_a = checker.Marcacao(a, mb.data, mb.turno)
                novo_b = checker.Marcacao(b, ma.data, ma.turno)
                c = _custo(inst, [m for n, m in atual.items() if n not in (a, b)] + [novo_a, novo_b])
                if c < custo:
                    atual[a], atual[b], custo, melhorou = novo_a, novo_b, c, True
            if time.monotonic() >= fim:
                break
    return sorted(atual.values(), key=lambda m: (m.data, m.turno, m.uc))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Gera um calendário sem CPLEX (heurística).")
    ap.add_argument("excel", type=Path)
    ap.add_argument("--saida", type=Path, default=Path("saida") / "calendario-heuristica.csv")
    ap.add_argument("--segundos", type=float, default=10.0, help="tempo máximo da melhoria local")
    ap.add_argument("--sexta-segunda-seguidos", action="store_true")
    args = ap.parse_args(argv)
    try:
        inst = ler_excel(args.excel, args.sexta_segunda_seguidos)
    except ErroDados as e:
        print(f"ERRO nos dados:\n{e}", file=sys.stderr)
        return 1
    ms = gerar(inst, args.segundos)
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    checker.escrever_calendario_csv(ms, args.saida)
    rel = checker.verificar(inst, ms)
    checker.imprimir(inst, ms, rel)
    print(f"\nEscrito {args.saida}")
    return 0 if rel.viavel else 2


if __name__ == "__main__":
    sys.exit(main())
