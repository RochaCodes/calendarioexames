// =====================================================================
//  Calendário de exames: modelo único
//
//  Cada restrição tem o nome da regra que implementa (R* = hard,
//  S* = soft). O significado de cada regra, a fonte e as decisões de
//  interpretação estão em docs/regras.md.
//
//  Os dados vêm de run_cplex.py (gerados a partir do Excel) ou de um
//  .dat escrito à mão, como dados/exemplo.dat. O modelo não faz contas
//  com datas: o calendário (que dias existem, quais contam como
//  seguidos, a que distância estão) chega pronto nos dados.
// =====================================================================

// ------------------------------- Dados -------------------------------
{string} UCs = ...;
int Anos = ...;
int Ano[UCs] = ...;
int ExameFinal[UCs] = ...;           // 1 = a UC tem exame nesta época
int DiaAtribuido[UCs] = ...;         // dia fixo (elemento de Dias); 0 = sem dia fixo
int DiasDesdeUltimaAval[UCs] = ...;  // dias entre a última avaliação e o início da época;
                                     // -1 = sem avaliação registada ou sem exame (fica fora de S2)

{int} Dias = ...;                    // dias úteis da época: 1, 2, ..., N
int DiaCalendario[Dias] = ...;       // posição de cada dia para as distâncias (S2, S3): dias de calendário
                                     // desde o 1.º dia (0, 1, 2, 3, 4, 7, ...) ou dias úteis (decisão I8)
range Turnos = 1..2;                 // 1 = manhã, 2 = tarde
int Disponivel[1..Anos][Dias][Turnos] = ...;

tuple ParDias { int d1; int d2; }
{ParDias} Consecutivos = ...;        // pares de dias que contam como "dias seguidos"

// Pesos das regras soft (a prioridade de cada uma)
int PesoTurnoUnico  = ...;
int PesoDiaSeguido  = ...;
int PesoOrdem       = ...;
int PesoDescanso    = ...;
int PesoEspacamento = ...;

// Leituras das decisões de interpretação (docs/ambiguidades.json)
int R4MesmoAno = ...;    // I1: 1 = a R4 também proíbe dois exames do mesmo ano no mesmo dia; 0 = só anos seguidos
int SentidoOrdem = ...;  // I2: 1 = a UC avaliada há mais tempo vai primeiro; -1 = o contrário
int S1S4Somam = ...;     // I7: 1 = tarde seguida da manhã seguinte conta na S1 e na S4; 0 = só na S4
int S1S4PorGrupo = ...;  // I9: 1 = S1 e S4 contam por grupo de anos {a, a+1}; 0 = por par de anos
// A I8 (distâncias em dias úteis) chega em DiaCalendario e a I10 em DiasDesdeUltimaAval.

// -------------------------- Conjuntos derivados ----------------------
{string} ComExame = {u | u in UCs : ExameFinal[u] == 1};

// Grupos de anos que não podem ter exames no mesmo dia: {a, a+1}.
// Com um só ano, o grupo é esse ano.
int NumGrupos = maxl(Anos - 1, 1);
{string} Grupo[g in 1..NumGrupos] = {u | u in ComExame : Ano[u] == g || Ano[u] == g + 1};
{int} AnosDoGrupo[g in 1..NumGrupos] = {a | a in 1..Anos : a == g || a == g + 1};

// Unidades de contagem da S1 e da S4 (decisão I9). <k, a1, a2>: um exame do ano a1
// num dia e um do ano a2 no dia seguinte contam na unidade k (no máximo uma vez por
// unidade e par de dias). Por grupo, k = g e um ano do meio está em dois grupos; por
// par de anos, k identifica o par {a1, a2} com |a1 - a2| <= 1.
tuple Contagem { int k; int a1; int a2; }
{Contagem} Unidades =
      {<g, a1, a2> | g in 1..NumGrupos, a1 in AnosDoGrupo[g], a2 in AnosDoGrupo[g] : S1S4PorGrupo == 1}
  union {<NumGrupos + Anos * (minl(a1, a2) - 1) + maxl(a1, a2), a1, a2> | a1 in 1..Anos, a2 in 1..Anos :
         S1S4PorGrupo == 0 && abs(a1 - a2) <= 1};
{int} K = {u.k | u in Unidades};

