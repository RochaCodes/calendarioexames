// ======================================================
//   FinalV3 - Variante Windows (escrita Excel nativa)
//   Usa SheetConnection do OPL para escrever directamente
//   na folha "resultado_exames" de Dados.xlsx.
//   Requer o driver Excel (Microsoft ACE/Jet) - apenas Windows.
// ======================================================

// ======================================================
// 					DADOS
// ======================================================
{string} UCs = ...;
{int} Dias = ...;
range Turnos = 1..2; // 1: Manhã, 2: Tarde
int Anos = ...;
int Ano[UCs] = ...;
int ExameFinal[UCs] = ...;
int DiaAtribuido[UCs] = ...;
int UltimaAval[UCs] = ...;
int PodeTerExame[1..Anos][Dias]=...;

// ======================================================
//        LIGAÇÃO AO EXCEL (Windows nativo)
// ======================================================
tuple TResultado {
    string UC;
    int Dia;
    int Turno;
}

// Conjunto preenchido no execute e escrito no Excel via excel_win.dat
{TResultado} Resultados;

// ======================================================
// 				VARIÁVEIS DE DECISÃO
// ======================================================
dvar boolean X[UCs][Dias][Turnos];
dvar boolean PenalizaDiaSeguinte[1..Anos][Dias];
dvar int+    PenalizaTurno[Dias][Turnos];
dvar int+    DistanciaPrecedencia[UCs][UCs];
dvar int+    PenalizaDescansoCurto[1..Anos][Dias];
dvar int     MinDistAno[1..Anos] in 0..card(Dias)-1; // limitada: um ano com <2 exames deixava o modelo ilimitado

// ======================================================
// 						   PESOS
// ======================================================
int PesoTurno       = 10;
int PesoDiaSeguido  = 7;
int PesoPrecedencia = 3;
int PesoDescanso    = 5;
int PesoDistMin     = 20;

float P_Turno       = 0.25;
float P_DiaSeguido  = 0.20;
float P_Precedencia = 0.10;
float P_Descanso    = 0.15;
float P_DistMin     = 0.30;

// ======================================================
//        SOMATÓRIOS AUXILIARES DA FUNÇÃO OBJETIVO
// ======================================================
dexpr int SumTurno =
    sum(d in Dias, t in Turnos)
        PenalizaTurno[d][t];

dexpr int SumDiaSeguido =
    sum(a in 1..Anos, d in Dias)
        PenalizaDiaSeguinte[a][d];

dexpr int SumPrecedencia =
    sum(u1, u2 in UCs)
        DistanciaPrecedencia[u1][u2];

dexpr int SumDescanso =
    sum(a in 1..Anos,
        d in Dias : ord(Dias,d) < card(Dias))
        PenalizaDescansoCurto[a][d];

dexpr int DiaExame[u in UCs] =
    sum(d in Dias, t in Turnos)
        ord(Dias,d) * X[u][d][t];

// ======================================================
//        				NORMALIZAÇÃO
// ======================================================
int MaxTurno       = card(Dias) * card(Turnos) * card(UCs);
int MaxDiaSeguido  = (Anos - 1) * card(Dias);
int MaxPrecedencia = card(UCs) * card(UCs) * card(Dias);
int MaxDescanso    = (Anos - 1) * (card(Dias) - 1);
int MaxDistMinAno  = card(Dias) - 1;
int MaxDistTotal   = Anos * MaxDistMinAno;

// ======================================================
// 				FUNÇÃO OBJETIVO
// ======================================================
minimize
      PesoTurno       * SumTurno
    + PesoDiaSeguido  * SumDiaSeguido
    + PesoPrecedencia * SumPrecedencia
    + PesoDescanso    * SumDescanso
    - PesoDistMin     * sum(a in 1..Anos) MinDistAno[a];

// ======================================================
// 					RESTRIÇÕES
// ======================================================
subject to {

    forall(u in UCs) {
        sum(d in Dias, t in Turnos)
            X[u][d][t] == (ExameFinal[u] == 1 ? 1 : 0);
    }

    forall(u in UCs, d in Dias) {
	    sum(t in Turnos)
	        X[u][d][t] <= PodeTerExame[Ano[u]][d];
	}

    forall(u in UCs : ExameFinal[u] == 1
    	&& DiaAtribuido[u] != 0) {
        sum(t in Turnos) X[u][DiaAtribuido[u]][t] == 1;
    }

    forall(d in Dias, a in 1..Anos-1){
        sum(u in UCs, t in Turnos :
            Ano[u] == a || Ano[u] == a+1)
            X[u][d][t] <= 1;
    }

    forall(a in 1..Anos-1){
        forall(d1, d2 in Dias :
            ord(Dias,d2) == ord(Dias,d1)+1
            && (PodeTerExame[a][d1] == 1 && PodeTerExame[a][d2] == 1))
            sum(u in UCs, t in Turnos : Ano[u] == a || Ano[u] == a+1)
                (X[u][d1][t] + X[u][d2][t]) <= 1 + PenalizaDiaSeguinte[a][d1];
    }

    forall(u1, u2 in UCs :
       u1 != u2 &&
       ExameFinal[u1] == 1 && ExameFinal[u2] == 1 &&
       Ano[u1] == Ano[u2] &&
       UltimaAval[u1] > UltimaAval[u2] &&
       DiaAtribuido[u1] == 0 && DiaAtribuido[u2] == 0) {
	    (sum(d in Dias, t in Turnos) ord(Dias, d) * X[u2][d][t])
	    -
	    (sum(d in Dias, t in Turnos) ord(Dias, d) * X[u1][d][t])
	    +1
	    <= DistanciaPrecedencia[u1][u2];
	}

    forall(d in Dias, t in Turnos){
        PenalizaTurno[d][t] >=
        	maxl(0, sum(u in UCs) X[u][d][t] - 1);
	}

    forall(a in 1..Anos-1){
        forall(i in 0..card(Dias)-2 :
            PodeTerExame[a][item(Dias, i+1)] == 1 || PodeTerExame[a+1][item(Dias, i+1)] == 1){
            sum(u in UCs : Ano[u] == a || Ano[u] == a+1) X[u][item(Dias, i)][2]
            +
            sum(u in UCs : Ano[u] == a || Ano[u] == a+1) X[u][item(Dias, i+1)][1]
            - 1 <= PenalizaDescansoCurto[a][item(Dias, i)];
        }
    }

    forall(a in 1..Anos, u1, u2 in UCs :
           u1 < u2 &&
           Ano[u1] == a && Ano[u2] == a &&
           ExameFinal[u1] == 1 &&  ExameFinal[u2] == 1)
    {
            MinDistAno[a] <= abs(DiaExame[u1] - DiaExame[u2]);
    }
}

