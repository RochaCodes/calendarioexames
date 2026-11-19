# calendarioexames

Gerador do calendário de exames da L.EIC (FEUP) com IBM ILOG CPLEX (OPL) e Python.

Continua o projeto [Optimizing-the-exam-schedule](https://github.com/gamicmf/Optimizing-the-exam-schedule)
(Projeto Integrador da L.EIC). O histórico original foi mantido. As alterações
feitas a partir daí estão resumidas no fim deste ficheiro.

## Estrutura

| Ficheiro | O que faz |
|---|---|
| `modelo/exames.mod` | O modelo. Cada restrição tem o nome da regra que implementa. |
| `instancia.py` | Lê e valida o Excel, constrói o calendário da época e escreve o `.dat`. |
| `run_cplex.py` | Pipeline: Excel → `.dat` → `oplrun` → Excel e CSV → checker. |
| `checker.py` | Verifica qualquer calendário regra a regra, sem usar o modelo. |
| `interface.py`, `web/` | Interface no browser para ver, verificar e ajustar o calendário (ver abaixo). |
| `docs/regras.md` | Catálogo de regras: id, fonte, tipo, peso e decisões de interpretação. |
| `dados/exemplo.xlsx` | Exemplo de entrada (instância do 1.º semestre usada no projeto). |
| `dados/exemplo.dat` | O mesmo exemplo em `.dat`, para correr só o modelo ou usar o IDE do CPLEX. |
| `tests/` | Testes (`unittest`). Os de `test_modelo.py` precisam do CPLEX. |

## Requisitos

- IBM ILOG CPLEX Optimization Studio, com o `oplrun` (testado com a versão 22.2).
  O `run_cplex.py` procura-o na variável `OPLRUN`, no `PATH` e nas pastas de
  instalação habituais em Windows, macOS e Linux.
  Em macOS com Apple Silicon, o `.pkg` da versão 22.2 precisa do Rosetta 2
  (`sudo softwareupdate --install-rosetta`) e instala em `~/Applications/CPLEX_Studio222`.
- Python 3.9 ou mais recente e `pip install -r requirements.txt`.

## Como correr

```sh
cp dados/exemplo.xlsx Dados.xlsx       # Dados.xlsx não vai para o git
python run_cplex.py Dados.xlsx
```

O pipeline:

1. valida o Excel e, se encontrar problemas, diz a UC e a célula;
2. corre o modelo;
3. escreve o calendário na folha `output` do Excel e em `saida/calendario.csv`;
4. mostra o calendário e o resultado do checker para cada regra;
5. compara os totais do modelo com os do checker. Numa solução ótima têm de ser
   iguais; se não forem, o pipeline avisa e termina com código 2.

Se não houver solução, o pipeline corre o conflict refiner do CPLEX e lista as
restrições em conflito pelo nome (por exemplo, `R3_DiaFixo["AMI"]` e
`R4_AnosSeguidos[1][6]`).

Opções:

- `--sexta-segunda-seguidos`: sexta → segunda conta como dias seguidos (decisão I3).
- `--so-dat [--dat CAMINHO]`: só gera o `.dat`. Foi assim que se gerou o
  `dados/exemplo.dat`.

Só o modelo, sem Python:

```sh
oplrun modelo/exames.mod dados/exemplo.dat
```

Verificar um calendário feito noutro lado, por exemplo um mapa aprovado:

```sh
python checker.py Dados.xlsx mapa.csv  # mapa.csv: UC;Data;Turno  (ex.: AMI;12/01/2026;Manhã)
```

Testes:

```sh
python -m unittest discover -s tests -t .
```

## Interface para o secretariado

```sh
python interface.py        # abre http://127.0.0.1:8765 no browser
```

Sem terminal: duplo clique em `abrir-interface.command` (macOS) ou
`abrir-interface.bat` (Windows). Da primeira vez criam o ambiente Python.

O que dá para fazer:

- abrir o Excel (botão ou arrastar o ficheiro para a janela); os erros do Excel
  aparecem com a UC e a célula;
- gerar o calendário com o CPLEX (só se o `oplrun` estiver instalado) ou, sem
  CPLEX, com a "Sugestão rápida" (`heuristica.py`, ver abaixo); abrir
  um mapa em CSV (por exemplo, um mapa aprovado) ou marcar os exames à mão;
- ver o calendário por dia, turno e ano, com os turnos indisponíveis a cinzento;
- ver cada problema com a regra violada e os exames envolvidos (clicar num
  problema destaca os exames no calendário);
- arrastar um exame para outro dia ou turno; a verificação corre a cada
  alteração (com "Desfazer", também Ctrl/Cmd+Z);
- descarregar o calendário em Excel (grelha, lista e problemas) ou em CSV;
- no separador "Regras e interpretações", dizer se cada regra e cada decisão
  de interpretação está certa, e registar se um calendário seria aceite.

A verificação é a do `checker.py` e o texto das regras vem de
`docs/regras.md`: a interface não tem uma cópia própria das regras.
As respostas ficam em `saida/feedback.json` (fora do git) e podem ser
descarregadas em CSV. O servidor só aceita ligações do próprio computador.

### Sem CPLEX: `heuristica.py`

```sh
python heuristica.py Dados.xlsx        # escreve saida/calendario-heuristica.csv
```

Construção gulosa seguida de melhoria local (mover um exame, trocar dois).
Não tem regras próprias: compara calendários com o `checker.py` (primeiro as
violações hard, depois o objetivo). Não garante o ótimo nem prova que não há
solução. No exemplo chega a −213 em menos de 1 s; o ótimo do CPLEX é −220.

## Formato do Excel

Folha `input`:

| Célula / coluna | Conteúdo |
|---|---|
| `D1` | Data de início da época (um dia útil). |
| `D2` | Data de fim da época (opcional; por omissão, 15 dias úteis). |
| linha 3 | Cabeçalhos. A partir da linha 4, uma UC por linha, até à primeira linha sem UC. |
| `A` UC, `B` Ano, `C` Exame_Final (0/1) | |
| `D` Data atribuída | Dia fixo do exame. **Vazia = sem dia fixo.** |
| `F` Data da última avaliação | Vazia = sem avaliação registada (a UC fica fora da regra S2). |

As colunas `E` e `G` (fórmulas) são ignoradas.

Folha `indisponibilidade` (opcional). Cada linha bloqueia um ano num intervalo
de datas:

| `A` Ano | `B` De | `C` Até | `D` Turno | `E` Nota |
|---|---|---|---|---|
| vazio = todos os anos | data | vazio = só o dia "De" | `Manhã`, `Tarde` ou vazio (os dois turnos) | texto livre |

Sem esta folha, aplica-se a regra por omissão: o 1.º ano não tem exames nos
primeiros 5 dias úteis (decisão I6).

> **Excel antigo:** no `Dados.xlsx` do projeto, pôr a data de início na coluna D
> queria dizer "sem dia fixo". Agora essa data é o 1.º dia da época. O pipeline
> deteta este caso e pede para deixar essas células vazias.

## Alterações em relação ao projeto original

Bugs corrigidos (cada um tem um teste em `tests/`):

- O modelo ficava ilimitado quando um ano tinha menos de 2 exames: `MinDistAno` não tinha limite superior.
- Com um ano indisponível num dia, a restrição de dias seguidos deixava de penalizar os exames do ano a seguir.
- A ordem pela última avaliação estava invertida: a UC avaliada há mais tempo ia para o fim (decisão I2).
- A conversão de datas perdia o dia fixo quando era igual à data de início,
  passava os fins de semana para sexta-feira sem avisar e tratava as UCs sem
  data de avaliação como avaliadas no próprio dia.
- O `teste.mod` tinha marcadores de conflito de merge. O README descrevia uma
  variante "Windows nativa" que não existia.

Reestruturação:

- Um modelo (`modelo/exames.mod`) no lugar de 9 cópias, e um pipeline no lugar
  de 3. Os scripts `.bat` e `.sh` e o `xlsx_to_dat.py`/`csv_to_xlsx.py` deixaram
  de ser precisos.
- O calendário é construído em Python: quais são os dias, quais contam como
  seguidos (`Consecutivos`) e a distância entre eles (`DiaCalendario`). O modelo
  deixou de fazer contas com datas, e o mesmo Excel dá sempre o mesmo resultado.
- A disponibilidade passou a ser por ano, dia **e turno** (`Disponivel[ano][dia][turno]`).
- Os conjuntos derivados (`ComExame`, `Grupo`, `MesmoAno`, `Ordem`) substituem as
  guardas repetidas, e as variáveis só existem onde há restrições.
- As restrições têm nome (ids de `docs/regras.md`) e os pesos estão nos dados.
- O relatório e o "score" saíram do `.mod`. O score usava pesos diferentes dos
  do objetivo e denominadores que não eram piores casos reais. No lugar deles
  está o `checker.py`, que avalia qualquer calendário e confirma, regra a regra,
  os valores do modelo.
