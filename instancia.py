"""Instância do problema: leitura e validação do Excel, calendário da época
e escrita do .dat para modelo/exames.mod.

É o único sítio que sabe o formato do Excel e o significado das datas.
O run_cplex.py e o checker.py usam ambos este módulo.

Formato do Excel (folha "input"):
  D1   data de início da época (tem de ser um dia útil)
  D2   data de fim da época (opcional; por omissão, 15 dias úteis)
  linha 3: cabeçalhos; a partir da linha 4, uma UC por linha, até à
  primeira linha sem UC:
    A UC   B Ano   C Exame_Final (1/0)
    D Data atribuída (dia fixo; vazia = sem dia fixo)
    F Data da última avaliação (vazia = sem avaliação registada)
  As colunas E e G (fórmulas) são ignoradas.

Folha "indisponibilidade" (opcional), a partir da linha 2:
    A Ano (vazio = todos)   B De   C Até (vazio = só o dia "De")
    D Turno (Manhã, Tarde ou vazio = ambos)   E Nota (livre)
  Sem esta folha, aplica-se BLOQUEIOS_POR_OMISSAO.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

MANHA, TARDE = 1, 2
TURNOS = (MANHA, TARDE)
NOME_TURNO = {MANHA: "Manhã", TARDE: "Tarde"}
DIAS_SEMANA = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]

FOLHA_INPUT = "input"
FOLHA_INDISPONIBILIDADE = "indisponibilidade"
CELULA_INICIO, CELULA_FIM = "D1", "D2"
LINHA_PRIMEIRA_UC = 4
COL_UC, COL_ANO, COL_EXAME, COL_DIA_FIXO, COL_ULTIMA_AVAL = 1, 2, 3, 4, 6

DIAS_UTEIS_POR_OMISSAO = 15

# Prioridade de cada regra soft (ver docs/regras.md). Vão para o .dat.
PESOS = {
    "S1_DiaSeguido": 7,
    "S2_Ordem": 3,
    "S3_Espacamento": 20,
    "S4_DescansoCurto": 5,
    "S5_TurnoUnico": 10,
}
NOME_PESO_OPL = {
    "S1_DiaSeguido": "PesoDiaSeguido",
    "S2_Ordem": "PesoOrdem",
    "S3_Espacamento": "PesoEspacamento",
    "S4_DescansoCurto": "PesoDescanso",
    "S5_TurnoUnico": "PesoTurnoUnico",
}


class ErroDados(Exception):
    """Dados de entrada inválidos. A mensagem lista todos os problemas."""


@dataclass(frozen=True)
class UC:
    nome: str
    ano: int
    exame_final: bool
    dia_fixo: date | None
    ultima_aval: date | None
    linha: int = 0  # linha no Excel, para as mensagens (0 = não veio do Excel)


@dataclass(frozen=True)
class Bloqueio:
    """Ano (None = todos) indisponível entre `de` e `ate`, num turno (None = ambos)."""
    ano: int | None
    de: date
    ate: date
    turno: int | None = None
    nota: str = ""


@dataclass(frozen=True)
class Calendario:
    """Dias úteis da época. O índice OPL do dia dias[i] é i + 1."""
    dias: tuple[date, ...]
    sexta_segunda_seguidos: bool = False
    distancia_dias_uteis: bool = False  # I8: distâncias em dias úteis (True) ou de calendário (False)

    def indice(self, d: date) -> int | None:
        try:
            return self.dias.index(d) + 1
        except ValueError:
            return None

    def data(self, indice: int) -> date:
        return self.dias[indice - 1]

    def dia_calendario(self, indice: int) -> int:
        """Dias de calendário desde o 1.º dia da época (0, 1, 2, 3, 4, 7, ...)."""
        return (self.data(indice) - self.dias[0]).days

    def posicao(self, d: date) -> int:
        """Posição de d na época, para medir distâncias (S2, S3).

        Dias de calendário desde o 1.º dia da época ou, com distancia_dias_uteis
        (decisão I8, leitura b), dias úteis: de sexta a segunda é 1 dia.
        """
        corridos = (d - self.dias[0]).days
        if not self.distancia_dias_uteis:
            return corridos
        de = min(d, self.dias[0])
        uteis = sum(1 for k in range(abs(corridos)) if (de + timedelta(days=k)).weekday() < 5)
        return uteis if corridos >= 0 else -uteis

    @property
    def consecutivos(self) -> list[tuple[int, int]]:
        """Pares de dias que contam como "dias seguidos".

        Dias de calendário seguidos contam sempre. Sexta -> segunda só conta
        com sexta_segunda_seguidos=True (decisão I3 em docs/regras.md).
        """
        pares = []
        for i in range(1, len(self.dias)):
            salto = (self.dias[i] - self.dias[i - 1]).days
            sexta_segunda = self.dias[i - 1].weekday() == 4 and salto == 3
            if salto == 1 or (sexta_segunda and self.sexta_segunda_seguidos):
                pares.append((i, i + 1))
        return pares


@dataclass
class Instancia:
    ucs: list[UC]
    calendario: Calendario
    bloqueios: list[Bloqueio]
    pesos: dict[str, int] = field(default_factory=lambda: dict(PESOS))
    avisos: list[str] = field(default_factory=list)
    # Leituras das decisões de interpretação que mudam regras (ver docs/ambiguidades.json).
    r4_mesmo_ano: bool = True   # I1: a R4 também proíbe o mesmo ano (True) ou só anos seguidos (False)
    s2_sentido: int = 1         # I2: 1 = a UC avaliada há mais tempo vai primeiro; -1 = o contrário
    s1_s4_somam: bool = True    # I7: tarde seguida da manhã seguinte conta na S1 e na S4 (True) ou só na S4
    s1_s4_por_grupo: bool = True  # I9: S1 e S4 contam por grupo {a, a+1} (True) ou por par de anos (False)
    s2_sem_data_no_inicio: bool = False  # I10: UC sem data conta como avaliada no início da época (True)

    @property
    def inicio(self) -> date:
        return self.calendario.dias[0]

    @property
    def anos(self) -> int:
        return max(u.ano for u in self.ucs)

    @property
    def com_exame(self) -> list[UC]:
        return [u for u in self.ucs if u.exame_final]

    def uc(self, nome: str) -> UC | None:
        return next((u for u in self.ucs if u.nome == nome), None)

    def disponivel(self, ano: int, indice: int, turno: int) -> bool:
        d = self.calendario.data(indice)
        return not any(
            (b.ano is None or b.ano == ano)
            and b.de <= d <= b.ate
            and (b.turno is None or b.turno == turno)
            for b in self.bloqueios
        )

    def ultima_aval(self, uc: UC) -> date | None:
        """Data da última avaliação para a S2.

        Sem data, a UC fica fora da S2 ou, com s2_sem_data_no_inicio (decisão I10,
        leitura b), conta como avaliada no dia de início da época.
        """
        if uc.ultima_aval is None and self.s2_sem_data_no_inicio:
            return self.inicio
        return uc.ultima_aval

    def dias_desde_ultima_aval(self, uc: UC) -> int:
        """Dias entre a última avaliação e o início da época; -1 se não houver."""
        d = self.ultima_aval(uc)
        return -1 if d is None else (self.inicio - d).days


# ----------------------------------------------------------------------
# Calendário
# ----------------------------------------------------------------------

def dias_uteis(inicio: date, fim: date | None = None,
               n: int = DIAS_UTEIS_POR_OMISSAO) -> tuple[date, ...]:
    """Dias úteis de `inicio` a `fim` (inclusive), ou os primeiros `n`."""
    dias, d = [], inicio
    while (d <= fim) if fim else (len(dias) < n):
        if d.weekday() < 5:
            dias.append(d)
        d += timedelta(days=1)
    return tuple(dias)


def bloqueios_por_omissao(calendario: Calendario) -> list[Bloqueio]:
    """1.º ano sem exames nos primeiros 5 dias úteis.

    Era o que o gerador antigo fazia (e o FinalV3.dat também). A regra não
    aparece nos documentos de regras: é a decisão I6 em docs/regras.md.
    """
    primeiros = calendario.dias[:5]
    return [Bloqueio(1, primeiros[0], primeiros[-1], None,
                     "por omissão: 1.º ano sem exames na 1.ª semana")]


# ----------------------------------------------------------------------
# Leitura do Excel
# ----------------------------------------------------------------------

def _como_data(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return None


def _vazio(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _sem_acentos(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def ler_turno(v) -> int | None:
    """'Manhã'/'M'/1 -> 1, 'Tarde'/'T'/2 -> 2, vazio/'Ambos' -> None. Erro se não for nada disto."""
    if _vazio(v):
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = _sem_acentos(str(v)).strip().lower()
    if s in ("1", "m", "manha"):
        return MANHA
    if s in ("2", "t", "tarde"):
        return TARDE
    if s in ("ambos", "todos"):
        return None
    raise ValueError(f"turno desconhecido: {v!r}")


def ler_excel(caminho: Path, sexta_segunda_seguidos: bool = False) -> Instancia:
    """Lê e valida o Excel. Lança ErroDados com todos os problemas encontrados."""
    import openpyxl

    wb = openpyxl.load_workbook(caminho, data_only=True)
    if FOLHA_INPUT not in wb.sheetnames:
        raise ErroDados(f"o Excel não tem a folha '{FOLHA_INPUT}'.")
    ws = wb[FOLHA_INPUT]
    erros: list[str] = []
    avisos: list[str] = []

    inicio = _como_data(ws[CELULA_INICIO].value)
    if inicio is None:
        raise ErroDados(f"{CELULA_INICIO} tem de ter a data de início da época.")
    if inicio.weekday() >= 5:
        raise ErroDados(f"{CELULA_INICIO}: a época começa num {DIAS_SEMANA[inicio.weekday()].lower()}"
                        " (tem de ser um dia útil).")
    fim = None
    if not _vazio(ws[CELULA_FIM].value):
        fim = _como_data(ws[CELULA_FIM].value)
        if fim is None or fim < inicio:
            raise ErroDados(f"{CELULA_FIM} tem de estar vazia ou ter uma data igual ou posterior a {CELULA_INICIO}.")
    calendario = Calendario(dias_uteis(inicio, fim), sexta_segunda_seguidos)
    ultimo = calendario.dias[-1]

    ucs: list[UC] = []
    vistas: dict[str, int] = {}
    r = LINHA_PRIMEIRA_UC
    while not _vazio(ws.cell(r, COL_UC).value):
        nome = str(ws.cell(r, COL_UC).value).strip()
        ref = f"{nome} (linha {r})"
        if nome in vistas:
            erros.append(f"{ref}: UC repetida (já aparece na linha {vistas[nome]}).")
        vistas[nome] = r
        if '"' in nome:
            erros.append(f"{ref}: o nome da UC não pode ter aspas.")

        v_ano = ws.cell(r, COL_ANO).value
        ano = int(v_ano) if isinstance(v_ano, (int, float)) and float(v_ano).is_integer() else None
        if ano is None or ano < 1:
            erros.append(f"{ref}, B{r}: o ano tem de ser um inteiro >= 1 (está {v_ano!r}).")
            ano = 1

        v_ex = ws.cell(r, COL_EXAME).value
        if v_ex in (0, 1):
            exame = bool(v_ex)
        else:
            erros.append(f"{ref}, C{r}: Exame_Final tem de ser 0 ou 1 (está {v_ex!r}).")
            exame = False

        v_fixo = ws.cell(r, COL_DIA_FIXO).value
        dia_fixo = None
        if not _vazio(v_fixo):
            dia_fixo = _como_data(v_fixo)
            cel = f"{ref}, D{r}"
            if dia_fixo is None:
                erros.append(f"{cel}: a data atribuída não é uma data ({v_fixo!r}).")
            elif not exame:
                avisos.append(f"{cel}: tem data atribuída mas Exame_Final = 0; a data é ignorada.")
                dia_fixo = None
            elif dia_fixo.weekday() >= 5:
                erros.append(f"{cel}: {dia_fixo:%d/%m/%Y} é um {DIAS_SEMANA[dia_fixo.weekday()].lower()}.")
            elif not inicio <= dia_fixo <= ultimo:
                erros.append(f"{cel}: {dia_fixo:%d/%m/%Y} está fora da época "
                             f"({inicio:%d/%m/%Y} a {ultimo:%d/%m/%Y}).")

        v_aval = ws.cell(r, COL_ULTIMA_AVAL).value
        ultima = None
        if _vazio(v_aval):
            if exame:
                avisos.append(f"{ref}, F{r}: sem data da última avaliação; a UC fica fora da regra S2 (ordem).")
        else:
            ultima = _como_data(v_aval)
            if ultima is None:
                erros.append(f"{ref}, F{r}: a data da última avaliação não é uma data ({v_aval!r}).")
            elif ultima > inicio:
                erros.append(f"{ref}, F{r}: a última avaliação ({ultima:%d/%m/%Y}) é depois do início da época.")
            elif ultima == inicio and exame:
                avisos.append(f"{ref}, F{r}: a última avaliação é no dia de início da época. "
                              "Confirma que não é um valor por preencher.")

        ucs.append(UC(nome, ano, exame, dia_fixo, ultima, r))
        r += 1

    if not ucs:
        erros.append(f"a folha '{FOLHA_INPUT}' não tem UCs a partir da linha {LINHA_PRIMEIRA_UC}.")

    if FOLHA_INDISPONIBILIDADE in wb.sheetnames:
        bloqueios = _ler_bloqueios(wb[FOLHA_INDISPONIBILIDADE], erros)
    else:
        bloqueios = bloqueios_por_omissao(calendario)
        avisos.append(f"sem folha '{FOLHA_INDISPONIBILIDADE}': aplica-se a regra por omissão "
                      "(1.º ano sem exames nos primeiros 5 dias úteis).")

    inst = Instancia(ucs, calendario, bloqueios, avisos=avisos)
    if not erros:
        erros = erros_dias_fixos(inst)
        # No Excel antigo, pôr a data de início era a forma de dizer "sem dia fixo".
        no_inicio = [u for u in inst.com_exame if u.dia_fixo == inicio]
        if erros and len(no_inicio) > 1:
            erros.insert(0, f"{len(no_inicio)} UCs têm a data atribuída igual à data de início ("
                         + ", ".join(f"D{u.linha}" for u in no_inicio)
                         + "). Se isso queria dizer 'sem dia fixo', deixa essas células vazias."
                         " Problemas que isso causa:")
    if erros:
        raise ErroDados("\n".join(f"  - {e}" for e in erros))
    return inst


def _ler_bloqueios(ws, erros: list[str]) -> list[Bloqueio]:
    bloqueios = []
    for r in range(2, ws.max_row + 1):
        valores = [ws.cell(r, c).value for c in range(1, 6)]
        if all(_vazio(v) for v in valores[:4]):
            continue
        v_ano, v_de, v_ate, v_turno, v_nota = valores
        ref = f"folha '{ws.title}', linha {r}"
        ano = None
        if not _vazio(v_ano):
            if isinstance(v_ano, (int, float)) and float(v_ano).is_integer() and v_ano >= 1:
                ano = int(v_ano)
            else:
                erros.append(f"{ref}: o ano tem de ser um inteiro >= 1 ou ficar vazio (está {v_ano!r}).")
                continue
        de = _como_data(v_de)
        ate = de if _vazio(v_ate) else _como_data(v_ate)
        if de is None or ate is None or ate < de:
            erros.append(f"{ref}: 'De' tem de ser uma data e 'Até' tem de estar vazio ou ser uma data >= 'De'.")
            continue
        try:
            turno = ler_turno(v_turno)
        except ValueError as e:
            erros.append(f"{ref}: {e} (usa Manhã, Tarde ou deixa vazio).")
            continue
        bloqueios.append(Bloqueio(ano, de, ate, turno, "" if _vazio(v_nota) else str(v_nota)))
    return bloqueios


def erros_dias_fixos(inst: Instancia) -> list[str]:
    """Os dias fixos sozinhos já tornam o problema impossível? (R2 e R4)

    Sem isto, o CPLEX só diria "sem solução". Aqui a mensagem diz que UCs são.
    """
    erros = []
    fixos = [u for u in inst.com_exame if u.dia_fixo]
    for u in fixos:
        i = inst.calendario.indice(u.dia_fixo)
        if not any(inst.disponivel(u.ano, i, t) for t in TURNOS):
            erros.append(f"{u.nome} (D{u.linha}): dia fixo {u.dia_fixo:%d/%m/%Y}, mas o {u.ano}.º ano "
                         "não pode ter exames nesse dia (R2).")
    for dia in sorted({u.dia_fixo for u in fixos}):
        nesse_dia = [u for u in fixos if u.dia_fixo == dia]
        if any(abs(a.ano - b.ano) <= 1 for i, a in enumerate(nesse_dia) for b in nesse_dia[i + 1:]):
            erros.append(f"{dia:%d/%m/%Y}: " + ", ".join(f"{u.nome} ({u.ano}.º, D{u.linha})" for u in nesse_dia)
                         + " têm este dia fixo, mas não pode haver dois exames do mesmo ano ou de anos"
                         " seguidos no mesmo dia (R4).")
    return erros


# ----------------------------------------------------------------------
# Escrita do .dat
# ----------------------------------------------------------------------

def _lista(valores) -> str:
    return "[" + ", ".join(str(v) for v in valores) + "]"


def escrever_dat(inst: Instancia, caminho: Path, origem: str = "") -> None:
    caminho.write_text(texto_dat(inst, origem), encoding="utf-8")


def texto_dat(inst: Instancia, origem: str = "") -> str:
    """O .dat da instância. Dois .dat iguais são o mesmo problema para o modelo e para o checker."""
    cal = inst.calendario
    n = len(cal.dias)
    ucs = inst.ucs

    disponivel = []
    for a in range(1, inst.anos + 1):
        linha = ", ".join("[" + ",".join(str(int(inst.disponivel(a, i, t))) for t in TURNOS) + "]"
                          for i in range(1, n + 1))
        disponivel.append(f"  [{linha}]")

    datas = ", ".join(f"{i}={d:%d/%m}" for i, d in enumerate(cal.dias, start=1))
    linhas = [
        "// Gerado por run_cplex.py" + (f" a partir de {origem}" if origem else "") + ". Não editar à mão.",
        f"// Época: {cal.dias[0]:%d/%m/%Y} a {cal.dias[-1]:%d/%m/%Y}. Dias: {datas}",
        "",
        "UCs = {" + ", ".join(f'"{u.nome}"' for u in ucs) + "};",
        f"Anos = {inst.anos};",
        f"Ano = {_lista(u.ano for u in ucs)};",
        f"ExameFinal = {_lista(int(u.exame_final) for u in ucs)};",
        f"DiaAtribuido = {_lista(cal.indice(u.dia_fixo) if u.dia_fixo and u.exame_final else 0 for u in ucs)};",
        f"DiasDesdeUltimaAval = {_lista(inst.dias_desde_ultima_aval(u) if u.exame_final else -1 for u in ucs)};",
        "",
        "Dias = {" + ", ".join(str(i) for i in range(1, n + 1)) + "};",
        f"DiaCalendario = {_lista(cal.posicao(d) for d in cal.dias)};  // I8: "
        + ("dias úteis" if cal.distancia_dias_uteis else "dias de calendário"),
        "Disponivel = [",
        ",\n".join(disponivel),
        "];",
        "Consecutivos = {" + ", ".join(f"<{a},{b}>" for a, b in cal.consecutivos) + "};",
        "",
        *(f"{NOME_PESO_OPL[regra]} = {peso};" for regra, peso in inst.pesos.items()),
        "",
        "// Leituras das decisões de interpretação (docs/ambiguidades.json)",
        f"R4MesmoAno = {int(inst.r4_mesmo_ano)};    // I1",
        f"SentidoOrdem = {inst.s2_sentido};  // I2",
        f"S1S4Somam = {int(inst.s1_s4_somam)};     // I7",
        f"S1S4PorGrupo = {int(inst.s1_s4_por_grupo)};  // I9",
        "",
    ]
    return "\n".join(linhas)