// ======================================================
//      POPULAR Resultados + IMPRIMIR RELATÓRIO
// ======================================================
execute {
    // Preencher o TupleSet que será escrito no Excel
    for(var d in Dias) {
        for(var t in Turnos) {
            for(var u in UCs) {
                if(X[u][d][t] > 0.5) {
                    Resultados.add(u, d, t);
                }
            }
        }
    }

    writeln("================================================================================================================================================");
    writeln("                MAPA DE EXAMES - FORMATO CALENDÁRIO");
    writeln("================================================================================================================================================");

    write("ANO/DIA\t");
    for(var d in Dias) {
        var resto = ((d-1) % 7) + 1;
        var diaSemana = (resto==1)?"Seg":(resto==2)?"Ter":(resto==3)?"Qua":(resto==4)?"Qui":(resto==5)?"Sex":(resto==6)?"Sáb":"Dom";
        write(d + "(" + diaSemana + ")\t");
    }
    writeln();
    writeln("------------------------------------------------------------------------");

    for(var a = 1; a <= Anos; a++) {
        write(a + "º Ano\t");
        for(var d in Dias) {
            var encontrou = 0;
            for(var u in UCs) {
                for(var t in Turnos) {
                    if(X[u][d][t] > 0.5 && Ano[u] == a) {
                        var turnoStr = (t == 1) ? "(M)" : "(T)";
                        write(u + turnoStr + "\t");
                        encontrou = 1;
                    }
                }
            }
            if(encontrou == 0) write("-\t"+"\t");
        }
        writeln();
    }
    writeln("================================================================================================================================================");

    var somaIntervalos = 0;
    for(var a = 1; a <= Anos; a++) {
    	somaIntervalos += MinDistAno[a];
    }

    var E_turno       = 1.0 - (SumTurno / MaxTurno);
    var E_diaSeguido  = 1.0 - (SumDiaSeguido / MaxDiaSeguido);
    var E_precedencia = 1.0 - (SumPrecedencia / MaxPrecedencia);
    var E_descanso    = 1.0 - (SumDescanso / MaxDescanso);
    var E_intervalo   = (somaIntervalos / MaxDistTotal);

    writeln("------------------------------------------------------------------------------------------------------------------------------------------------");
    writeln("COMPONENTES DA FUNÇÃO OBJETIVO");
    writeln("------------------------------------------------------------------------------------------------------------------------------------------------");
    writeln("SumTurno          = ", SumTurno);
    writeln("SumDiaSeguido     = ", SumDiaSeguido);
    writeln("SumPrecedencia    = ", SumPrecedencia);
    writeln("SumDescanso       = ", SumDescanso);
    writeln("------------------------------------------------------------------------------------------------------------------------------------------------");
    for(var a = 1; a <= Anos; a++) {
        writeln("Menor intervalo no ", a, "º Ano = ", MinDistAno[a], " dias.");
    };
    writeln("------------------------------------------------------------------------------------------------------------------------------------------------");
    writeln("Eficiência de Turnos:      ", E_turno);
    writeln("Eficiência de Dias Seguidos:", E_diaSeguido);
    writeln("Eficiência de Precedência: ", E_precedencia);
    writeln("Eficiência de Descanso:    ", E_descanso);
    writeln("Eficiência de Espaçamento: ", E_intervalo);
    writeln("------------------------------------------------------------------------------------------------------------------------------------------------");

    var score =
    	(P_Turno * E_turno) +
    	(P_DiaSeguido * E_diaSeguido) +
    	(P_Precedencia * E_precedencia) +
    	(P_Descanso * E_descanso) +
    	(P_DistMin * E_intervalo);

    writeln("SCORE FINAL DE QUALIDADE DO CALENDÁRIO = ", score * 100, "%");
    writeln("================================================================================================================================================");

    // Escrita do resultado em CSV (convertido para Excel pelo run_win.bat)
    var fout = new IloOplOutputFile("resultado.csv");
    fout.writeln("UC;Dia;Turno");
    for(var d in Dias) {
        for(var t in Turnos) {
            for(var u in UCs) {
                if(X[u][d][t] > 0.5) {
                    fout.writeln(u + ";" + d + ";" + t);
                }
            }
        }
    }
    fout.close();
    writeln(Resultados.size, " linhas escritas em resultado.csv");
}
