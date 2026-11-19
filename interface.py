#!/usr/bin/env python3
"""Interface web local para ver, verificar e ajustar o calendário de exames.

Pensada para quem marca os exames (por exemplo, o secretariado): abre-se o
Excel, vê-se o calendário por dia, turno e ano, e cada problema aparece com
a regra que viola e os exames envolvidos. Os exames podem ser arrastados
para outro dia; o checker volta a correr a cada alteração.

Não há uma terceira cópia das regras: a verificação é a do checker.py, a
leitura do Excel é a do instancia.py, a geração é a do run_cplex.py e o
texto das regras e das decisões de interpretação vem de docs/regras.md.

Uso:
    python interface.py              # abre o browser em http://127.0.0.1:8765
    python interface.py --porta 9000 --sem-browser

Só aceita ligações deste computador (127.0.0.1).
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tempfile
import threading
import webbrowser
from datetime import date, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import checker
from instancia import DIAS_SEMANA, NOME_TURNO, TURNOS, ErroDados, Instancia, ler_excel

PROJETO = Path(__file__).resolve().parent
WEB = PROJETO / "web"
REGRAS_MD = PROJETO / "docs" / "regras.md"
EXEMPLO = PROJETO / "dados" / "exemplo.xlsx"
SAIDA = PROJETO / "saida"
FEEDBACK = SAIDA / "feedback.json"
TAMANHO_MAXIMO = 20 * 1024 * 1024

TIPOS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}


class Estado:
    """O Excel aberto. A interface é para uma pessoa num computador: um estado chega."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.excel: bytes | None = None
        self.nome = ""
        self.sexta_segunda = False
        self.inst: Instancia | None = None


ESTADO = Estado()


# ----------------------------------------------------------------------
# Conversões para JSON
# ----------------------------------------------------------------------

def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _rotulo(d: date) -> str:
    return f"{DIAS_SEMANA[d.weekday()][:3].lower()} {d:%d/%m}"


def instancia_json(inst: Instancia, nome: str) -> dict:
    cal = inst.calendario
    bloqueados = []
    for a in range(1, inst.anos + 1):
        for i, d in enumerate(cal.dias, start=1):
            for t in TURNOS:
                if not inst.disponivel(a, i, t):
                    nota = next((b.nota for b in inst.bloqueios
                                 if (b.ano is None or b.ano == a) and b.de <= d <= b.ate
                                 and (b.turno is None or b.turno == t)), "")
                    bloqueados.append({"ano": a, "data": d.isoformat(), "turno": t, "nota": nota})
    return {
        "nome": nome,
        "sextaSegunda": cal.sexta_segunda_seguidos,
        "anos": inst.anos,
        "dias": [{"data": d.isoformat(), "rotulo": _rotulo(d), "diaSemana": d.weekday()} for d in cal.dias],
        "ucs": [{"nome": u.nome, "ano": u.ano, "exame": u.exame_final, "diaFixo": _iso(u.dia_fixo),
                 "ultimaAval": _iso(u.ultima_aval), "linha": u.linha} for u in inst.ucs],
        "bloqueados": bloqueados,
        "avisos": inst.avisos,
        "turnos": {str(t): NOME_TURNO[t] for t in TURNOS},
        "pesos": inst.pesos,
    }


def marcacoes_json(ms: list[checker.Marcacao]) -> list[dict]:
    return [{"uc": m.uc, "data": m.data.isoformat(), "turno": m.turno} for m in ms]


def marcacoes_de_json(lista: list[dict]) -> list[checker.Marcacao]:
    return [checker.Marcacao(str(x["uc"]), date.fromisoformat(x["data"]), int(x["turno"])) for x in lista]


def relatorio_json(rel: checker.Relatorio) -> dict:
    return {
        "viavel": rel.viavel,
        "objetivo": rel.objetivo,
        "totais": rel.totais,
        "pesos": rel.pesos,
        "espacamento": {str(a): d for a, d in rel.espacamento.items()},
        "violacoes": [{"regra": v.regra, "descricao": v.descricao, "custo": v.custo, "ucs": list(v.ucs),
                       "hard": v.regra in checker.REGRAS_HARD} for v in rel.violacoes],
        "regrasHard": list(checker.REGRAS_HARD),
        "regrasSoft": list(checker.REGRAS_SOFT),
    }


# ----------------------------------------------------------------------
# Catálogo de regras (de docs/regras.md, para não haver duas versões do texto)
# ----------------------------------------------------------------------

def _sem_md(s: str) -> str:
    return re.sub(r"\*\*|`", "", s).strip()


