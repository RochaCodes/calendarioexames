"""Pontos de variação: as ambiguidades das regras, as provas e o estado de cada uma.

Cada ponto (docs/ambiguidades.json) tem várias leituras. As leituras com
parâmetros são executáveis: aplicar() devolve a instância com essa leitura, e o
checker, o modelo e a heurística passam a segui-la.

As provas vêm de três sítios, por ordem de autoridade:
  1. docs/decisoes.json: o registo oficial (quem decidiu, quando e porquê);
  2. as respostas na interface (saida/feedback.json): aos exemplos que
     distinguem leituras e à pergunta "esta interpretação está certa?";
  3. os mapas aprovados: uma leitura que um mapa aprovado viola é menos provável.
     A prova é forte se a regra for hard e fraca se for soft.

O estado de cada ponto é:
  resolvido   decidido por uma pessoa (registo ou respostas concordantes)
  provável    os mapas apontam para uma leitura com prova forte
  indício     os mapas apontam para uma leitura só com prova fraca
  em conflito as provas apontam para leituras diferentes
  em aberto   não há provas
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import checker
from instancia import Instancia, bloqueios_por_omissao

PROJETO = Path(__file__).resolve().parent
PONTOS_JSON = PROJETO / "docs" / "ambiguidades.json"
REGISTO_JSON = PROJETO / "docs" / "decisoes.json"
FEEDBACK_JSON = PROJETO / "saida" / "feedback.json"
NOTA_OMISSAO = "por omissão"
MAX_EXEMPLOS = 4


def ler_pontos(caminho: Path = PONTOS_JSON) -> list[dict]:
    return json.loads(caminho.read_text(encoding="utf-8"))["pontos"]


def ponto(pontos: list[dict], pid: str) -> dict | None:
    return next((p for p in pontos if p["id"] == pid), None)


def executavel(p: dict) -> bool:
    return all("parametros" in l for l in p["leituras"])


def mapas_distinguem(p: dict) -> bool:
    """Os mapas aprovados servem de prova? Não, se as leituras só mudarem quanto conta
    cada caso (por exemplo, contar uma vez ou duas) e não o que conta como violação."""
    return executavel(p) and p.get("mapas_distinguem", True)


def leitura(p: dict, lid: str) -> dict | None:
    return next((l for l in p["leituras"] if l["id"] == lid), None)


# ----------------------------------------------------------------------
# Aplicar uma leitura
# ----------------------------------------------------------------------

def aplicar(inst: Instancia, parametros: dict) -> Instancia:
    """A instância com a leitura dada. Parâmetros desconhecidos dão erro."""
    for k, v in parametros.items():
        if k == "r4_mesmo_ano":
            inst = replace(inst, r4_mesmo_ano=bool(v))
        elif k == "s2_sentido":
            inst = replace(inst, s2_sentido=int(v))
        elif k == "sexta_segunda":
            inst = replace(inst, calendario=replace(inst.calendario, sexta_segunda_seguidos=bool(v)))
        elif k == "primeira_semana_1o_ano":
            sem = [b for b in inst.bloqueios if not b.nota.startswith(NOTA_OMISSAO)]
            inst = replace(inst, bloqueios=sem + (bloqueios_por_omissao(inst.calendario) if v else []))
        elif k == "s1_s4_somam":
            inst = replace(inst, s1_s4_somam=bool(v))
        elif k == "distancia_dias_uteis":
            inst = replace(inst, calendario=replace(inst.calendario, distancia_dias_uteis=bool(v)))
        elif k == "s1_s4_por_grupo":
            inst = replace(inst, s1_s4_por_grupo=bool(v))
        elif k == "s2_sem_data_no_inicio":
            inst = replace(inst, s2_sem_data_no_inicio=bool(v))
        else:
            raise ValueError(f"parâmetro de leitura desconhecido: {k}")
    return inst


def aplicar_leituras(inst: Instancia, pontos: list[dict], escolhas: dict[str, str]) -> Instancia:
    """Aplica várias leituras de uma vez: escolhas = {"I1": "a", ...}."""
    for pid, lid in escolhas.items():
        p = ponto(pontos, pid)
        l = p and leitura(p, lid)
        if not l or "parametros" not in l:
            raise ValueError(f"{pid}/{lid} não é uma leitura executável")
        inst = aplicar(inst, l["parametros"])
    return inst


# ----------------------------------------------------------------------
# Provas
# ----------------------------------------------------------------------

def evidencia_mapa(p: dict, inst: Instancia, marcacoes: list) -> dict:
    """O que um mapa aprovado diz sobre as leituras de um ponto executável.

    Para cada leitura conta as violações das regras do ponto. As leituras com
    menos violações são favorecidas; se todas tiverem as mesmas, é inconclusivo.
    """
    contagem, descricoes = {}, {}
    for l in p["leituras"]:
        rel = checker.verificar(aplicar(inst, l["parametros"]), marcacoes)
        vs = [v for v in rel.violacoes if v.regra in p["regras"]]
        contagem[l["id"]] = sum(v.custo for v in vs)
        descricoes[l["id"]] = [v.descricao for v in vs]
    menor = min(contagem.values())
    favorece = [lid for lid, n in contagem.items() if n == menor]
    if len(favorece) == len(contagem):
        favorece = []
    forte = any(r in checker.REGRAS_HARD for r in p["regras"])
    base = set(descricoes[favorece[0]]) if favorece else set()
    exemplos = {lid: [d for d in ds if d not in base][:MAX_EXEMPLOS]
                for lid, ds in descricoes.items() if lid not in favorece}
    return {"contagem": contagem, "favorece": favorece, "forca": "forte" if forte else "fraca", "exemplos": exemplos}


def ler_registo(caminho: Path = REGISTO_JSON) -> list[dict]:
    return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else []


def respostas_humanas(pontos: list[dict], caminho: Path = FEEDBACK_JSON) -> dict[str, list[dict]]:
    """Respostas da interface, por ponto: [{leitura, origem, comentario}].

    Vêm dos exemplos que distinguem leituras ("exemplos") e da avaliação das
    decisões no separador de regras ("decisoes": certo/errado sobre a leitura atual).
    """
    fb = json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {}
    res: dict[str, list[dict]] = {}
    for eid, r in (fb.get("exemplos") or {}).items():
        escolha = {"A": r.get("leitura_A"), "B": r.get("leitura_B"), "ambos": r.get("se_ambos")}.get(r.get("resposta"))
        if r.get("ponto") and escolha:
            res.setdefault(r["ponto"], []).append(
                {"leitura": escolha, "origem": f"exemplo {eid} (resposta {r['resposta']})", "comentario": r.get("comentario", "")})
    for pid, r in (fb.get("decisoes") or {}).items():
        p = ponto(pontos, pid)
        if not p or r.get("avaliacao") not in ("certo", "errado"):
            continue
        if r["avaliacao"] == "certo":
            escolha = p["atual"]
        else:
            outras = [l["id"] for l in p["leituras"] if l["id"] != p["atual"]]
            escolha = outras[0] if len(outras) == 1 else None
        if escolha:
            res.setdefault(pid, []).append(
                {"leitura": escolha, "origem": f"separador de regras ({r['avaliacao']})", "comentario": r.get("comentario", "")})
    return res


def estado(p: dict, evidencias: dict[str, dict], humanas: list[dict], registo: list[dict]) -> dict:
    """Junta as provas de um ponto. evidencias = {nome do mapa: evidencia_mapa(...)}."""
    oficial = [r for r in registo if r.get("ponto") == p["id"]]
    if oficial:
        r = oficial[-1]
        return _com_aviso(p, {"estado": "resolvido", "leitura": r["leitura"],
                              "porque": f"registo: {r.get('quem', '?')}, {r.get('quando', '?')} — {r.get('porque', '')}"})
    if humanas:
        escolhas = Counter(h["leitura"] for h in humanas)
        if len(escolhas) == 1:
            lid = next(iter(escolhas))
            return _com_aviso(p, {"estado": "resolvido", "leitura": lid,
                                  "porque": f"{len(humanas)} resposta(s) na interface; falta passar para docs/decisoes.json"})
        return {"estado": "em conflito", "leitura": None,
                "porque": "as respostas na interface não concordam: " + ", ".join(f"{k}: {n}" for k, n in escolhas.items())}
    fav = [e for e in evidencias.values() if e["favorece"]]
    if not fav:
        if evidencias:
            motivo = "nenhum mapa aprovado distingue as leituras"
        elif not executavel(p):
            motivo = "não executável: precisa de decisão humana"
        elif not mapas_distinguem(p):
            motivo = "as leituras só mudam quanto conta cada caso: os mapas não as distinguem, é preciso perguntar"
        else:
            motivo = "nenhum mapa aprovado com os dados necessários"
        return {"estado": "em aberto", "leitura": None, "porque": motivo}
    # Uma leitura é suportada se todos os mapas que distinguem a favorecem.
    comuns = set.intersection(*(set(e["favorece"]) for e in fav))
    if len(comuns) != 1:
        return {"estado": "em conflito", "leitura": None, "porque": "mapas aprovados apontam para leituras diferentes"}
    lid = next(iter(comuns))
    forte = any(e["forca"] == "forte" for e in fav)
    return _com_aviso(p, {"estado": "provável" if forte else "indício", "leitura": lid,
                          "porque": f"{len(fav)} de {len(evidencias)} mapa(s) aprovado(s) favorecem esta leitura"
                                    f" (prova {'forte' if forte else 'fraca'})"})


def _com_aviso(p: dict, est: dict) -> dict:
    if est["leitura"] and est["leitura"] != p["atual"]:
        est["aviso"] = (f"o modelo segue a leitura {p['atual']}, mas as provas apontam para {est['leitura']}: "
                        "rever a regra e o modelo")
    return est
