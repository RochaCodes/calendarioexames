# Regras do calendário de exames

Cada regra tem um id, que é também o nome da restrição em `modelo/exames.mod`
e da verificação em `checker.py`. Se o CPLEX não encontrar solução, o conflict
refiner devolve estes nomes (por exemplo, `R3_DiaFixo["AMI"]`).

Fontes (documentos internos, não incluídos no repositório):

- **[E]**: email do secretariado com as regras de marcação de avaliações da L.EIC.
- **[N]**: documento "Regras e prioridades marcação de exames": notas do grupo do
  projeto integrador (resumo do regulamento, informação do secretariado e o código
  CPLEX dessa altura). Não é um documento oficial. Texto em `fontes/regras.txt`.
- **[P]**: folha oficial do secretariado "Pontos de Avaliação 1ºS 2025-26"
  (separador "Instruções de Preenchimento" e nota do separador das avaliações).
  É a versão oficial das regras de [E]. Texto em `fontes/instrucoes-2025-26.txt`.
- **[R]**: notas das reuniões com o orientador (fevereiro a julho de 2026).
  Excertos em `fontes/notas-reunioes.txt`.

## Regras no modelo

| Id | Regra | Tipo | Peso | Fonte | Decisões |
|---|---|---|---|---|---|
| `R1_UmExame` | Cada UC com exame final tem exatamente um exame na época. | hard | | implícita | |
| `R2_Disponivel` | Só há exames nos dias e turnos em que o ano da UC está disponível. | hard | | [N] [P] | I6 |
| `R3_DiaFixo` | Uma UC com dia fixo tem o exame nesse dia. | hard | | [N] | |
| `R4_AnosSeguidos` | Não pode haver exames de anos seguidos no mesmo dia. | hard | | [E] [N] [P] | I1, I5 |
| `S1_DiaSeguido` | Evitar exames do mesmo ano ou de anos seguidos em dias seguidos. | soft | 7 | [N] ("mancha de estudo") | I3, I9 |
| `S2_Ordem` | A UC avaliada há mais tempo deve ter o exame antes. | soft | 3 | [N] | I2, I8, I10 |
| `S3_Espacamento` | Maximizar, em cada ano, a menor distância entre dois exames. | soft | −20 | [N] ("maximizar a distância") | I8 |
| `S4_DescansoCurto` | Evitar um exame à tarde seguido de outro na manhã seguinte (mesmo grupo de anos). | soft | 5 | [N] ("descanso") | I3, I7, I9 |
| `S5_TurnoUnico` | Evitar mais de um exame no mesmo turno. | soft | 10 | [N] [P] ("preferência para turno único") | I4 |

O objetivo minimiza `Σ peso × penalização` das regras soft. O S3 é uma
recompensa e entra com sinal negativo. Os pesos estão em `PESOS`
(`instancia.py`) e chegam ao modelo pelo `.dat`.

Um **grupo** é um par de anos seguidos `{a, a+1}`: com 3 anos, os grupos são
`{1, 2}` e `{2, 3}`. Se o curso só tiver um ano, o grupo é esse ano.

## Decisões de interpretação

São escolhas que o texto das fontes não resolve. Estão escritas aqui para se
poderem discutir e mudar.

- **I1.** A R4 também proíbe dois exames do **mesmo** ano no mesmo dia. O texto
  só fala de anos seguidos, por isso esta regra é mais forte do que a fonte. O
  texto oficial [P] também só fala de "anos curriculares seguidos", e o [N]
  explica "(Ou seja, 1 e 2 ano, 2 e 3 ano)": as fontes apontam para a leitura a.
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
  numa sala de computadores, por isso a leitura é ambígua. As instruções oficiais
  [P] usam "turno" nesse sentido: os testes nas 4 salas de PCs grandes "serão
  divididos em dois turnos", e as vigilâncias cruzadas servem para os fazer "num
  único turno". As fontes apontam para a leitura b, que o modelo ainda não tem
  (precisa do tipo de sala de cada prova).
- **I5.** O ano curricular serve de substituto para a "sobreposição de
  inscritos" [E] [N]. Os alunos com UCs de outros anos (em atraso) não são
  considerados. A folha oficial [P] tem um separador "Sobreposições" com os
  inscritos em comum, e o orientador [R] propôs pesar os conflitos pelo número de
  estudantes em comum: os dados para a leitura b existem.
