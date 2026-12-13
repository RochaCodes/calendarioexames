#!/usr/bin/env python3
"""Exemplos que distinguem leituras: perguntas concretas para resolver ambiguidades.

Para cada ponto de variação executável (docs/ambiguidades.json), gera dois
calendários que diferem só nessa ambiguidade e pergunta qual seria aceite.
Uma pessoa responde mais facilmente a "aceitaria este calendário?" do que a
"concorda com a decisão I1?", e cada resposta passa a ser uma prova
(ambiguidades.respostas_humanas) e, no fundo, um caso de teste.

Como se gera cada par (calendário A, calendário B):
  1. resolve-se o problema com cada leitura (as outras ficam na leitura atual);
  2. se os dois calendários forem diferentes, são esses os exemplos;
  3. se forem iguais e o ponto tiver uma "receita" para forçar a diferença
     (I1, I6), fixa-se o dia de uma ou duas UCs para obter um calendário
     válido na leitura permissiva e inválido na restritiva;
  4. se mesmo assim forem iguais, a ambiguidade não muda nada nesta
     instância e não é preciso decidi-la para este ano.

Resolve com o CPLEX, se estiver instalado, ou com a heurística.

Uso:
    python exemplos.py Dados.xlsx          # escreve saida/exemplos.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import replace
from datetime import datetime
from itertools import combinations
from pathlib import Path

import ambiguidades as amb
import checker
from instancia import TURNOS, ErroDados, Instancia, NOME_TURNO, ler_excel, texto_dat

PROJETO = Path(__file__).resolve().parent
SAIDA = PROJETO / "saida"
EXEMPLOS_JSON = SAIDA / "exemplos.json"
MAX_TENTATIVAS = 6
MAX_DESTAQUE = 6


# ----------------------------------------------------------------------
# Resolver (CPLEX ou heurística)
# ----------------------------------------------------------------------

class Resolvedor:
    def __init__(self, motor: str = "auto", segundos: float = 5.0):
        import run_cplex
        self.oplrun = run_cplex.encontrar_oplrun() if motor in ("auto", "cplex") else None
        if motor == "cplex" and not self.oplrun:
            raise RuntimeError("o CPLEX (oplrun) não está instalado")
        self.motor = "CPLEX" if self.oplrun else "heurística"
        self.segundos = segundos

    def __call__(self, inst: Instancia) -> list[checker.Marcacao] | None:
        if self.oplrun:
            import run_cplex
            res = run_cplex.correr_modelo(inst, SAIDA / "exemplos-tmp", self.oplrun)
            return res.marcacoes if res else None
        import heuristica
        ms = heuristica.gerar(inst, self.segundos)
        return ms if checker.verificar(inst, ms).viavel else None


def _chave(ms: list[checker.Marcacao]) -> frozenset:
    return frozenset((m.uc, m.data, m.turno) for m in ms)


def _fixar(inst: Instancia, fixos: dict[str, object]) -> Instancia:
    return replace(inst, ucs=[replace(u, dia_fixo=fixos[u.nome]) if u.nome in fixos else u for u in inst.ucs])


# ----------------------------------------------------------------------
# Receitas para forçar a diferença (pontos hard)
# ----------------------------------------------------------------------

def _forcar_i1(inst: Instancia):
    """Leitura permissiva a (só anos seguidos): dois exames do mesmo ano no mesmo dia."""
    livres = [u for u in inst.com_exame if not u.dia_fixo]
    cal = inst.calendario
    for u1, u2 in combinations(livres, 2):
        if u1.ano != u2.ano:
            continue
        for i, d in enumerate(cal.dias, start=1):
            if all(inst.disponivel(u1.ano, i, t) for t in TURNOS):
                yield {u1.nome: d, u2.nome: d}, f"{u1.nome} e {u2.nome} ({u1.ano}.º ano) fixadas no mesmo dia, {d:%d/%m}"
                break


def _forcar_i6(inst: Instancia):
    """Leitura permissiva b (sem bloqueio): um exame do 1.º ano na 1.ª semana."""
    for u in [u for u in inst.com_exame if not u.dia_fixo and u.ano == 1]:
        for d in inst.calendario.dias[:5]:
            yield {u.nome: d}, f"{u.nome} (1.º ano) fixada na 1.ª semana, {d:%d/%m}"


RECEITAS = {"I1": ("a", _forcar_i1), "I6": ("b", _forcar_i6)}


# ----------------------------------------------------------------------
# Gerar
# ----------------------------------------------------------------------

def _destaque(p: dict, inst: Instancia, ms: list[checker.Marcacao], outra: dict) -> list[str]:
    """O que, neste calendário, a outra leitura veria como problema, ou como problema maior.

    Compara por (regra, UCs) e custo, não pelo texto: a mesma violação pode ter outro
    texto ou contar mais vezes na outra leitura (I9). A S3 não tem violações: conta se
    a outra leitura vir os exames de um ano mais perto uns dos outros (I8).
    """
    rel_o = checker.verificar(amb.aplicar(inst, outra["parametros"]), ms)
    rel_b = checker.verificar(inst, ms)
    base = Counter()
    for v in rel_b.violacoes:
        if v.regra in p["regras"]:
            base[(v.regra, frozenset(v.ucs))] += v.custo
    res, vistos = [], Counter()
    for v in rel_o.violacoes:
        if v.regra not in p["regras"]:
            continue
        k = (v.regra, frozenset(v.ucs))
        vistos[k] += v.custo
        if vistos[k] > base[k]:
            res.append(v.descricao)
    if "S3_Espacamento" in p["regras"]:
        for a, d in sorted(rel_b.espacamento.items()):
            o = rel_o.espacamento.get(a, d)
            if o < d:
                res.append(f"{a}.º ano: a menor distância entre dois exames passa de {d} para {o} dia(s).")
    return res


def _mesmos_dados(i1: Instancia, i2: Instancia) -> bool:
    """As duas instâncias são o mesmo problema? Sim, se derem o mesmo .dat: o .dat tem tudo o
    que o modelo e o checker usam (por exemplo, a disponibilidade efetiva e não os bloqueios)."""
    return texto_dat(i1) == texto_dat(i2)


def _cal_json(inst: Instancia, ms: list[checker.Marcacao]) -> list[dict]:
    return [{"uc": m.uc, "ano": inst.uc(m.uc).ano if inst.uc(m.uc) else None, "data": m.data.isoformat(),
             "turno": m.turno} for m in sorted(ms, key=lambda m: (m.data, m.turno, m.uc))]


def gerar_exemplos(inst: Instancia, resolver: Resolvedor | None = None, pontos: list[dict] | None = None) -> dict:
    resolver = resolver or Resolvedor()
    pontos = pontos if pontos is not None else amb.ler_pontos()
    cache: dict = {}

    def resolver_com(inst_l: Instancia):
        k = texto_dat(inst_l)  # o mesmo .dat é o mesmo problema, seja qual for a leitura
        if k not in cache:
            cache[k] = resolver(inst_l)
        return cache[k]

    exemplos, sem_diferenca = [], []
    for p in pontos:
        if not amb.executavel(p) or len(p["leituras"]) != 2:
            continue
        la, lb = p["leituras"]
        inst_a, inst_b = amb.aplicar(inst, la["parametros"]), amb.aplicar(inst, lb["parametros"])
        if _mesmos_dados(inst_a, inst_b):
            sem_diferenca.append({"ponto": p["id"], "pergunta": p["pergunta"],
                                  "motivo": "as duas leituras dão os mesmos dados (por exemplo, a indisponibilidade "
                                            "já está explícita no Excel): não é preciso decidir para estes dados"})
            continue
        cal_a, cal_b = resolver_com(inst_a), resolver_com(inst_b)
        if not cal_a or not cal_b:
            sem_diferenca.append({"ponto": p["id"], "pergunta": p["pergunta"],
                                  "motivo": "não há solução com uma das leituras"})
            continue
        # Só há diferença real se um dos calendários tiver problemas na outra leitura.
        # Dois ótimos empatados que cumprem as duas leituras não distinguem nada.
        dest_a, dest_b = _destaque(p, inst_a, cal_a, lb), _destaque(p, inst_b, cal_b, la)
        if _chave(cal_a) == _chave(cal_b):  # o mesmo calendário não serve de pergunta
            dest_a, dest_b = [], []
        forcado = ""
        if not dest_a and not dest_b and p["id"] in RECEITAS:
            permissiva, receita = RECEITAS[p["id"]]
            inst_p = inst_a if permissiva == la["id"] else inst_b
            for n, (fixos, texto) in enumerate(receita(inst_p)):
                if n >= MAX_TENTATIVAS:
                    break
                cal_f = resolver_com(_fixar(inst_p, fixos))
                if cal_f:
                    if permissiva == la["id"]:
                        cal_a, dest_a = cal_f, _destaque(p, inst_a, cal_f, lb)
                        cal_b = resolver_com(inst_b)
                    else:
                        cal_b, dest_b = cal_f, _destaque(p, inst_b, cal_f, la)
                        cal_a = resolver_com(inst_a)
                    forcado = texto
                    break
        if not dest_a and not dest_b:
            sem_diferenca.append({"ponto": p["id"], "pergunta": p["pergunta"],
                                  "motivo": "as duas leituras dão calendários igualmente bons nas duas leituras: "
                                            "não é preciso decidir para estes dados"})
            continue
        # A é sempre o calendário que a outra leitura veria com problemas.
        if not dest_a and dest_b:
            (la, cal_a, inst_a, dest_a), (lb, cal_b, inst_b, dest_b) = (lb, cal_b, inst_b, dest_b), (la, cal_a, inst_a, dest_a)
        pos_a = {m.uc: (m.data, m.turno) for m in cal_a}
        pos_b = {m.uc: (m.data, m.turno) for m in cal_b}
        hard = any(r in checker.REGRAS_HARD for r in p["regras"])
        exemplos.append({
            "id": f"{p['id']}-1",
            "ponto": p["id"],
            "pergunta_ponto": p["pergunta"],
            "pergunta": "Qual destes calendários aceitaria?",
            "leitura_A": la["id"], "texto_A": la["texto"],
            "leitura_B": lb["id"], "texto_B": lb["texto"],
            # "Os dois servem" quer dizer que o calendário A é aceitável: para um ponto hard, isso
            # confirma a leitura permissiva (a do A). Para um ponto soft, quer dizer que é indiferente.
            "se_ambos": la["id"] if hard else None,
            "destaque_A": dest_a[:MAX_DESTAQUE], "n_destaque_A": len(dest_a),
            "destaque_B": dest_b[:MAX_DESTAQUE], "n_destaque_B": len(dest_b),
            "forcado": forcado,
            "diferencas": sorted(u for u in pos_a.keys() | pos_b.keys() if pos_a.get(u) != pos_b.get(u)),
            "calendario_A": _cal_json(inst, cal_a), "calendario_B": _cal_json(inst, cal_b),
        })
    return {"gerado": datetime.now().isoformat(timespec="seconds"), "motor": resolver.motor,
            "exemplos": exemplos, "sem_diferenca": sem_diferenca}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Gera exemplos que distinguem as leituras das regras ambíguas.")
    ap.add_argument("excel", type=Path)
    ap.add_argument("--motor", choices=("auto", "cplex", "heuristica"), default="auto")
    ap.add_argument("--saida", type=Path, default=EXEMPLOS_JSON)
    args = ap.parse_args(argv)
    try:
        inst = ler_excel(args.excel)
    except ErroDados as e:
        print(f"ERRO nos dados:\n{e}", file=sys.stderr)
        return 1
    res = gerar_exemplos(inst, Resolvedor(args.motor))
    res["instancia"] = args.excel.name
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    args.saida.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Motor: {res['motor']}")
    for e in res["exemplos"]:
        print(f"\n{e['id']}: {e['pergunta_ponto']}")
        print(f"  A (leitura {e['leitura_A']}): {e['texto_A']}")
        for d in e["destaque_A"]:
            print(f"     -> {d}")
        print(f"  B (leitura {e['leitura_B']}): {e['texto_B']}")
        if e["forcado"]:
            print(f"  (para mostrar a diferença: {e['forcado']})")
        print(f"  UCs que mudam: {', '.join(e['diferencas'])}")
    for s in res["sem_diferenca"]:
        print(f"\n{s['ponto']}: {s['motivo']}")
    print(f"\nEscrito {args.saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
