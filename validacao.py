#!/usr/bin/env python3
"""Validação das regras contra mapas de exames de anos anteriores.

Pergunta central: as regras (e as decisões de interpretação) descrevem bem
os mapas que foram de facto aprovados? Faz três análises, e cada resultado
fica ligado à regra, à citação da fonte e às decisões (catalogo.py):

1. Mapas aprovados (deteta regras DEMASIADO FORTES).
   Um mapa aprovado foi aceite por quem marca os exames. Se viola uma regra
   hard, ou a regra é mais forte do que a prática, ou a interpretação está
   errada, ou houve uma exceção. As regras soft mostram com que frequência
   a preferência é cumprida na prática.

2. Pontos de variação (ambiguidades.py, docs/ambiguidades.json).
   Para cada decisão de interpretação, verifica os mapas com todas as
   leituras executáveis, junta as respostas da secretaria e o registo de
   decisões, e diz o estado de cada ponto (resolvido, provável, indício,
   em conflito, em aberto).

3. Faltas semeadas (deteta regras DEMASIADO FRACAS).
   A partir de cada mapa, gera mutantes que violam de propósito uma regra
   hard (tirar um exame, pôr dois anos seguidos no mesmo dia, ...) e confirma
   que a verificação os rejeita com a regra certa. Um mutante que passa
   indica uma regra fraca ou em falta. Hoje testa o checker; a mesma bateria
   serve para testar restrições geradas automaticamente (por um LLM).

Estrutura de historico/ (uma pasta por mapa):
    historico/<nome>/mapa.csv        UC;Data;Turno (obrigatório)
    historico/<nome>/meta.json       descrição, ano letivo, época, estado, fonte, datas
    historico/<nome>/instancia.xlsx  o Excel desse ano, se existir (como em run_cplex.py)
    historico/<nome>/ucs.csv         UC;Ano, quando não há Excel

Uso:
    python validacao.py                      # todos os mapas em historico/
    python validacao.py historico/2024-25-1S # só um
    python validacao.py --relatorio saida/validacao.md
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import ambiguidades
import catalogo
import checker
from instancia import TARDE, TURNOS, UC, Bloqueio, Calendario, ErroDados, Instancia, dias_uteis, ler_excel

PROJETO = Path(__file__).resolve().parent
HISTORICO = PROJETO / "historico"
MAX_EXEMPLOS = 5
MAX_MUTANTES_POR_REGRA = 12


# ----------------------------------------------------------------------
# Carregar mapas
# ----------------------------------------------------------------------

@dataclass
class Mapa:
    nome: str
    meta: dict
    inst: Instancia
    marcacoes: list[checker.Marcacao]
    com_excel: bool
    avisos: list[str] = field(default_factory=list)

    @property
    def aprovado(self) -> bool:
        return self.meta.get("estado", "aprovado") == "aprovado"

    @property
    def sintetico(self) -> bool:
        return bool(self.meta.get("sintetico"))

    @property
    def porque_nao_conta(self) -> str:
        """Vazio se o mapa conta como prova; senão, o motivo."""
        if not self.aprovado:
            return "não é um mapa aprovado"
        if self.sintetico:
            return "mapa sintético"
        if self.meta.get("prova") is False:
            return self.meta.get("prova_motivo", "marcado no meta.json como não sendo prova")
        return ""

    @property
    def conta_como_prova(self) -> bool:
        """Só os mapas aprovados, reais e sem "prova": false servem de prova sobre as regras."""
        return not self.porque_nao_conta


def _data(s: str) -> date:
    return date.fromisoformat(s)


def _ler_ucs_csv(caminho: Path) -> dict[str, int]:
    texto = caminho.read_text(encoding="utf-8-sig")
    sep = ";" if texto.count(";") >= texto.count(",") else ","
    anos = {}
    for i, l in enumerate(csv.DictReader(texto.splitlines(), delimiter=sep), start=2):
        try:
            anos[l["UC"].strip()] = int(l["Ano"])
        except (KeyError, TypeError, ValueError):
            raise ErroDados(f"  - {caminho.name}, linha {i}: precisa das colunas UC;Ano com o ano inteiro.")
    return anos


def carregar_mapa(pasta: Path) -> Mapa:
    """Lê uma pasta de historico/. Sem Excel, a instância é construída a partir do mapa.

    Sem Excel não se sabe que UCs tinham dia fixo nem a data da última avaliação,
    por isso a R3 e a S2 ficam sem efeito. Também não se aplica a indisponibilidade
    por omissão (I6): a I6 é uma das decisões que a validação testa.
    """
    meta = json.loads((pasta / "meta.json").read_text(encoding="utf-8")) if (pasta / "meta.json").exists() else {}
    marcacoes = checker.ler_calendario_csv(pasta / "mapa.csv")
    avisos = []
    if (pasta / "instancia.xlsx").exists():
        inst = ler_excel(pasta / "instancia.xlsx")
        avisos += inst.avisos
        return Mapa(pasta.name, meta, inst, marcacoes, True, avisos)

    if not (pasta / "ucs.csv").exists():
        raise ErroDados(f"  - {pasta.name}: falta instancia.xlsx ou ucs.csv (UC;Ano).")
    anos = _ler_ucs_csv(pasta / "ucs.csv")
    sem_ano = sorted({m.uc for m in marcacoes} - set(anos))
    if sem_ano:
        raise ErroDados(f"  - {pasta.name}: o mapa tem UCs que não estão em ucs.csv: {', '.join(sem_ano)}.")
    datas = sorted(m.data for m in marcacoes)
    inicio = _data(meta["inicio"]) if "inicio" in meta else datas[0]
    fim = _data(meta["fim"]) if "fim" in meta else datas[-1]
    while inicio.weekday() >= 5:
        inicio += timedelta(days=1)
    no_mapa = {m.uc for m in marcacoes}
    ucs = [UC(nome, ano, nome in no_mapa, None, None) for nome, ano in sorted(anos.items())]
    bloqueios = [Bloqueio(b.get("ano"), _data(b["de"]), _data(b.get("ate", b["de"])), b.get("turno"), b.get("nota", ""))
                 for b in meta.get("indisponibilidade", [])]
    inst = Instancia(ucs, Calendario(dias_uteis(inicio, fim)), bloqueios)
    avisos.append("sem instancia.xlsx: R3 (dia fixo) e S2 (ordem) não se podem verificar.")
    return Mapa(pasta.name, meta, inst, marcacoes, False, avisos)


def carregar_todos(caminhos: list[Path]) -> tuple[list[Mapa], list[str]]:
    pastas = []
    for c in caminhos:
        if (c / "mapa.csv").exists():
            pastas.append(c)
        else:
            pastas += sorted(p for p in c.iterdir() if (p / "mapa.csv").exists())
    mapas, erros = [], []
    for p in pastas:
        try:
            mapas.append(carregar_mapa(p))
        except (ErroDados, ValueError, KeyError) as e:
            erros.append(f"{p.name}: {e}")
    return mapas, erros


# ----------------------------------------------------------------------
# 1. Mapas aprovados
# ----------------------------------------------------------------------

def analisar_regras(mapas: list[Mapa]) -> dict[str, dict]:
    """Por regra: em quantos mapas aprovados é violada e com que exemplos.

    Os mapas aprovados que não contam como prova (sintéticos, ou com "prova": false)
    aparecem nos exemplos, mas ficam fora das contagens.
    """
    res: dict[str, dict] = {}
    for rid in checker.REGRAS_HARD + checker.REGRAS_SOFT:
        res[rid] = {"mapas": {}, "violada_em": 0, "aplicavel_em": 0}
    for mp in mapas:
        if not mp.aprovado:
            continue
        rel = checker.verificar(mp.inst, mp.marcacoes)
        conta = mp.conta_como_prova
        for rid in res:
            aplicavel = mp.com_excel or rid not in ("R3_DiaFixo", "S2_Ordem")
            if not aplicavel:
                continue
            vs = rel.de(rid)
            res[rid]["mapas"][mp.nome] = {
                "n": len(vs), "custo": sum(v.custo for v in vs), "conta": conta,
                "exemplos": [v.descricao for v in vs[:MAX_EXEMPLOS]],
            }
            if conta:
                res[rid]["aplicavel_em"] += 1
                res[rid]["violada_em"] += bool(vs)
        res["S3_Espacamento"]["mapas"][mp.nome] = {"n": 0, "custo": sum(rel.espacamento.values()), "conta": conta,
                                                  "exemplos": [f"{a}.º ano: {d} dias" for a, d in rel.espacamento.items()]}
    return res


def veredicto(rid: str, info: dict) -> str:
    n, k = info["aplicavel_em"], info["violada_em"]
    if n == 0:
        return "não se pode verificar com estes dados"
    if rid == "S3_Espacamento":
        return "recompensa (não há violação; ver distâncias)"
    if rid in checker.REGRAS_HARD:
        if k == 0:
            return f"consistente com os {n} mapas aprovados"
        return (f"VIOLADA em {k} de {n} mapas aprovados: a regra é mais forte do que a prática, "
                "a interpretação está errada, ou houve uma exceção")
    return f"preferência não cumprida em {k} de {n} mapas aprovados"


# ----------------------------------------------------------------------
# 2. Variantes de interpretação
# ----------------------------------------------------------------------

def analisar_decisoes(mapas: list[Mapa]) -> list[dict]:
    """Para cada ponto de variação: as provas dos mapas aprovados, as respostas e o estado."""
    pontos = ambiguidades.ler_pontos()
    humanas = ambiguidades.respostas_humanas(pontos)
    registo = ambiguidades.ler_registo()
    # Um mapa sintético, ou marcado com "prova": false, não é prova sobre a prática real.
    aprovados = [mp for mp in mapas if mp.conta_como_prova]
    res = []
    for pt in pontos:
        evid = {}
        if ambiguidades.mapas_distinguem(pt):
            for mp in aprovados:
                # Sem o Excel desse ano, a S2 não tem datas de avaliação e não distingue nada.
                if not mp.com_excel and pt["regras"] == ["S2_Ordem"]:
                    continue
                evid[mp.nome] = ambiguidades.evidencia_mapa(pt, mp.inst, mp.marcacoes)
        res.append({"ponto": pt, "evidencias": evid, "humanas": humanas.get(pt["id"], []),
                    "estado": ambiguidades.estado(pt, evid, humanas.get(pt["id"], []), registo)})
    return res


# ----------------------------------------------------------------------
# 3. Faltas semeadas (mutantes)
# ----------------------------------------------------------------------

@dataclass
class Mutante:
    regra: str          # regra que o mutante devia violar
    descricao: str
    marcacoes: list[checker.Marcacao]


def gerar_mutantes(mp: Mapa) -> list[Mutante]:
    inst, ms = mp.inst, mp.marcacoes
    cal = inst.calendario
    por_uc = {m.uc: m for m in ms}
    ano = {m.uc: inst.uc(m.uc).ano for m in ms if inst.uc(m.uc)}
    muts: list[Mutante] = []

    def sem(uc: str) -> list[checker.Marcacao]:
        return [m for m in ms if m.uc != uc]

    # R1: tirar um exame; marcar um exame duas vezes.
    for m in ms[:MAX_MUTANTES_POR_REGRA // 2]:
        muts.append(Mutante("R1_UmExame", f"tirar o exame de {m.uc}", sem(m.uc)))
        outro = next((d for d in cal.dias if d != m.data), None)
        if outro:
            muts.append(Mutante("R1_UmExame", f"marcar {m.uc} duas vezes",
                                ms + [checker.Marcacao(m.uc, outro, m.turno)]))

    # R2: exame num sábado, fora da época, ou num turno bloqueado para o ano.
    for m in ms[:MAX_MUTANTES_POR_REGRA // 3]:
        sabado = cal.dias[0] + timedelta(days=5 - cal.dias[0].weekday())
        muts.append(Mutante("R2_Disponivel", f"{m.uc} num sábado ({sabado:%d/%m})",
                            sem(m.uc) + [checker.Marcacao(m.uc, sabado, m.turno)]))
        depois = cal.dias[-1] + timedelta(days=1 if cal.dias[-1].weekday() < 4 else 3)
        muts.append(Mutante("R2_Disponivel", f"{m.uc} depois do fim da época ({depois:%d/%m})",
                            sem(m.uc) + [checker.Marcacao(m.uc, depois, m.turno)]))
    for m in ms:
        a = ano.get(m.uc)
        livre = next(((d, t) for i, d in enumerate(cal.dias, start=1) for t in TURNOS
                      if a and not inst.disponivel(a, i, t)), None)
        if livre:
            muts.append(Mutante("R2_Disponivel", f"{m.uc} num turno bloqueado para o {a}.º ano ({livre[0]:%d/%m})",
                                sem(m.uc) + [checker.Marcacao(m.uc, livre[0], livre[1])]))
            break

    # R3: mudar de dia um exame com dia fixo.
    for u in [u for u in inst.com_exame if u.dia_fixo and u.nome in por_uc][:MAX_MUTANTES_POR_REGRA]:
        outro = next((d for d in cal.dias if d != u.dia_fixo), None)
        if outro:
            muts.append(Mutante("R3_DiaFixo", f"tirar {u.nome} do dia fixo {u.dia_fixo:%d/%m}",
                                sem(u.nome) + [checker.Marcacao(u.nome, outro, por_uc[u.nome].turno)]))

    # R4: pôr um exame no dia de outro de um ano seguido (não depende da decisão I1).
    n = 0
    for m1 in ms:
        for m2 in ms:
            if n >= MAX_MUTANTES_POR_REGRA:
                break
            if m1.uc != m2.uc and m1.uc in ano and m2.uc in ano and abs(ano[m1.uc] - ano[m2.uc]) == 1 \
                    and m1.data != m2.data:
                turno = TARDE if m2.turno != TARDE else TURNOS[0]
                muts.append(Mutante("R4_AnosSeguidos",
                                    f"{m1.uc} ({ano[m1.uc]}.º) no dia de {m2.uc} ({ano[m2.uc]}.º), {m2.data:%d/%m}",
                                    sem(m1.uc) + [checker.Marcacao(m1.uc, m2.data, turno)]))
                n += 1
    return muts


def analisar_mutantes(mp: Mapa) -> dict[str, dict]:
    """Um mutante é detetado se tiver mais violações da regra-alvo do que o mapa original."""
    base = Counter(v.regra for v in checker.verificar(mp.inst, mp.marcacoes).violacoes)
    res: dict[str, dict] = {r: {"gerados": 0, "detetados": 0, "falhados": []} for r in checker.REGRAS_HARD}
    for mu in gerar_mutantes(mp):
        rel = checker.verificar(mp.inst, mu.marcacoes)
        detetado = sum(1 for v in rel.violacoes if v.regra == mu.regra) > base[mu.regra]
        r = res[mu.regra]
        r["gerados"] += 1
        if detetado:
            r["detetados"] += 1
        else:
            r["falhados"].append(mu.descricao)
    return res


# ----------------------------------------------------------------------
# Relatório
# ----------------------------------------------------------------------

def relatorio(mapas: list[Mapa], erros: list[str]) -> str:
    cat = catalogo.ler_regras()
    regras = analisar_regras(mapas)
    decisoes = analisar_decisoes(mapas)
    linhas: list[str] = []
    w = linhas.append

    w("# Validação das regras contra mapas de anos anteriores\n")
    aprovados = [mp for mp in mapas if mp.aprovado]
    w(f"{len(mapas)} mapa(s), {len(aprovados)} aprovado(s).\n")
    if any(mp.sintetico for mp in mapas):
        w("> **Atenção:** há mapas SINTÉTICOS (marcados abaixo). Servem para testar a ferramenta, "
          "não dizem nada sobre a prática real.\n")
    for e in erros:
        w(f"- ERRO ao ler {e}")
    w("\n## Mapas\n")
    w("| Mapa | Ano letivo | Época | Estado | Exames | Excel | Fonte |")
    w("|---|---|---|---|---|---|---|")
    for mp in mapas:
        m = mp.meta
        w(f"| {mp.nome}{' (sintético)' if mp.sintetico else ''} | {m.get('ano_letivo', '?')} | {m.get('epoca', '?')} "
          f"| {m.get('estado', 'aprovado')} | {len(mp.marcacoes)} | {'sim' if mp.com_excel else 'não'} | {m.get('fonte', '?')} |")
    for mp in mapas:
        for a in mp.avisos:
            w(f"\n- {mp.nome}: {a}")
    fora = [mp for mp in mapas if mp.aprovado and not mp.conta_como_prova]
    if fora:
        w("\n**Não contam como prova** (aparecem nos exemplos, mas não nas contagens nem nas decisões): "
          + "; ".join(f"{mp.nome} ({mp.porque_nao_conta})" for mp in fora) + ".")

    w("\n## 1. Regras contra os mapas aprovados\n")
    w("Uma regra hard violada num mapa aprovado é um sinal de que a regra, ou a sua interpretação, "
      "não corresponde à prática. Cada linha liga a regra à fonte e às decisões a rever.\n")
    for rid in checker.REGRAS_HARD + checker.REGRAS_SOFT:
        info, r = regras[rid], catalogo.regra(cat, rid)
        hard = rid in checker.REGRAS_HARD
        alerta = hard and info["violada_em"] > 0
        w(f"### {'⚠️ ' if alerta else ''}{rid} — {r['texto']}\n")
        w(f"- **Tipo:** {'hard' if hard else 'soft, peso ' + str(r['peso'])}")
        w(f"- **Fonte:** {r['fonte'] or '—'} · **Citação:** {r['citacao']}")
        if r["decisoes"]:
            w(f"- **Decisões de interpretação:** " + "; ".join(
                f"{d} ({cat['decisoes'].get(d, '')[:90]}…)" for d in r["decisoes"]))
        w(f"- **Resultado:** {veredicto(rid, info)}")
        for nome, mi in info["mapas"].items():
            if mi["n"] or rid == "S3_Espacamento":
                w(f"  - {nome}{'' if mi['conta'] else ' (não conta)'}: "
                  + (f"{mi['n']} ocorrência(s)" if rid != "S3_Espacamento" else "")
                  + ("; " if mi["n"] else "") + "; ".join(mi["exemplos"]))
        if alerta:
            w(f"- **A rever:** " + (", ".join(r["decisoes"]) if r["decisoes"] else "o texto da regra")
              + " — falar com quem aprovou o mapa para saber se foi exceção ou se a regra está errada.")
        w("")

    w("## 2. Pontos de variação (decisões de interpretação)\n")
    w("Cada ambiguidade tem várias leituras. As provas vêm do registo de decisões, das respostas "
      "na interface e dos mapas aprovados (uma leitura que um mapa aprovado viola é menos provável).\n")
    if fora:
        w("Não contam como prova: " + "; ".join(f"{mp.nome} ({mp.porque_nao_conta})" for mp in fora) + ".\n")
    w("| Ponto | Pergunta | Leitura atual | Estado | Leitura apoiada |")
    w("|---|---|---|---|---|")
    for d in decisoes:
        pt, est = d["ponto"], d["estado"]
        w(f"| {pt['id']} | {pt['pergunta']} | {pt['atual']} | {'⚠️ ' if est.get('aviso') else ''}{est['estado']} "
          f"| {est['leitura'] or '—'} |")
    w("")
    for d in decisoes:
        pt, est = d["ponto"], d["estado"]
        w(f"### {pt['id']}. {pt['pergunta']}\n")
        w(f"- **Regras:** {', '.join(pt['regras'])} · **Trecho da fonte:** {pt['trecho']}")
        for l in pt["leituras"]:
            w(f"- Leitura **{l['id']}**{' (atual)' if l['id'] == pt['atual'] else ''}: {l['texto']}"
              + ("" if "parametros" in l else " _(não executável)_"))
        w(f"- **Estado:** {est['estado']}" + (f", leitura {est['leitura']}" if est["leitura"] else "") + f" — {est['porque']}")
        if est.get("aviso"):
            w(f"- ⚠️ **{est['aviso']}**")
        for nome, e in d["evidencias"].items():
            if e["favorece"]:
                ex = "; ".join(f"{lid}: {', '.join(xs)}" for lid, xs in e["exemplos"].items() if xs)
                w(f"  - {nome}: favorece {', '.join(e['favorece'])} (prova {e['forca']})" + (f" — contra: {ex}" if ex else ""))
            else:
                w(f"  - {nome}: inconclusivo (as leituras dão o mesmo resultado)")
        for h in d["humanas"]:
            w(f"  - resposta ({h['origem']}): leitura {h['leitura']}" + (f" — “{h['comentario']}”" if h["comentario"] else ""))
        w("")

    w("## 3. Faltas semeadas (mutantes)\n")
    w("Mutantes de cada mapa que violam de propósito uma regra hard. A verificação tem de os rejeitar "
      "com essa regra. Um mutante que passa indica uma regra demasiado fraca.\n")
    w("| Mapa | Regra | Gerados | Detetados | Taxa |")
    w("|---|---|---|---|---|")
    falhados = []
    for mp in mapas:
        for rid, mi in analisar_mutantes(mp).items():
            if not mi["gerados"]:
                w(f"| {mp.nome} | {rid} | 0 | — | sem mutantes possíveis |")
                continue
            w(f"| {mp.nome} | {rid} | {mi['gerados']} | {mi['detetados']} | {mi['detetados'] / mi['gerados']:.0%} |")
            falhados += [f"{mp.nome}, {rid}: {f}" for f in mi["falhados"]]
    w("")
    if falhados:
        w("**Mutantes não detetados:**\n")
        w("\n".join(f"- {f}" for f in falhados))
    else:
        w("Todos os mutantes foram detetados com a regra certa.")
    w("")
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Valida as regras contra mapas de anos anteriores.")
    ap.add_argument("pastas", nargs="*", type=Path, help="pastas de historico/ (por omissão, todas)")
    ap.add_argument("--relatorio", type=Path, default=PROJETO / "saida" / "validacao.md")
    args = ap.parse_args(argv)
    mapas, erros = carregar_todos(args.pastas or [HISTORICO])
    if not mapas:
        print("Nenhum mapa encontrado. Ver o formato em historico/README.md.", file=sys.stderr)
        for e in erros:
            print(f"ERRO: {e}", file=sys.stderr)
        return 1
    texto = relatorio(mapas, erros)
    args.relatorio.parent.mkdir(parents=True, exist_ok=True)
    args.relatorio.write_text(texto, encoding="utf-8")
    print(texto)
    print(f"\nRelatório em {args.relatorio}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
