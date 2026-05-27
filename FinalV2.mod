// ======================================================
//                		  DADOS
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
//                VARIÁVEIS DE DECISÃO
// ======================================================

// Variável principal
dvar boolean X[UCs][Dias][Turnos];

// Variáveis auxiliares das penalizações
dvar boolean PenalizaDiaSeguinte[1..Anos][Dias]; //Mesmo ano
dvar int+    PenalizaTurno[Dias][Turnos]; //Exames no mesmo turno
dvar int+    DistanciaPrecedencia[UCs][UCs]; //Ordem
dvar int+    PenalizaDescansoCurto[1..Anos][Dias]; //<24h
dvar int+    MinDistAno[1..Anos]; //Menor intervalo de dias entre exames do mesmo ano

// ======================================================
//                     PESOS
// ======================================================

float PesoTurno       = 10.0;  
float PesoDiaSeguido  = 7.0;   
float PesoPrecedencia = 3.0;  
float PesoDescanso    = 5.0;
float PesoDistMin 	  = 20.0; 

// ======================================================
//        SOMATÓRIOS AUXILIARES DA FUNÇÃO OBJETIVO
// ======================================================
//dexpr -> expressão derivada (mais eficiente)
//dvar -> variável de decisão real

// Conflitos de turno
dexpr int SumTurno =
    sum(d in Dias, t in Turnos)
        PenalizaTurno[d][t];

// Dias seguidos
dexpr int SumDiaSeguido =
    sum(a in 1..Anos, d in Dias)
        PenalizaDiaSeguinte[a][d];

// Precedência
dexpr int SumPrecedencia =
    sum(u1, u2 in UCs)
        DistanciaPrecedencia[u1][u2];

// Descanso curto
dexpr int SumDescanso =
    sum(a in 1..Anos,
        d in Dias : ord(Dias,d) < card(Dias))
        PenalizaDescansoCurto[a][d];

//Dia ordinal(1,2,3) do exame (Mapeamento de datas)
dexpr int DiaExame[u in UCs] =
    sum(d in Dias, t in Turnos)
        ord(Dias,d) * X[u][d][t];

// ======================================================
//                  FUNÇÃO OBJETIVO
// ======================================================

minimize
      PesoTurno       * SumTurno
    + PesoDiaSeguido  * SumDiaSeguido
    + PesoPrecedencia * SumPrecedencia
    + PesoDescanso    * SumDescanso
    - PesoDistMin     * sum(a in 1..Anos) MinDistAno[a]; //Maximiza a distância mínima


// ======================================================
//                    RESTRIÇÕES
// ======================================================

subject to {

    // --------------------------------------------------
    // 1. HARD: Alocação Obrigatória
    // --------------------------------------------------
    
    forall(u in UCs) { 
        sum(d in Dias, t in Turnos)
            X[u][d][t] == (ExameFinal[u] == 1 ? 1 : 0);
    }


    // --------------------------------------------------
    // 2. HARD: Restrição de Datas 
    // --------------------------------------------------
    
    forall(u in UCs, d in Dias) { //(u,d)
	    sum(t in Turnos)
	        X[u][d][t] <= PodeTerExame[Ano[u]][d];
	}


    // --------------------------------------------------
    // 3. HARD: Dia Fixo Obrigatório
    // --------------------------------------------------
    
    forall(u in UCs : ExameFinal[u] == 1 
    	&& DiaAtribuido[u] != 0) {
        sum(t in Turnos) X[u][DiaAtribuido[u]][t] == 1;
    }


    // --------------------------------------------------
    // 4. HARD: Conflito no Mesmo Dia
    // --------------------------------------------------
    
    forall(d in Dias, a in 1..Anos-1){ //(d,a)
        sum(u in UCs, t in Turnos :
            Ano[u] == a || Ano[u] == a+1)
            X[u][d][t] <= 1;
      }        


    // --------------------------------------------------
    // 5. SOFT: Conflito de Dia Seguinte (Anos Consecutivos)
    // --------------------------------------------------
    
    forall(a in 1..Anos-1){
        forall(d1, d2 in Dias :
            ord(Dias,d2) == ord(Dias,d1)+1
            && (PodeTerExame[a][d1] == 1 && PodeTerExame[a][d2] == 1))
            sum(u in UCs, t in Turnos : Ano[u] == a || Ano[u] == a+1)
                (X[u][d1][t] + X[u][d2][t]) <= 1 + PenalizaDiaSeguinte[a][d1];
    }

    // --------------------------------------------------
    // 6. SOFT: Métrica de Precedência
    // --------------------------------------------------
    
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

    // --------------------------------------------------
    // 7. SOFT: Conflito de Turno
    // --------------------------------------------------
    
    forall(d in Dias, t in Turnos){
        PenalizaTurno[d][t] >= 
        	maxl(0, sum(u in UCs) X[u][d][t] - 1);
	}	

    // --------------------------------------------------
    // 8. SOFT: Janela de Descanso
    // --------------------------------------------------
    
    forall(a in 1..Anos-1){
        forall(i in 0..card(Dias)-2 : 
            PodeTerExame[a][item(Dias, i+1)] == 1 || PodeTerExame[a+1][item(Dias, i+1)] == 1){
            sum(u in UCs : Ano[u] == a || Ano[u] == a+1) X[u][item(Dias, i)][2] 
            +
            sum(u in UCs : Ano[u] == a || Ano[u] == a+1) X[u][item(Dias, i+1)][1] 
            - 1 <= PenalizaDescansoCurto[a][item(Dias, i)];
        } 
    }
    	   
    // --------------------------------------------------
    // 9. SOFT: Linearização do Intervalo Mínimo 
    // --------------------------------------------------
    forall(a in 1..Anos, u1, u2 in UCs :
           u1 < u2 && //Compara uma única vez o par 
           Ano[u1] == a && Ano[u2] == a &&
           ExameFinal[u1] == 1 &&  ExameFinal[u2] == 1)    
    {
            MinDistAno[a] <= abs(DiaExame[u1] - DiaExame[u2]);
    }
}

