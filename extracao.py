#!/usr/bin/env python3
"""Extração de regras dos regulamentos com um LLM (Claude), com citação obrigatória.

O LLM propõe regras; não decide sozinho. Três salvaguardas:

1. Sem citação não há regra. Cada regra extraída tem de trazer o trecho
   literal do documento. A citação é confirmada por código (tem de aparecer
   no texto, ignorando espaços e aspas); se não aparecer, a regra é rejeitada.
2. Discordância entre amostras indica ambiguidade. O mesmo documento é
   extraído várias vezes. Se as amostras formalizam o mesmo trecho de maneiras
   diferentes (tipo ou arquétipo), ou se só algumas o encontram, o trecho é
   candidato a ponto de variação (docs/ambiguidades.json). As ambiguidades que
   o próprio modelo assinala também entram.
3. Na dúvida, preferência. Uma regra que o modelo marca como ambígua, ou em
   que as amostras discordam, é proposta como soft até uma pessoa decidir.

No fim compara com o catálogo (docs/regras.md): que regras do catálogo foram
encontradas, que citações "por preencher" se podem preencher, e que trechos
não correspondem a nenhuma regra (regras candidatas em falta).

Requisitos (à parte do resto do projeto, porque o SDK precisa de Python >= 3.10):
    python3.12 -m venv .venv-llm && .venv-llm/bin/pip install -r requirements-llm.txt
    export ANTHROPIC_API_KEY=...        # ou `ant auth login`

Uso:
    .venv-llm/bin/python extracao.py fontes/email.txt fontes/regras.txt --amostras 3

Os textos dos regulamentos são documentos internos: ficam em fontes/, que não
vai para o git.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Callable

import catalogo

PROJETO = Path(__file__).resolve().parent
SAIDA = PROJETO / "saida"
MODELO = "claude-opus-5-5"

# Biblioteca de arquétipos (como na CIR de Lyu et al.): cada regra é mapeada para um
# deles antes de ser formalizada. Os nove primeiros correspondem às regras do modelo.
ARQUETIPOS = {
    "um_exame": ("R1_UmExame", "cada UC com exame tem exatamente um exame na época"),
    "disponibilidade": ("R2_Disponivel", "dias ou turnos em que um ano/UC não pode ter exames"),
    "dia_fixo": ("R3_DiaFixo", "uma UC tem o exame num dia definido"),
    "nao_mesmo_dia": ("R4_AnosSeguidos", "certos exames não podem ficar no mesmo dia"),
    "dias_seguidos": ("S1_DiaSeguido", "evitar exames de certos anos em dias seguidos"),
    "ordem": ("S2_Ordem", "uma UC deve ter o exame antes/depois de outra"),
    "espacamento": ("S3_Espacamento", "afastar os exames de um mesmo ano"),
    "descanso": ("S4_DescansoCurto", "descanso mínimo entre exames (p. ex. tarde seguida de manhã)"),
    "turno_unico": ("S5_TurnoUnico", "limite de exames por turno"),
    "capacidade_sala": (None, "salas, lugares, vigilância"),
    "duracao": (None, "duração das provas, horários"),
    "pedido_docente": (None, "datas pedidas, alternativas ou indisponibilidade de docentes"),
    "outro": (None, "qualquer outra regra"),
}

SCHEMA = {
    "type": "object",
    "properties": {
        "regras": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "citacao": {"type": "string", "description": "trecho LITERAL do documento, copiado sem alterações"},
                    "regra": {"type": "string", "description": "a regra numa frase curta e objetiva"},
                    "tipo": {"type": "string", "enum": ["hard", "soft", "ambigua"]},
                    "arquetipo": {"type": "string", "enum": list(ARQUETIPOS)},
                    "ambito": {"type": "string", "description": "a que se aplica: anos, UCs, épocas, semestres"},
                    "parametros": {"type": "string", "description": "valores concretos (dias, durações, limites), ou vazio"},
                    "implicita": {"type": "boolean", "description": "true se a regra não está escrita e foi deduzida"},
                    "ambiguidades": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "pergunta": {"type": "string"},
                                "leituras": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["pergunta", "leituras"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["citacao", "regra", "tipo", "arquetipo", "ambito", "parametros", "implicita", "ambiguidades"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["regras"],
    "additionalProperties": False,
}

SISTEMA = """És um analista de requisitos. Extrais, de documentos de uma faculdade, as regras para marcar o calendário de exames de um curso.

