{string} UCs = ...; 
{int} Dias = ...;  
range Turnos = 1..2; // 1: Manhã, 2: Tarde
int Qant_anos = ...; //Quantidade de anos
int Ano[UCs] = ...; 
int ExameFinal[UCs] = ...; 
int DiaAtribuido[UCs] = ...; 
int UltimaAval[UCs] = ...; 

// --- Variáveis de Decisão ---
dvar boolean X[UCs][Dias][Turnos]; //VARIÁVEL PRINCIPAL

// --- Variáveis auxiliares de penalizações ---
dvar boolean PenalizaDiaSeguinte[1..Qant_anos][Dias]; //Mesmo ano
dvar boolean PenalizaTurno[Dias][Turnos]; // Mesmo turno   
dvar int+    DistanciaPrecedencia[UCs][UCs]; // ordem
dvar boolean PenalizaDescansoCurto[1..Qant_anos][Dias]; //Mancha de estudos

// --- Pesos das Métricas ---
float PesoTurno       = 10.0;  
float PesoDiaSeguido  = 7.0;   
float PesoPrecedencia = 3.0;  
float PesoDescanso = 5.0;


// --- Função Objetivo (VALOR MÍNIMO)---
minimize 
  sum(d in Dias, t in Turnos) (PesoTurno * PenalizaTurno[d][t]) + //Mesmo Turno
  sum(a in 1..Qant_anos, d in Dias) (PesoDiaSeguido * PenalizaDiaSeguinte[a][d]) + //Dia Seguinte (mesmo ano ou <24h de diferença)
  sum(u1, u2 in UCs) (PesoPrecedencia * DistanciaPrecedencia[u1][u2]) + // Ordem da última avaliação
  sum(a in 1..Qant_anos, d in Dias : ord(Dias,d) < card(Dias)) (PesoDescanso * PenalizaDescansoCurto[a][d]); //Mancha de estudos
  
// --- Restrições ---
subject to {
    
    // 1. HARD: Alocação Obrigatória
    forall(u in UCs) { 
        sum(d in Dias, t in Turnos) X[u][d][t] == (ExameFinal[u] == 1 ? 1 : 0);
    }

    // 2. HARD: Restrição de Datas para o 1º Ano
    forall(u in UCs : Ano[u] == 1, d in Dias : d < 6) {
        sum(t in Turnos) X[u][d][t] == 0;
    }

    // 3. HARD: Dia Fixo Obrigatório
    forall(u in UCs : ExameFinal[u] == 1 && DiaAtribuido[u] != 0) {
        sum(t in Turnos) X[u][DiaAtribuido[u]][t] == 1;
    }
    
    // 4. HARD: Conflito no MESMO DIA (Anos seguintes e Próprio Ano)
    forall(d in Dias, a in 1..Qant_anos-1)
    	sum(u in UCs, t in Turnos : Ano[u] == a || Ano[u] == a+1) X[u][d][t] <= 1;

    // 5. SOFT: Conflito de DIA SEGUINTE (Mesmo Ano)
    forall(a in 1..Qant_anos)
	  forall(d1, d2 in Dias : ord(Dias,d2)==ord(Dias,d1)+1)
	    if (d1 != 5 && d1 != 10)
	      sum(u in UCs, t in Turnos : Ano[u] == a)
	        (X[u][d1][t] + X[u][d2][t]) 
	        <= 1 + PenalizaDiaSeguinte[a][d1];

    // 6. SOFT: Métrica de Precedência
    forall(u1, u2 in UCs : u1 != u2 && ExameFinal[u1] == 1 && ExameFinal[u2] == 1) {
        if (Ano[u1] == Ano[u2] && UltimaAval[u1] > UltimaAval[u2] && DiaAtribuido[u1] == 0 && DiaAtribuido[u2] == 0) {
            (sum(d in Dias, t in Turnos) d * X[u1][d][t]) - 
            (sum(d in Dias, t in Turnos) d * X[u2][d][t]) <= DistanciaPrecedencia[u1][u2];
        } else {
            DistanciaPrecedencia[u1][u2] == 0;
        }
    }

    // 7. SOFT: Conflito de Turno 
    // Se houver mais de 1 exame no mesmo horário, ativa PenalizaTurno
    //Soma todas as UCs marcadas para o dia d e turno t
    forall(d in Dias, t in Turnos)
    	PenalizaTurno[d][t] >= maxl(0, sum(u in UCs) X[u][d][t] - 1);
    
    // 8. SOFT: Janela de Descanso (Tarde -> Manhã seguinte, <24 horas)
    forall(a in 1..Qant_anos)
        forall(i in 1..card(Dias)-2) // Vai do primeiro dia até ao penúltimo
            sum(u in UCs : Ano[u] == a) X[u][item(Dias, i)][2] + 
            sum(u in UCs : Ano[u] == a) X[u][item(Dias, i+1)][1] - 1 <= PenalizaDescansoCurto[a][item(Dias, i)];
            
}

// --- Script de Visualização ---
execute { 
    writeln("========================================================================");
    writeln("            MAPA DE EXAMES - RELATÓRIO DE OTIMIZAÇÃO                    ");
    writeln("========================================================================");
    writeln("DIA\t\tTURNO\t\tANO\tUC");
    
    for(var d in Dias) {
        for(var t in Turnos) {
            for(var u in UCs) {
                if(X[u][d][t] > 0.5) {
                    var turnoStr = (t == 1) ? "Manhã" : "Tarde";
                    writeln(d + "\t\t" + turnoStr + "\t\t" + Ano[u] + "º\t" + u);
                }
            }
        }
    }
    
    writeln("------------------------------------------------------------------------");
    writeln("SCORE FINAL: ", cplex.getObjValue());
    writeln("========================================================================");
}