def ler_regras() -> dict:
    texto = REGRAS_MD.read_text(encoding="utf-8")
    seccoes = re.split(r"^## ", texto, flags=re.MULTILINE)

    def seccao(titulo: str) -> str:
        return next((s for s in seccoes if s.startswith(titulo)), "")

    def linhas_tabela(s: str) -> list[list[str]]:
        linhas = []
        for l in s.splitlines():
            if l.startswith("|") and not re.match(r"^\|[\s\-|]+\|$", l):
                linhas.append([c.strip() for c in l.strip().strip("|").split("|")])
        return linhas[1:]  # sem o cabeçalho

    regras = []
    for c in linhas_tabela(seccao("Regras no modelo")):
        if len(c) < 6:
            continue
        regras.append({"id": _sem_md(c[0]), "texto": _sem_md(c[1]), "tipo": c[2], "peso": c[3],
                       "fonte": c[4], "decisoes": re.findall(r"I\d+", c[5])})

    decisoes = {}
    for m in re.finditer(r"^- \*\*(I\d+)\.\*\*\s+(.*?)(?=^- \*\*I\d+\.|\Z)",
                         seccao("Decisões de interpretação"), flags=re.MULTILINE | re.DOTALL):
        decisoes[m.group(1)] = _sem_md(" ".join(m.group(2).split()))

    fontes = {m.group(1): _sem_md(m.group(2))
              for m in re.finditer(r"^- \*\*\[(\w)\]\*\*:\s*(.*)$", texto, flags=re.MULTILINE)}

    em_falta = [{"regra": _sem_md(c[0]), "fonte": c[1], "nota": _sem_md(c[2])}
                for c in linhas_tabela(seccao("Regras das fontes que o modelo ainda não tem")) if len(c) >= 3]
    return {"regras": regras, "decisoes": decisoes, "fontes": fontes, "emFalta": em_falta}


# ----------------------------------------------------------------------
# Ações
# ----------------------------------------------------------------------

def abrir_excel(conteudo: bytes, nome: str, sexta_segunda: bool) -> dict:
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        f.write(conteudo)
        caminho = Path(f.name)
    try:
        inst = ler_excel(caminho, sexta_segunda)
    except ErroDados as e:
        return {"erros": [l.strip()[2:] if l.strip().startswith("- ") else l.strip()
                          for l in str(e).splitlines() if l.strip()]}
    except Exception as e:  # ficheiro que nem é um Excel
        return {"erros": [f"Não consegui ler {nome} como Excel ({e.__class__.__name__}: {e})."]}
    finally:
        caminho.unlink(missing_ok=True)
    with ESTADO.lock:
        ESTADO.excel, ESTADO.nome, ESTADO.sexta_segunda, ESTADO.inst = conteudo, nome, sexta_segunda, inst
    return {"instancia": instancia_json(inst, nome)}


def instancia_atual() -> Instancia:
    if ESTADO.inst is None:
        raise ValueError("Ainda não foi aberto nenhum Excel.")
    return ESTADO.inst


def ler_mapa_csv(texto: str, nome: str) -> dict:
    with tempfile.TemporaryDirectory() as pasta:
        caminho = Path(pasta) / (Path(nome).name or "mapa.csv")
        caminho.write_text(texto, encoding="utf-8")
        try:
            return {"marcacoes": marcacoes_json(checker.ler_calendario_csv(caminho))}
        except ErroDados as e:
            return {"erros": [l.strip()[2:] if l.strip().startswith("- ") else l.strip()
                              for l in str(e).splitlines() if l.strip()]}


def gerar() -> dict:
    import run_cplex

    inst = instancia_atual()
    oplrun = run_cplex.encontrar_oplrun()
    if not oplrun:
        return {"erros": ["O CPLEX (oplrun) não está instalado neste computador. Podes abrir um "
                          "calendário gerado noutro computador (botão “Abrir mapa”)."]}
    pasta = SAIDA / "interface"
    try:
        res = run_cplex.correr_modelo(inst, pasta, oplrun, ESTADO.nome)
    except RuntimeError as e:
        return {"erros": [str(e)]}
    if res is None:
        return {"semSolucao": True, "conflito": run_cplex.regras_em_conflito(pasta, oplrun)}
    checker.escrever_calendario_csv(res.marcacoes, pasta / "calendario.csv")
    return {"marcacoes": marcacoes_json(res.marcacoes)}