execute {

    writeln("================================================================================================================================================");
    writeln("                 MAPA DE EXAMES - FORMATO CALENDÁRIO");
    writeln("================================================================================================================================================");


    // ==================================================
    // Cabeçalho dos dias
    // ==================================================

    write("ANO/DIA\t");

    for(var d in Dias) {
        var resto = ((d-1) % 7) + 1; 
        var diaSemana = "";
        if(resto == 1)      diaSemana = "Seg";
        else if(resto == 2) diaSemana = "Ter";
        else if(resto == 3) diaSemana = "Qua";
        else if(resto == 4) diaSemana = "Qui";
        else if(resto == 5) diaSemana = "Sex";
        else if(resto == 6) diaSemana = "Sáb";
        else                diaSemana = "Dom";
        
        write(d + "(" + diaSemana + ")\t");
    }
    writeln();
    writeln("------------------------------------------------------------------------");
    // ==================================================
    // Linhas por ano
    // ==================================================
    for(var a = 1; a <= Anos; a++) {
        write(a + "º Ano\t");
        for(var d in Dias) {
            var encontrou = 0;
            for(var u in UCs) {
                for(var t in Turnos) {
                    if(X[u][d][t] > 0.5 &&
                       Ano[u] == a) {
                        var turnoStr =
                            (t == 1) ? "(M)" : "(T)";
                        write(u + turnoStr + "\t");
                        encontrou = 1;
                    }
                }
            }
            if(encontrou == 0)
                write("-\t"+"\t");
        }
        writeln();
    }
    writeln("================================================================================================================================================");

    // ==================================================
    // Componentes da Função Objetivo
    // ==================================================

    writeln("COMPONENTES DA FUNÇÃO OBJETIVO");
    writeln("------------------------------------------------------------------------------------------------------------------------------------------------");
    writeln("SumTurno          = ", SumTurno);
    writeln("SumDiaSeguido     = ", SumDiaSeguido);
    writeln("SumPrecedencia    = ", SumPrecedencia);
    writeln("SumDescanso       = ", SumDescanso);
    writeln("------------------------------------------------------------------------------------------------------------------------------------------------");
    // Nova linha para inspecionar os dias de intervalo por ano:
    for(var a = 1; a <= Anos; a++) {
        writeln("Menor intervalo no ", a, "º Ano = ", MinDistAno[a], " dias.");
    }
    writeln("------------------------------------------------------------------------------------------------------------------------------------------------");
    writeln("PesoTurno       * SumTurno       = ", PesoTurno * SumTurno);
    writeln("PesoDiaSeguido  * SumDiaSeguido  = ",
             PesoDiaSeguido * SumDiaSeguido);
    writeln("PesoPrecedencia * SumPrecedencia = ",
             PesoPrecedencia * SumPrecedencia);
    writeln("PesoDescanso    * SumDescanso    = ",
             PesoDescanso * SumDescanso);
    writeln("------------------------------------------------------------------------------------------------------------------------------------------------");
    writeln("SCORE FINAL = ", cplex.getObjValue());
    writeln("================================================================================================================================================");
}