tuple ParUC { string u1; string u2; }
{ParUC} MesmoAno = {<u1, u2> | ordered u1, u2 in ComExame : Ano[u1] == Ano[u2]};

// <u1, u2> = o exame de u1 deve vir antes do de u2. Com SentidoOrdem = 1, u1 foi
// avaliada há mais tempo; com -1, u1 foi avaliada mais recentemente (decisão I2).
{ParUC} Ordem = {<u1, u2> | u1, u2 in ComExame :
                   Ano[u1] == Ano[u2]
                   && DiaAtribuido[u1] == 0 && DiaAtribuido[u2] == 0
                   && DiasDesdeUltimaAval[u1] >= 0 && DiasDesdeUltimaAval[u2] >= 0
                   && SentidoOrdem * DiasDesdeUltimaAval[u1] > SentidoOrdem * DiasDesdeUltimaAval[u2]};

{int} AnosComPares = {Ano[p.u1] | p in MesmoAno};
int Horizonte = (max(d in Dias) DiaCalendario[d]) - (min(d in Dias) DiaCalendario[d]);

// Pasta dos ficheiros de saída. Vazia = ao lado deste .mod (é o que o OPL
// faz com caminhos relativos). O run_cplex.py passa -D PastaSaida=<pasta>/.
string PastaSaida = "";

// ------------------------ Variáveis de decisão -----------------------
dvar boolean X[ComExame][Dias][Turnos];
dexpr int DiaExame[u in ComExame] = sum(d in Dias, t in Turnos) DiaCalendario[d] * X[u][d][t];

dvar boolean AnoNoDia[1..Anos][Dias];            // o ano tem algum exame nesse dia
dvar boolean AnoNoTurno[1..Anos][Dias][Turnos];  // o ano tem algum exame nesse turno
dvar boolean DiaSeguido[K][Consecutivos];
dvar boolean DescansoCurto[K][Consecutivos];
dvar int+    AtrasoOrdem[Ordem];
dvar int+    ExcessoTurno[Dias][Turnos];
dvar int     MinDist[AnosComPares] in 0..Horizonte;

dexpr int TotalDiaSeguido   = sum(k in K, c in Consecutivos) DiaSeguido[k][c];
dexpr int TotalOrdem        = sum(p in Ordem) AtrasoOrdem[p];
dexpr int TotalEspacamento  = sum(a in AnosComPares) MinDist[a];
dexpr int TotalDescanso     = sum(k in K, c in Consecutivos) DescansoCurto[k][c];
dexpr int TotalTurnoUnico   = sum(d in Dias, t in Turnos) ExcessoTurno[d][t];

minimize
      PesoDiaSeguido  * TotalDiaSeguido
    + PesoOrdem       * TotalOrdem
    - PesoEspacamento * TotalEspacamento
    + PesoDescanso    * TotalDescanso
    + PesoTurnoUnico  * TotalTurnoUnico;