def exportar_excel(inst: Instancia, ms: list[checker.Marcacao]) -> bytes:
    """Excel com o calendário em grelha, a lista de exames e os problemas encontrados."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    rel = checker.verificar(inst, ms)
    em_hard = {u for v in rel.violacoes if v.regra in checker.REGRAS_HARD for u in v.ucs}
    em_soft = {u for v in rel.violacoes if v.regra not in checker.REGRAS_HARD for u in v.ucs}
    negrito = Font(bold=True)
    cinza = PatternFill("solid", fgColor="E5E7EB")
    vermelho = PatternFill("solid", fgColor="FECACA")
    amarelo = PatternFill("solid", fgColor="FEF3C7")
    fino = Side(style="thin", color="D1D5DB")
    borda = Border(left=fino, right=fino, top=fino, bottom=fino)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Calendário"
    anos = range(1, inst.anos + 1)
    ws.append(["Dia", "Turno"] + [f"{a}.º ano" for a in anos])
    por_celula: dict[tuple[date, int, int], list[str]] = {}
    for m in ms:
        u = inst.uc(m.uc)
        if u:
            por_celula.setdefault((m.data, m.turno, u.ano), []).append(m.uc)
    for i, d in enumerate(inst.calendario.dias, start=1):
        for t in TURNOS:
            linha = [f"{DIAS_SEMANA[d.weekday()]} {d:%d/%m/%Y}" if t == TURNOS[0] else "", NOME_TURNO[t]]
            ws.append(linha + [", ".join(sorted(por_celula.get((d, t, a), []))) for a in anos])
            r = ws.max_row
            for a in anos:
                cel = ws.cell(r, 2 + a)
                nomes = por_celula.get((d, t, a), [])
                if not inst.disponivel(a, i, t):
                    cel.fill = cinza
                    if not nomes:
                        cel.value = "indisponível"
                if any(n in em_hard for n in nomes):
                    cel.fill = vermelho
                elif any(n in em_soft for n in nomes):
                    cel.fill = amarelo
    for linha in ws.iter_rows():
        for cel in linha:
            cel.border = borda
            cel.alignment = Alignment(vertical="center", wrap_text=True)
    for cel in ws[1]:
        cel.font = negrito
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 8
    for a in anos:
        ws.column_dimensions[openpyxl.utils.get_column_letter(2 + a)].width = 22
    ws.freeze_panes = "C2"

    wl = wb.create_sheet("Lista")
    wl.append(["UC", "Ano", "Data", "Dia da semana", "Turno"])
    for m in sorted(ms, key=lambda m: (m.data, m.turno, m.uc)):
        u = inst.uc(m.uc)
        wl.append([m.uc, u.ano if u else "", m.data, DIAS_SEMANA[m.data.weekday()], NOME_TURNO[m.turno]])
    for cel in wl["C"][1:]:
        cel.number_format = "dd/mm/yyyy"
    for cel in wl[1]:
        cel.font = negrito
    for col, larg in zip("ABCDE", [12, 6, 12, 15, 9]):
        wl.column_dimensions[col].width = larg

    wp = wb.create_sheet("Problemas")
    wp.append(["Regra", "Tipo", "Descrição", "Custo"])
    for v in sorted(rel.violacoes, key=lambda v: (v.regra not in checker.REGRAS_HARD, v.regra)):
        wp.append([v.regra, "obrigatória" if v.regra in checker.REGRAS_HARD else "preferência", v.descricao, v.custo])
    if not rel.violacoes:
        wp.append(["", "", "Nenhum problema encontrado.", ""])
    for cel in wp[1]:
        cel.font = negrito
    for col, larg in zip("ABCD", [18, 12, 90, 7]):
        wp.column_dimensions[col].width = larg

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------------
# Servidor
# ----------------------------------------------------------------------

class Pedido(BaseHTTPRequestHandler):
    server_version = "CalendarioExames/1"

    def log_message(self, fmt, *args):  # sem ruído no terminal
        pass

    def _enviar(self, corpo: bytes, tipo: str, estado: int = 200, extra: dict | None = None) -> None:
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, dados, estado: int = 200) -> None:
        self._enviar(json.dumps(dados, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", estado)

    def _corpo(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > TAMANHO_MAXIMO:
            raise ValueError("Ficheiro demasiado grande.")
        return self.rfile.read(n)

    def _corpo_json(self):
        return json.loads(self._corpo() or b"{}")

    def do_GET(self) -> None:
        url = urlparse(self.path)
        try:
            if url.path == "/api/estado":
                import run_cplex
                with ESTADO.lock:
                    inst = ESTADO.inst
                    nome = ESTADO.nome
                self._json({
                    "cplex": run_cplex.encontrar_oplrun() is not None,
                    "exemplo": EXEMPLO.exists(),
                    "ultimo": (SAIDA / "calendario.csv").exists() or (SAIDA / "interface" / "calendario.csv").exists(),
                    "instancia": instancia_json(inst, nome) if inst else None,
                })
            elif url.path == "/api/regras":
                self._json(ler_regras())
            elif url.path == "/api/feedback":
                self._json(json.loads(FEEDBACK.read_text(encoding="utf-8")) if FEEDBACK.exists() else {})
            elif url.path == "/api/ultimo":
                for c in (SAIDA / "interface" / "calendario.csv", SAIDA / "calendario.csv"):
                    if c.exists():
                        self._json(ler_mapa_csv(c.read_text(encoding="utf-8-sig"), c.name))
                        return
                self._json({"erros": ["Ainda não há nenhum calendário gerado."]})
            else:
                self._estatico(url.path)
        except Exception as e:
            self._json({"erros": [f"Erro inesperado: {e}"]}, 500)

    def do_POST(self) -> None:
        url = urlparse(self.path)
        q = parse_qs(url.query)
        sexta_segunda = q.get("sextaSegunda", ["0"])[0] == "1"
        try:
            if url.path == "/api/excel":
                nome = unquote(self.headers.get("X-Nome-Ficheiro") or "Dados.xlsx")
                self._json(abrir_excel(self._corpo(), nome, sexta_segunda))
            elif url.path == "/api/exemplo":
                self._json(abrir_excel(EXEMPLO.read_bytes(), EXEMPLO.name, sexta_segunda))
            elif url.path == "/api/opcoes":
                with ESTADO.lock:
                    excel, nome = ESTADO.excel, ESTADO.nome
                if excel is None:
                    raise ValueError("Ainda não foi aberto nenhum Excel.")
                self._json(abrir_excel(excel, nome, sexta_segunda))
            elif url.path == "/api/verificar":
                inst = instancia_atual()
                ms = marcacoes_de_json(self._corpo_json().get("marcacoes", []))
                self._json(relatorio_json(checker.verificar(inst, ms)))
            elif url.path == "/api/mapa":
                nome = unquote(self.headers.get("X-Nome-Ficheiro") or "mapa.csv")
                self._json(ler_mapa_csv(self._corpo().decode("utf-8-sig", errors="replace"), nome))
            elif url.path == "/api/gerar":
                self._json(gerar())
            elif url.path == "/api/sugestao":
                import heuristica
                self._json({"marcacoes": marcacoes_json(heuristica.gerar(instancia_atual(), segundos=10))})
            elif url.path == "/api/exportar":
                inst = instancia_atual()
                ms = marcacoes_de_json(self._corpo_json().get("marcacoes", []))
                nome = f"calendario-{datetime.now():%Y%m%d-%H%M}.xlsx"
                self._enviar(exportar_excel(inst, ms),
                             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             extra={"Content-Disposition": f'attachment; filename="{nome}"'})
            elif url.path == "/api/feedback":
                dados = self._corpo_json()
                SAIDA.mkdir(exist_ok=True)
                FEEDBACK.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
                self._json({"ok": True, "ficheiro": str(FEEDBACK)})
            else:
                self._json({"erros": ["Pedido desconhecido."]}, 404)
        except (ValueError, KeyError, TypeError) as e:
            self._json({"erros": [str(e)]}, 400)
        except Exception as e:
            self._json({"erros": [f"Erro inesperado: {e}"]}, 500)

    def _estatico(self, caminho: str) -> None:
        rel = "index.html" if caminho in ("", "/") else caminho.lstrip("/")
        alvo = (WEB / rel).resolve()
        if WEB.resolve() not in alvo.parents or not alvo.is_file():
            self._enviar(b"Nao encontrado", "text/plain; charset=utf-8", HTTPStatus.NOT_FOUND)
            return
        self._enviar(alvo.read_bytes(), TIPOS.get(alvo.suffix, "application/octet-stream"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Abre a interface do calendário de exames no browser.")
    ap.add_argument("--porta", type=int, default=8765)
    ap.add_argument("--sem-browser", action="store_true", help="não abrir o browser automaticamente")
    args = ap.parse_args(argv)
    try:
        servidor = ThreadingHTTPServer(("127.0.0.1", args.porta), Pedido)
    except OSError:
        print(f"A porta {args.porta} está ocupada. A interface já está aberta? "
              f"Tenta http://127.0.0.1:{args.porta} ou usa --porta.", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{args.porta}"
    print(f"Interface do calendário de exames em {url}")
    print("Para fechar, carrega Ctrl+C nesta janela.")
    if not args.sem_browser:
        threading.Timer(0.6, webbrowser.open, args=(url,)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nFechado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
