{string} UCs = ...; 
range Turnos = 1..2; // 1: Manhã, 2: Tarde
int Qant_anos = ...;
int Ano[UCs] = ...; 
int ExameFinal[UCs] = ...; 
int DiaAtribuido[UCs] = ...; 
int UltimaAval[UCs] = ...;
int numDias = ...;
<<<<<<< HEAD
range Dias = 1..numDias;
int k = ...; // espaçamento mínimo desejado

// --- Estrutura para exportar o calendário para Excel ---
tuple Marcacao {
    string UC;
    int    Dia;
    string Turno;
}

// --- Variáveis de Decisão ---
dvar boolean X[UCs][Dias][Turnos];

// --- Conjunto de saída (preenchido no execute, escrito no .dat via SheetWrite) ---
{Marcacao} Resultado;

=======
range Dias = 1..numDias; 
int k = ...; // espaçamento mínimo desejado

// --- Variáveis de Decisão ---
dvar boolean X[UCs][Dias][Turnos];

>>>>>>> 0924978b77053f7732e532c89bbae38ce48cb2b7
// --- Variáveis auxiliares de penalizações ---
dvar int DiaExame[UCs] in Dias; //Guarda apenas o número do dia da prova
dvar float+ SubEspaco[UCs][UCs];
dvar boolean PenalizaTurno[Dias][Turnos];
dvar int+    DistanciaPrecedencia[UCs][UCs];

// --- Pesos ---
float PesoTurno       = 10.0;  
float PesoPrecedencia = 3.0;  
float PesoDescanso    = 8.0;  

// --- Função Objetivo ---
minimize 
  sum(d in Dias, t in Turnos) (PesoTurno * PenalizaTurno[d][t]) + //Mesmo turno
  sum(u1, u2 in UCs) (PesoPrecedencia * DistanciaPrecedencia[u1][u2]) + //Ordem
  sum(u1, u2 in UCs : ord(UCs,u1) < ord(UCs,u2))
      (PesoDescanso * SubEspaco[u1][u2]); //Espaçamento ideal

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
    
    // 4. HARD: Conflito no MESMO DIA (anos consecutivos)
    forall(d in Dias, a in 1..Qant_anos-1)
        sum(u in UCs, t in Turnos : Ano[u] == a || Ano[u] == a+1)
            X[u][d][t] <= 1;

    // 5. Definir dia de cada exame
    forall(u in UCs)
        DiaExame[u] == sum(d in Dias, t in Turnos) d * X[u][d][t];

    // 6. Espaçamento ideal com penalização
	forall(u1, u2 in UCs :
	       Ano[u1] == Ano[u2] && u1 != u2 &&
	       ExameFinal[u1] == 1 && ExameFinal[u2] == 1 &&
	       ord(UCs,u1) < ord(UCs,u2)) {
	    // Penaliza se a distância for inferior a k, em qualquer ordem
	    SubEspaco[u1][u2] >= k - (DiaExame[u2] - DiaExame[u1]);
	    SubEspaco[u1][u2] >= k - (DiaExame[u1] - DiaExame[u2]);
	    SubEspaco[u1][u2] >= 0; // Garante que não há "espaço negativo"
	}

    // 7. Precedência
    forall(u1, u2 in UCs : u1 != u2 && ExameFinal[u1] == 1 && ExameFinal[u2] == 1) {
        if (Ano[u1] == Ano[u2] && UltimaAval[u1] > UltimaAval[u2] && DiaAtribuido[u1] == 0 && DiaAtribuido[u2] == 0) {
            (sum(d in Dias, t in Turnos) d * X[u1][d][t]) - 
            (sum(d in Dias, t in Turnos) d * X[u2][d][t]) <= DistanciaPrecedencia[u1][u2];
        } else {
            DistanciaPrecedencia[u1][u2] == 0;
        }
    }

    // 8. Conflito de Turno
    forall(d in Dias, t in Turnos)
        PenalizaTurno[d][t] >= maxl(0, sum(u in UCs) X[u][d][t] - 1);
}
execute { 
    writeln("========================================================================");
    writeln("            MAPA DE EXAMES - RELATÓRIO DE OTIMIZAÇÃO                    ");
    writeln("========================================================================");
    writeln("DIA\t\tTURNO\t\tANO\tUC");
    
    for(var d in Dias) {
        for(var t in Turnos) {
            for(var u in UCs) {
                if(X[u][d][t] > 0.5) {
                    var turnoStr = (t == 1) ? "Manhã" : "Tarde ";
                    writeln(d + "\t\t" + turnoStr + "\t" + Ano[u] + "º\t" + u);
<<<<<<< HEAD

                    // Preencher conjunto exportado para Excel (folha "output")
                    Resultado.add(u, d, (t == 1) ? "Manha" : "Tarde");
=======
>>>>>>> 0924978b77053f7732e532c89bbae38ce48cb2b7
                }
            }
        }
    }
    
    writeln("------------------------------------------------------------------------");
    writeln("DETALHE DE PENALIZAÇÕES:");
    
    // Mostrar onde o espaçamento 'k' não foi respeitado
    for(var u1 in UCs) {
        for(var u2 in UCs) {
            if(SubEspaco[u1][u2] > 0.01) {
                writeln("! Conflito de Descanso: ", u1, " e ", u2, " (Faltam ", SubEspaco[u1][u2], " dias)");
            }
        }
    }

    writeln("------------------------------------------------------------------------");
    writeln("SCORE FINAL (Custo Total): ", cplex.getObjValue());
    writeln("========================================================================");
}