// ----------------------------- Restrições ----------------------------
subject to {

    // R1: cada UC com exame final tem exatamente um exame na época.
    forall(u in ComExame)
        R1_UmExame: sum(d in Dias, t in Turnos) X[u][d][t] == 1;

    // R2: só há exame num turno em que o ano da UC está disponível.
    forall(u in ComExame, d in Dias, t in Turnos)
        R2_Disponivel: X[u][d][t] <= Disponivel[Ano[u]][d][t];

    // R3: as UCs com dia fixo têm o exame nesse dia.
    forall(u in ComExame : DiaAtribuido[u] != 0)
        R3_DiaFixo: sum(t in Turnos) X[u][DiaAtribuido[u]][t] == 1;

    // R4: não há exames de anos seguidos no mesmo dia. Com R4MesmoAno = 1
    // (decisão I1), também não há dois exames do mesmo ano no mesmo dia.
    forall(u in ComExame, d in Dias, t in Turnos)
        R4_AnosSeguidos_Liga: X[u][d][t] <= AnoNoDia[Ano[u]][d];
    forall(a in 1..Anos - 1, d in Dias)
        R4_AnosSeguidos: AnoNoDia[a][d] + AnoNoDia[a + 1][d] <= 1;
    forall(a in 1..Anos, d in Dias : R4MesmoAno == 1)
        R4_AnosSeguidos_MesmoAno: sum(u in ComExame : Ano[u] == a, t in Turnos) X[u][d][t] <= 1;

    // S1: penaliza exames da mesma unidade em dias seguidos (uma vez por unidade e par
    // de dias). Usa os indicadores por ano, porque com a I1 à letra pode haver dois
    // exames do mesmo grupo no mesmo dia.
    forall(u in ComExame, d in Dias, t in Turnos)
        S4_DescansoCurto_Liga: X[u][d][t] <= AnoNoTurno[Ano[u]][d][t];
    forall(u in Unidades, c in Consecutivos : S1S4Somam == 1)
        S1_DiaSeguido: AnoNoDia[u.a1][c.d1] + AnoNoDia[u.a2][c.d2] <= 1 + DiaSeguido[u.k][c];
    // Com S1S4Somam = 0 (decisão I7), uma tarde seguida da manhã seguinte conta só na S4.
    // Os outros pares contam na S1: manhã num dia e qualquer turno no seguinte, ou
    // qualquer turno num dia e tarde no seguinte.
    forall(u in Unidades, c in Consecutivos : S1S4Somam == 0)
        S1_DiaSeguido_Manha: AnoNoTurno[u.a1][c.d1][1] + AnoNoDia[u.a2][c.d2] <= 1 + DiaSeguido[u.k][c];
    forall(u in Unidades, c in Consecutivos : S1S4Somam == 0)
        S1_DiaSeguido_Tarde: AnoNoDia[u.a1][c.d1] + AnoNoTurno[u.a2][c.d2][2] <= 1 + DiaSeguido[u.k][c];

    // S2: a UC avaliada há mais tempo deve ter o exame antes.
    // A penalização é o atraso, em dias de calendário, mais 1.
    forall(p in Ordem)
        S2_Ordem: DiaExame[p.u1] - DiaExame[p.u2] + 1 <= AtrasoOrdem[p];

    // S3: maximiza, em cada ano, a menor distância entre dois exames.
    forall(p in MesmoAno)
        S3_Espacamento: MinDist[Ano[p.u1]] <= abs(DiaExame[p.u1] - DiaExame[p.u2]);

    // S4: penaliza tarde seguida de manhã no dia seguinte, na mesma unidade.
    // Com S1S4Somam = 1 acumula com a S1: o mesmo par também conta como dias seguidos.
    forall(u in Unidades, c in Consecutivos)
        S4_DescansoCurto: AnoNoTurno[u.a1][c.d1][2] + AnoNoTurno[u.a2][c.d2][1] <= 1 + DescansoCurto[u.k][c];

    // S5: penaliza mais de um exame no mesmo turno (qualquer ano).
    forall(d in Dias, t in Turnos)
        S5_TurnoUnico: sum(u in ComExame) X[u][d][t] - 1 <= ExcessoTurno[d][t];
}

// ------------------------------- Saída -------------------------------
// resultado.csv: o calendário (índices de Dias e Turnos).
// totais.csv: o valor de cada regra soft, para comparar com o checker.
execute {
    var f = new IloOplOutputFile(PastaSaida + "resultado.csv");
    f.writeln("UC;Dia;Turno");
    for (var u in ComExame)
        for (var d in Dias)
            for (var t in Turnos)
                if (X[u][d][t] > 0.5)
                    f.writeln(u + ";" + d + ";" + t);
    f.close();

    var g = new IloOplOutputFile(PastaSaida + "totais.csv");
    g.writeln("Regra;Valor");
    g.writeln("S1_DiaSeguido;" + TotalDiaSeguido);
    g.writeln("S2_Ordem;" + TotalOrdem);
    g.writeln("S3_Espacamento;" + TotalEspacamento);
    g.writeln("S4_DescansoCurto;" + TotalDescanso);
    g.writeln("S5_TurnoUnico;" + TotalTurnoUnico);
    g.writeln("Objetivo;" + cplex.getObjValue());
    g.close();

    writeln("Exames marcados: ", ComExame.size, "   objetivo = ", cplex.getObjValue());
    writeln("S1 dias seguidos = ", TotalDiaSeguido, "   S2 ordem = ", TotalOrdem,
            "   S3 espaçamento = ", TotalEspacamento, "   S4 descanso curto = ", TotalDescanso,
            "   S5 turno único = ", TotalTurnoUnico);
}
