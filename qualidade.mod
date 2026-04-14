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
    		
    // 6. Restrição de Precedência baseada na Última Avaliação
    // Lógica: Se UltimaAval[u1] > UltimaAval[u2], então Dia(u1) < Dia(u2)
    forall(ordered u1, u2 in UCs : ExameFinal[u1] == 1 && ExameFinal[u2] == 1) {
        if (Ano[u1] == Ano[u2] && DiaAtribuido[u1] == 0 && DiaAtribuido[u2] == 0) {
            if (UltimaAval[u1] > UltimaAval[u2]) {
                sum(d in Dias, t in Turnos) d * X[u1][d][t] <= 
                sum(d in Dias, t in Turnos) (d -1) * X[u2][d][t];
            }
        }
    }
	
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

    // Inicializa penalidades
    var P_fixo = 0;
    var P_turno = 0;
    var P_conflito_dia = 0;
    var P_conflito_dia_seguinte = 0;
    var P_precedencia = 0;
    var P_mancha = 0;


    // --- 1. Dias fixos --- arrumar 
    for(var u in UCs) {
        if(DiaAtribuido[u] != 0) {
            var d_exame = 0;
            for(var d in Dias) 
            	for(var t in Turnos) 
            		if(X[u][d][t]==1) d_exame=d;
            if(d_exame != DiaAtribuido[u]) P_fixo += 1;
        }
    }

    // --- 2. Turno único ---
    for(var d in Dias) 
    	for(var t in Turnos) {
	        var count = 0;
	        	for(var u in UCs) 
	        		if(X[u][d][t]==1) count += 1;
	        if(count > 1) P_turno += (count-1);
    }

    // --- 3. Conflito no mesmo dia ---
    for(var d in Dias) {
        for(var u1 in UCs) 
	        for(var u2 in UCs) {
	            if(u1 != u2 && (Ano[u1]==Ano[u2] || Math.abs(Ano[u1]-Ano[u2])==1)) {
	                var d1=-1; var d2=-1;
	                for(var t in Turnos) { 
	                    if(X[u1][d][t]==1) d1=d; 
	                    if(X[u2][d][t]==1) d2=d; 
	                }
	                if(d1==d && d2==d) P_conflito_dia += 1;
	            }
	        }
    }

    // --- 4. Conflito de dias consecutivos---
    var diasArray = new Array();
    var countDias = 0;
    for(var d in Dias) {
        diasArray[countDias] = d;
        countDias++;
    }
    for(var a=1; a<=3; a++) {
        for(var i=0; i < Dias.size - 1; i++) { 
            var d1 = diasArray[i]; 
            var d2 = diasArray[i+1];
            var count1=0; var count2=0;
            for(var u in UCs) {
                if(Ano[u]==a) {
                    for(var t in Turnos) { 
                        if(X[u][d1][t]==1) count1 += 1; 
                        if(X[u][d2][t]==1) count2 += 1; 
                    }
                }
            }
            if(count1 + count2 > 1) P_conflito_dia_seguinte += 1;
        }
    }

    // --- 5. Precedência ---
    for(var u1 in UCs) for(var u2 in UCs) {
        if(u1 != u2 && Ano[u1]==Ano[u2] && UltimaAval[u1]>UltimaAval[u2] &&
           DiaAtribuido[u1]==0 && DiaAtribuido[u2]==0) {
            var dia_u1=-1; var dia_u2=-1;
            for(var d in Dias) for(var t in Turnos) { 
                if(X[u1][d][t]==1) dia_u1=d; 
                if(X[u2][d][t]==1) dia_u2=d; 
            }
            if(dia_u1 != -1 && dia_u2 != -1 && dia_u1 > dia_u2) P_precedencia += 1;
        }
  }    

    // --- 6. Mancha / tempo de estudo ---
    for(var d in Dias) {
        for(var a=1; a<=3; a++) {
            var c=0;
            for(var u in UCs) {
                if(Ano[u]==a) for(var t in Turnos) if(X[u][d][t]==1) c += 1;
            }
            if(c>1) P_mancha += (c-1);
        }
    }

    // --- Score final ---
    var Q = 10*P_fixo + 10*P_turno + 10*P_conflito_dia + 5*P_conflito_dia_seguinte + 3*P_precedencia + 1*P_mancha;
    
    var arquivoSaida = new IloOplOutputFile("resultado_exames.csv");
    
    // Escreve o cabeçalho
    arquivoSaida.writeln("UC,Dia,Turno,Ano");
    
    var encontrouSolucao = false;
    
    for(var d in Dias) {
        for(var t in Turnos) {
            for(var u in UCs) {
                // Usamos 0.5 para evitar problemas de precisão numérica em variáveis binárias
                if(X[u][d][t] > 0.5) { 
                    encontrouSolucao = true;
                    var turnoStr = (t == 1) ? "Manha" : "Tarde";
                    // Escreve a linha no CSV separada por vírgulas
                    arquivoSaida.writeln(u + "," + d + "," + turnoStr + "," + Ano[u]);
                }
            }
        }
    }
    
    arquivoSaida.close();

    writeln("========================================================================");
    writeln("SCORE DE DESEMPENHO : ", Q);
    writeln("Pelas regras de: Fixo("+P_fixo+"), Turno("+P_turno+"), Conflito("+P_conflito_dia+"), Seguinte("+P_conflito_dia_seguinte+"), Ordem("+P_precedencia+"), Mancha("+P_mancha+")");
    writeln("========================================================================");
    
     
}
