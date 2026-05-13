{string} UCs = ...; //Set
{int} Dias = ...;  //Set
range Turnos = 1..2; // 1: Manhã, 2: Tarde
int Ano[UCs] = ...; //Array com o ano de cada UC
int ExameFinal[UCs] = ...; //Array que comfirma quais UCs tem exame final
int DiaAtribuido[UCs] = ...; //Array com uma data exclusivo para algumas UCs 
int UltimaAval[UCs] = ...; //Array com a quantidade de dias que uma UC teve sua última avaliação

//Variável de Decisão 
dvar boolean X[UCs][Dias][Turnos];

//Função Objetivo:
maximize sum(u in UCs, d in Dias, t in Turnos) X[u][d][t];

//Restrinções:
subject to {
  
  	//1º Ano apenas do dia 6 ao 15
    forall(u in UCs : Ano[u] == 1) {
        forall(d in Dias : d < 6) {
            sum(t in Turnos) X[u][d][t] == 0;
        }
    }
    
	//UCs com exame final
    forall(u in UCs) { 
        sum(d in Dias, t in Turnos) X[u][d][t] == (ExameFinal[u] == 1 ? 1 : 0);
    }
    
    //Dia Fixo para uma UC
    // : é um filtro
    forall(u in UCs : ExameFinal[u] == 1 && DiaAtribuido[u] != 0) {
        sum(t in Turnos) X[u][DiaAtribuido[u]][t] == 1;
    }
    
    //Turno único
    forall(d in Dias, t in Turnos) {
        sum(u in UCs) X[u][d][t] <= 1;
    }
    
    // Conflito no MESMO DIA (Mesmo Ano ou Anos Consecutivos)
    // Impede 1º e 1º, 1º e 2º, 2º e 2º, 2º e 3º, 3º e 3º no mesmo dia
    forall(d in Dias) {
        forall(u1, u2 in UCs : u1 != u2) {
            if (Ano[u1] == Ano[u2] || abs(Ano[u1] - Ano[u2]) == 1) {
                sum(t in Turnos) (X[u1][d][t] + X[u2][d][t]) <= 1;
            }
        }
    }
    
    //Conflito de DIA SEGUINTE (Apenas para o MESMO ANO)
    //ord retorna a posição do elemento no conjunto
    forall(a in 1..3) {
        forall(d1, d2 in Dias : ord(Dias, d2) == ord(Dias, d1) + 1) {
            sum(u in UCs, t in Turnos : Ano[u] == a) (X[u][d1][t] + X[u][d2][t]) <= 1;
        }
    }
    		
    /*// 6. Restrição de Precedência baseada na Última Avaliação
    // Lógica: Se UltimaAval[u1] > UltimaAval[u2], então Dia(u1) <= Dia(u2)
    forall(ordered u1, u2 in UCs : ExameFinal[u1] == 1 && ExameFinal[u2] == 1) {
        if (Ano[u1] == Ano[u2] && DiaAtribuido[u1] == 0 && DiaAtribuido[u2] == 0) {
            if (UltimaAval[u1] > UltimaAval[u2]) {
                sum(d in Dias, t in Turnos) d * X[u1][d][t] <= 
                sum(d in Dias, t in Turnos) d * X[u2][d][t];
            }
        }
    }*/
	
}

//LLM -> para visualização no Script log:
execute { 
    writeln("========================================================================");
    writeln("                			MAPA DE EXAMES                   			 ");
    writeln("========================================================================");
    writeln("DIA\t\tTURNO\t\tANO\tUC");
    writeln("------------------------------------------------------------------------");

    for(var d in Dias) {
        for(var t in Turnos) {
            for(var u in UCs) {
                if(X[u][d][t] == 1) {
                    var turnoStr = (t == 1) ? "Manhã" : "Tarde";
                    writeln(d + "\t\t" + turnoStr + "\t\t" + Ano[u] + "º\t" + u);
                }
            }
        }
    }
    writeln("========================================================================");
}
