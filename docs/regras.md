# Regras do calendário de exames

Cada regra tem um id, que é também o nome da restrição em `modelo/exames.mod`
e da verificação em `checker.py`. Se o CPLEX não encontrar solução, o conflict
refiner devolve estes nomes (por exemplo, `R3_DiaFixo["AMI"]`).

Fontes (documentos internos, não incluídos no repositório):

- **[E]**: email do secretariado com as regras de marcação de avaliações da L.EIC.
- **[N]**: documento "Regras e prioridades marcação de exames".

## Regras no modelo

| Id | Regra | Tipo | Peso | Fonte | Decisões |
|---|---|---|---|---|---|
| `R1_UmExame` | Cada UC com exame final tem exatamente um exame na época. | hard | | implícita | |
| `R2_Disponivel` | Só há exames nos dias e turnos em que o ano da UC está disponível. | hard | | [N] | I6 |
| `R3_DiaFixo` | Uma UC com dia fixo tem o exame nesse dia. | hard | | [N] | |
| `R4_AnosSeguidos` | Não pode haver exames de anos seguidos no mesmo dia. | hard | | [E] [N] | I1, I5 |
| `S1_DiaSeguido` | Evitar exames do mesmo ano ou de anos seguidos em dias seguidos. | soft | 7 | [N] ("mancha de estudo") | I3, I9 |
| `S2_Ordem` | A UC avaliada há mais tempo deve ter o exame antes. | soft | 3 | [N] | I2, I8, I10 |
| `S3_Espacamento` | Maximizar, em cada ano, a menor distância entre dois exames. | soft | −20 | [N] ("maximizar a distância") | I8 |
| `S4_DescansoCurto` | Evitar um exame à tarde seguido de outro na manhã seguinte (mesmo grupo de anos). | soft | 5 | [N] ("descanso") | I3, I7, I9 |
| `S5_TurnoUnico` | Evitar mais de um exame no mesmo turno. | soft | 10 | [N] ("preferência para turno único") | I4 |

O objetivo minimiza `Σ peso × penalização` das regras soft. O S3 é uma
recompensa e entra com sinal negativo. Os pesos estão em `PESOS`
(`instancia.py`) e chegam ao modelo pelo `.dat`.

Um **grupo** é um par de anos seguidos `{a, a+1}`: com 3 anos, os grupos são
`{1, 2}` e `{2, 3}`. Se o curso só tiver um ano, o grupo é esse ano.

## Decisões de interpretação

São escolhas que o texto das fontes não resolve. Estão escritas aqui para se
poderem discutir e mudar.

- **I1.** A R4 também proíbe dois exames do **mesmo** ano no mesmo dia. O texto
  só fala de anos seguidos, por isso esta regra é mais forte do que a fonte.
- **I2.** Sentido da S2. A fonte diz: "Se uma UC tiver avaliação contínua mais
  tarde, talvez o exame dela também deva ocorrer mais tarde". Por isso a UC
  avaliada há mais tempo vai primeiro. Do `FinalV1.mod` em diante, o modelo
  fazia o contrário (corrigido no commit `d20785c`).
- **I3.** Sexta → segunda **não** conta como "dias seguidos", porque o fim de
  semana dá dois dias de estudo. A opção `--sexta-segunda-seguidos` muda isto.
  Antes, o resultado dependia da origem dos dados: o gerador Python contava
  sexta → segunda como seguidos e o `FinalV3.dat` não.
- **I4.** "Turno único" é lido como "no máximo um exame por manhã ou por tarde,
  em todos os anos". No email [E], "turnos" são as duas sessões de uma prova
  numa sala de computadores, por isso a leitura é ambígua.
- **I5.** O ano curricular serve de substituto para a "sobreposição de
  inscritos" [E] [N]. Os alunos com UCs de outros anos (em atraso) não são
  considerados.
- **I6.** O 1.º ano não tem exames nos primeiros 5 dias úteis. Esta regra não
  aparece nas fontes, mas estava no gerador antigo e no `FinalV3.dat`. Aplica-se
  por omissão quando o Excel não tem a folha `indisponibilidade`.
- **I7.** A S4 soma à S1: um exame à tarde seguido de outro na manhã seguinte
  conta nas duas (7 + 5). Na outra leitura (`s1_s4_somam = false`) esse caso
  conta só na S4, e os outros casos de dias seguidos continuam na S1. Com os
  pesos atuais, isso torna uma tarde seguida da manhã seguinte (5) mais barata
  do que dois exames de manhã em dias seguidos (7).
- **I8.** As distâncias (S2, S3) contam-se em dias de calendário: de sexta a
  segunda são 3 dias. Com `distancia_dias_uteis` contam-se dias úteis: de sexta
  a segunda é 1 dia.
- **I9.** A S1 e a S4 contam por grupo. Dois exames do 2.º ano em dias seguidos
  contam duas vezes (grupos `{1, 2}` e `{2, 3}`), mas dois do 1.º ou do 3.º só
  contam uma. Mantém o comportamento do modelo original e falta decidir se é
  intencional. Na outra leitura (`s1_s4_por_grupo = false`) conta-se uma vez por
  par de anos (o mesmo ano, ou dois anos seguidos) e por par de dias seguidos.
- **I10.** Uma UC sem data da última avaliação fica fora da S2. Antes ficava com
  `UltimaAval = 0`, como se tivesse sido avaliada no dia de início da época; essa
  leitura continua disponível com `s2_sem_data_no_inicio`.

## Citações das fontes

O texto literal da fonte de cada regra, para a rastreabilidade (regra ->
citação -> decisões). Os relatórios da validação (`validacao.py`) mostram-no
junto de cada violação. As que estão "por preencher" têm de ser copiadas dos
documentos [E] e [N].

- `R1_UmExame`: implícita (não há texto; cada UC com exame tem um exame).
- `R2_Disponivel`: por preencher
- `R3_DiaFixo`: por preencher
- `R4_AnosSeguidos`: "Não marcar testes de anos seguidos no mesmo dia." [E]
- `S1_DiaSeguido`: por preencher ("mancha de estudo") [N]
- `S2_Ordem`: "Se uma UC tiver avaliação contínua mais tarde, talvez o exame dela também deva ocorrer mais tarde." [N]
- `S3_Espacamento`: por preencher ("maximizar a distância") [N]
- `S4_DescansoCurto`: por preencher ("descanso") [N]
- `S5_TurnoUnico`: por preencher ("preferência para turno único") [N]

## Regras das fontes que o modelo ainda não tem

| Regra | Fonte | Nota |
|---|---|---|
| Períodos por ano (1.º: tardes; 2.º: segundas e sextas de manhã; 3.º: segunda a quinta à tarde) | [E] | Já se pode exprimir com a folha `indisponibilidade`. Falta confirmar se se aplica à época de exames, porque o email fala de avaliações durante o semestre. |
| No 1.º semestre, quarta-feira só até às 17h | [E] | A divisão manhã/tarde não tem detalhe suficiente. |
| Duração máxima das provas (120, 150 ou 180 min) | [E] | O modelo não tem durações. |
| Salas de computadores (4 salas, cerca de 220 lugares, 2 turnos) | [E] | O modelo não tem salas. |
| Salas com ≥ 70 lugares; salas grandes; vigilantes | [N] | Marcado nas fontes como "extra". |
| O regente indica a data pretendida, 2 alternativas e os dias em que está indisponível | [E] [N] | Só existe "dia fixo" (R3). |
| Folga entre a época normal e a de recurso | [N] | As duas épocas não estão ligadas. |
| Alunos com UCs de vários anos | [E] [N] | Ver I5. |