- **I6.** O 1.º ano não tem exames nos primeiros 5 dias úteis. Estava no gerador
  antigo e no `FinalV3.dat`. Aplica-se por omissão quando o Excel não tem a folha
  `indisponibilidade`. A razão está na folha oficial [P]: em 2025/26 a primeira
  semana da época era a "Semana 14 (aulas apenas para o 1.º ano)"; para o 2.º e o
  3.º ano era de "finalização e lançamento das classificações de avaliação
  distribuída". Depende, por isso, do calendário de cada ano. Nos dados do grupo
  de 2025/26 o 2.º ano também estava bloqueado nessa semana, e o orientador [R]
  pediu para confirmar isso com o secretariado.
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
junto de cada violação. Os textos das fontes estão em `fontes/` (fora do git).

- `R1_UmExame`: implícita (não há texto; cada UC com exame tem um exame).
- `R2_Disponivel`: "Semana 14 (aulas apenas para o 1.º ano)" [P]; "Uma UC só pode ser colocada num dia se esse dia estiver autorizado para o ano dela" [N]
- `R3_DiaFixo`: "Ucs com dias fixos" [N]
- `R4_AnosSeguidos`: "Não serão marcados testes de UCs de anos curriculares seguidos no mesmo dia." [P]; "Não marcar testes de anos seguidos no mesmo dia." [E]
- `S1_DiaSeguido`: "Inconsistência de Mancha de Estudo" [N]; "Minimizar nº de exames em dias consecutivos" [R]
- `S2_Ordem`: "Se uma UC tiver avaliação contínua mais tarde, talvez o exame dela também deva ocorrer mais tarde." [N]
- `S3_Espacamento`: "Maximizar a distância, máximo de “descanso” possível" [N]
- `S4_DescansoCurto`: "pouco descanso entre provas (pelo menos 24 horas)" [N]
- `S5_TurnoUnico`: "PREFERÊNCIA PARA TURNO ÚNICO." [N]; "permitir a realização de testes em salas de PCs num único turno" [P] (ver I4)

## Regras das fontes que o modelo ainda não tem

| Regra | Fonte | Nota |
|---|---|---|
| Períodos por ano (1.º: tardes; 2.º: segundas e sextas de manhã; 3.º: segunda a quinta à tarde) | [E] [P] | Já se pode exprimir com a folha `indisponibilidade`. O título em [P] é "Períodos de Marcação de Avaliações Fora da Aula": falta confirmar se se aplica à época de exames. |
| 1.º ano à quarta-feira: só provas em papel, num turno único, das 14h30 às 17h00 | [P] | Em [N]: "à quarta-feira só até às 17h, por causa de Competências Transversais". A divisão manhã/tarde não tem detalhe suficiente. |
| Duração máxima: minitestes 120 min; exames 180 min (peso 100%) ou 150 min (peso ≤ 75%); 2 h se não for indicada | [P] | O modelo não tem durações. |
| Salas de computadores: 4 salas grandes (cerca de 220 lugares); sem vigilâncias cruzadas, os testes fazem-se em 2 turnos com 30 min de intervalo (1 h nos exames finais) | [P] | O modelo não tem salas. Ligado à I4. |
| Salas com ≥ 70 lugares; salas grandes; vigilantes | [N] [P] | Fora do âmbito mínimo [R]. |
| O regente indica o dia pretendido e duas alternativas (uma anterior e uma posterior), e os dias em que está indisponível | [P] [N] | Só existe "dia fixo" (R3). |
| Recurso pelo menos 14 dias de calendário depois da época normal | [R] | As duas épocas não estão ligadas. Em [N]: "Época de recurso com folga". |
| Nº mínimo de dias desde a avaliação anterior da UC (14 por omissão, nas duas épocas) | [R] | Na folha "Dados" do grupo está a 0. |
| Penalizar ligeiramente o 1.º e o 3.º ano no mesmo dia (ou usar os estudantes em comum) | [R] | Soft. Ligado à I5. |
| Pode haver exames ao fim de semana | [R] | O calendário só tem dias úteis. O SIGARRA de 2026/27 tem um mini-teste a um sábado. |
| Alunos com UCs de vários anos | [E] [N] [P] | Ver I5: separador "Sobreposições" de [P]. |