Para cada regra:
- "citacao": copia o trecho exato do documento em que a regra está, sem corrigir, resumir ou traduzir. Se a regra não estiver escrita em lado nenhum, não a incluas, a não ser que seja uma consequência direta do texto; nesse caso marca "implicita": true e cita o trecho de onde a deduziste.
- "regra": reescreve-a numa frase curta e verificável.
- "tipo": "hard" se o texto a impõe, "soft" se é uma preferência ou prioridade, "ambigua" se o texto não deixa claro.
- "arquetipo": o tipo de regra, da lista dada.
- "ambiguidades": cada ponto em que o texto admite mais do que uma leitura razoável, com a pergunta e as leituras possíveis. Não escolhas uma leitura por conta própria: lista-as.

Não inventes regras que não estejam no texto. Não juntes regras diferentes numa só. Os documentos podem ser emails informais: trata frases como "talvez", "se possível" ou "preferência" como sinais de regra soft ou ambígua.

Arquétipos:
""" + "\n".join(f"- {k}: {d}" for k, (_, d) in ARQUETIPOS.items())

Extrator = Callable[[str, str], dict]   # (nome do documento, texto) -> {"regras": [...]}


# ----------------------------------------------------------------------
# Chamada ao Claude
# ----------------------------------------------------------------------

def extrator_claude(modelo: str = MODELO) -> Extrator:
    import anthropic

    client = anthropic.Anthropic()

    def extrair(nome: str, texto: str) -> dict:
        # Streaming, porque os documentos podem ser longos. Sem temperature (o modelo não a aceita):
        # a variação entre amostras vem da amostragem do próprio modelo.
        # fallbacks="default": se o modelo recusar o pedido, a API repete-o noutro modelo.
        with client.beta.messages.stream(
            model=modelo,
            max_tokens=32000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SISTEMA,
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": f"Documento: {nome}\n\n<documento>\n{texto}\n</documento>"}],
        ) as stream:
            resposta = stream.get_final_message()
        if resposta.stop_reason == "refusal":
            raise RuntimeError(f"{nome}: o modelo recusou o pedido ({getattr(resposta.stop_details, 'category', None)})")
        if resposta.stop_reason == "max_tokens":
            raise RuntimeError(f"{nome}: a resposta foi cortada (max_tokens); divide o documento em partes")
        texto_json = next(b.text for b in resposta.content if b.type == "text")
        return json.loads(texto_json)

    return extrair


# ----------------------------------------------------------------------
# Citações e agrupamento
# ----------------------------------------------------------------------

def normalizar(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = re.sub(r"[\"'“”‘’«»]", "", s)
    return re.sub(r"\s+", " ", s).strip(" .;:")


def citacao_valida(citacao: str, texto: str) -> bool:
    c = normalizar(citacao)
    return len(c) >= 8 and c in normalizar(texto)


def _palavras(s: str) -> set[str]:
    return {p for p in re.findall(r"\w+", normalizar(s)) if len(p) > 2}


def mesmo_trecho(a: str, b: str) -> bool:
    na, nb = normalizar(a), normalizar(b)
    if na in nb or nb in na:
        return True
    pa, pb = _palavras(a), _palavras(b)
    return bool(pa and pb) and len(pa & pb) / len(pa | pb) >= 0.6


def agrupar(amostras: list[list[dict]]) -> list[dict]:
    """Junta as regras das várias amostras que citam o mesmo trecho."""
    grupos: list[dict] = []
    for i, regras in enumerate(amostras):
        for r in regras:
            g = next((g for g in grupos if mesmo_trecho(g["citacao"], r["citacao"])), None)
            if g is None:
                g = {"citacao": r["citacao"], "regras": [], "amostras": set()}
                grupos.append(g)
            g["regras"].append(r)
            g["amostras"].add(i)
            if len(r["citacao"]) > len(g["citacao"]):
                g["citacao"] = r["citacao"]
    n = len(amostras)
    for g in grupos:
        formas = Counter((r["tipo"], r["arquetipo"]) for r in g["regras"])
        g["formas"] = [{"tipo": t, "arquetipo": a, "n": k} for (t, a), k in formas.most_common()]
        g["presenca"] = f"{len(g['amostras'])}/{n}"
        g["ambiguidades"] = [a for r in g["regras"] for a in r.get("ambiguidades", [])]
        motivos = []
        if len(formas) > 1:
            motivos.append("as amostras formalizam o trecho de maneiras diferentes")
        if len(g["amostras"]) < n:
            motivos.append(f"só {len(g['amostras'])} de {n} amostras encontram esta regra")
        if any(r["tipo"] == "ambigua" for r in g["regras"]):
            motivos.append("o modelo marcou a regra como ambígua")
        if g["ambiguidades"]:
            motivos.append("o modelo assinalou leituras alternativas")
        g["ambigua"] = bool(motivos)
        g["motivos"] = motivos
        tipo, arq = formas.most_common(1)[0][0]
        # Na dúvida, preferência: uma regra ambígua só é proposta como hard se uma pessoa o confirmar.
        g["proposta"] = {"tipo": "soft" if g["ambigua"] and tipo == "hard" else ("soft" if tipo == "ambigua" else tipo),
                         "arquetipo": arq, "regra_catalogo": ARQUETIPOS[arq][0],
                         "regra": g["regras"][0]["regra"]}
        g["amostras"] = sorted(g["amostras"])
    return grupos


# ----------------------------------------------------------------------
# Extração e comparação com o catálogo
# ----------------------------------------------------------------------

def extrair_documento(nome: str, texto: str, extrator: Extrator, n_amostras: int = 3) -> dict:
    amostras, rejeitadas = [], []
    for i in range(n_amostras):
        regras = extrator(nome, texto).get("regras", [])
        validas = []
        for r in regras:
            (validas if citacao_valida(r["citacao"], texto) else rejeitadas).append({**r, "amostra": i})
        amostras.append(validas)
    return {"documento": nome, "amostras": n_amostras, "grupos": agrupar(amostras), "rejeitadas": rejeitadas}


def comparar_catalogo(documentos: list[dict], cat: dict | None = None) -> dict:
    cat = cat or catalogo.ler_regras()
    grupos = [(d["documento"], g) for d in documentos for g in d["grupos"]]
    cobertura, sugestoes = {}, []
    for r in cat["regras"]:
        cit = r["citacao"]
        conhecida = not cit.startswith(catalogo.POR_PREENCHER) and not cit.startswith("implícita")
        achados = [(doc, g) for doc, g in grupos
                   if (conhecida and mesmo_trecho(cit, g["citacao"])) or g["proposta"]["regra_catalogo"] == r["id"]]
        cobertura[r["id"]] = [{"documento": doc, "citacao": g["citacao"], "presenca": g["presenca"]} for doc, g in achados]
        if not conhecida and achados:
            doc, g = achados[0]
            sugestoes.append({"regra": r["id"], "citacao": g["citacao"], "documento": doc})
    em_falta = [{"documento": doc, **g["proposta"], "citacao": g["citacao"], "presenca": g["presenca"]}
                for doc, g in grupos if g["proposta"]["regra_catalogo"] is None]
    return {"cobertura": cobertura, "sugestoes_citacao": sugestoes, "candidatas_em_falta": em_falta}


def relatorio(documentos: list[dict], comparacao: dict, modelo: str) -> str:
    l: list[str] = []
    w = l.append
    w("# Extração de regras com LLM\n")
    w(f"Modelo: `{modelo}` · {datetime.now():%Y-%m-%d %H:%M}\n")
    w("> As regras abaixo são **propostas** do modelo, cada uma com o trecho literal do documento. "
      "Nada entra no catálogo sem revisão.\n")
    for d in documentos:
        w(f"## {d['documento']} ({d['amostras']} amostras)\n")
        w("| Trecho | Regra proposta | Tipo | Arquétipo | Presença | Ambígua? |")
        w("|---|---|---|---|---|---|")
        for g in d["grupos"]:
            p = g["proposta"]
            w(f"| “{g['citacao'][:120]}” | {p['regra']} | {p['tipo']} | {p['arquetipo']} | {g['presenca']} "
              f"| {'⚠️ ' + '; '.join(g['motivos']) if g['ambigua'] else 'não'} |")
        amb = [g for g in d["grupos"] if g["ambiguidades"] or len(g["formas"]) > 1]
        if amb:
            w("\n**Candidatos a pontos de variação:**\n")
            for g in amb:
                w(f"- “{g['citacao'][:120]}”")
                if len(g["formas"]) > 1:
                    w("  - formas nas amostras: " + ", ".join(f"{f['tipo']}/{f['arquetipo']} ({f['n']})" for f in g["formas"]))
                for a in g["ambiguidades"]:
                    w(f"  - {a['pergunta']} → " + " | ".join(a["leituras"]))
        if d["rejeitadas"]:
            w(f"\n**Rejeitadas por citação que não aparece no documento ({len(d['rejeitadas'])}):**\n")
            for r in d["rejeitadas"]:
                w(f"- amostra {r['amostra']}: “{r['citacao'][:120]}” → {r['regra']}")
        w("")
    w("## Comparação com o catálogo (docs/regras.md)\n")
    for rid, achados in comparacao["cobertura"].items():
        w(f"- **{rid}**: " + ("; ".join(f"{a['documento']} “{a['citacao'][:80]}” ({a['presenca']})" for a in achados)
                              if achados else "não encontrada nos documentos"))
    if comparacao["sugestoes_citacao"]:
        w("\n**Citações por preencher que se podem preencher:**\n")
        for s in comparacao["sugestoes_citacao"]:
            w(f"- `{s['regra']}`: “{s['citacao']}” [{s['documento']}]")
    if comparacao["candidatas_em_falta"]:
        w("\n**Regras candidatas em falta no modelo:**\n")
        for c in comparacao["candidatas_em_falta"]:
            w(f"- ({c['arquetipo']}, {c['tipo']}) {c['regra']} — “{c['citacao'][:100]}” [{c['documento']}, {c['presenca']}]")
    w("")
    return "\n".join(l)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extrai regras dos regulamentos com o Claude.")
    ap.add_argument("documentos", nargs="+", type=Path, help="ficheiros de texto (.txt/.md) com os regulamentos")
    ap.add_argument("--amostras", type=int, default=3, help="extrações por documento (para detetar discordância)")
    ap.add_argument("--modelo", default=MODELO)
    args = ap.parse_args(argv)
    extrator = extrator_claude(args.modelo)
    documentos = []
    for p in args.documentos:
        print(f"A extrair {p.name} ({args.amostras} amostras)...", file=sys.stderr)
        documentos.append(extrair_documento(p.name, p.read_text(encoding="utf-8"), extrator, args.amostras))
    comp = comparar_catalogo(documentos)
    SAIDA.mkdir(exist_ok=True)
    (SAIDA / "extracao.json").write_text(json.dumps({"documentos": documentos, "comparacao": comp},
                                                    ensure_ascii=False, indent=2), encoding="utf-8")
    texto = relatorio(documentos, comp, args.modelo)
    (SAIDA / "extracao.md").write_text(texto, encoding="utf-8")
    print(texto)
    print(f"\nRelatório em {SAIDA / 'extracao.md'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
