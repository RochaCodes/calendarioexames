# Mapas de exames de anos anteriores

Cada pasta é um mapa. O `validacao.py` verifica-os contra as regras de
`docs/regras.md` e escreve o relatório em `saida/validacao.md`.

```sh
python validacao.py                 # todos os mapas desta pasta
python validacao.py historico/X     # só um
```

## Uma pasta por mapa

```
historico/2024-25-1S-normal/
  mapa.csv        obrigatório
  meta.json       recomendado
  instancia.xlsx  se existir o Excel desse ano
  ucs.csv         se não existir o Excel
```

**`mapa.csv`**: o mapa, no mesmo formato que o resto do projeto.

```
UC;Data;Turno
AMI;12/01/2025;Manhã
```

**`ucs.csv`** (só sem Excel): o ano curricular de cada UC.

```
UC;Ano
AMI;1
```

**`meta.json`**:

```json
{
  "descricao": "Época normal do 1.º semestre de 2024/25, L.EIC",
  "ano_letivo": "2024/25",
  "epoca": "normal 1.º S",
  "estado": "aprovado",
  "fonte": "SIGARRA, Mapa de Exames L.EIC (consultado a 2026-11-20)",
  "inicio": "2025-01-06",
  "fim": "2025-01-24",
  "indisponibilidade": [{"ano": 1, "de": "2025-01-06", "ate": "2025-01-10", "nota": "..."}]
}
```

- `estado`: `aprovado` (o mapa que foi usado) ou outro valor, por exemplo
  `rascunho` ou `rejeitado`. Só os aprovados contam como prova sobre as regras.
- `prova` (opcional): `false` tira um mapa aprovado das contagens e das decisões
  de interpretação, mas deixa-o nos exemplos do relatório. Diz porquê em
  `prova_motivo`. Serve, por exemplo, para uma época cujas regras ainda não se
  sabe se são as mesmas. `"sintetico": true` tem o mesmo efeito.
- `inicio`/`fim`: datas da época. Sem elas, usa-se o primeiro e o último exame
  do mapa, o que pode esconder dias livres no início e no fim.
- `indisponibilidade`: só se se souber. Sem ela, nenhum ano fica bloqueado.

## O que se perde sem o Excel desse ano

Sem `instancia.xlsx` não se sabe que UCs tinham dia fixo nem a data da última
avaliação, por isso a **R3** e a **S2** ficam por verificar. A indisponibilidade
por omissão (decisão I6) também não é aplicada, porque é uma das decisões que a
validação testa.

## Onde arranjar os mapas

- **SIGARRA:** o "Mapa de Exames" da L.EIC (`exa_geral.mapa_de_exames?p_curso_id=22841`)
  só abre com sessão iniciada (estudantes e pessoal) e só mostra as chamadas do
  ano letivo atual: o parâmetro `p_ano_lectivo` é ignorado e a lista de
  chamadas não tem anos anteriores. Dá a UC, o dia, a hora e as salas. O ano
  curricular vem do plano de estudos (`cur_geral.cur_planos_estudos_view`).
  Os mapas de anos anteriores têm de vir do secretariado.
- **Secretariado do DEI:** os mapas aprovados de cada ano e, se houver, os
  Excel usados para os fazer (com os dias fixos e as indisponibilidades).
  Vale a pena pedir também versões **rejeitadas** ou alteradas, com o motivo:
  são a melhor prova de regras em falta.

## Mapas que já cá estão

- `2026-27-1S-normal/` e `2026-27-1S-recurso/`: as épocas normal e de recurso
  do 1.º semestre de 2026/27, tiradas do SIGARRA a 2026-12-10. As escolhas feitas
  ao passar o mapa para `mapa.csv` (que provas contam, o corte entre manhã e
  tarde, as datas da época) estão nas `notas` de cada `meta.json`. Todas as
  provas publicadas, sem cortes, estão em `2026-27-1S-normal/sigarra.csv`.
- `exemplo-sintetico/`: não é um mapa real. É o calendário do CPLEX para uma
  versão anterior do `dados/exemplo.xlsx`, com dois desvios de propósito (dois exames do 2.º ano no
  mesmo dia; um exame do 1.º ano na 1.ª semana), para mostrar o que o relatório
  deteta. Tem `"sintetico": true` no `meta.json`, por isso aparece na secção 1
  do relatório mas não conta como prova para as decisões de interpretação.
