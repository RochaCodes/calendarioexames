{string} UCs = ...; 
{int} Dias = ...; 
range Turnos = 1..2; // 1: Manhã, 2: Tarde

int Ano[UCs] = ...;
int ExameFinal[UCs] = ...;
int DiaAtribuido[UCs] = ...;
int UltimaAval[UCs] = ...;

// Variável de Decisão:
dvar boolean X[UCs][Dias][Turnos];

//Função objetivo:
maximize sum(u in UCs, d in Dias, t in Turnos) X[u][d][t];


//Restrinções:
subject to {

    // 1. Agendamento obrigatório para ExameFinal
    forall(u in UCs) {
        sum(d in Dias, t in Turnos) X[u][d][t] == (ExameFinal[u] == 1 ? 1 : 0);
    }

    // 2. Dia Fixo (Ajustado para o novo range)
    forall(u in UCs : ExameFinal[u] == 1 && DiaAtribuido[u] != 0) {
        sum(t in Turnos) X[u][DiaAtribuido[u]][t] == 1;
    }
    
    // 3. Capacidade de Turno (1 exame por vez)
    forall(d in Dias, t in Turnos) {
        sum(u in UCs) X[u][d][t] <= 1;
    }
    
    // 4. Conflito no MESMO DIA (Mesmo Ano ou Anos Consecutivos)
    forall(d in Dias) {
        forall(u1,u2 in UCs: u1<u2 && (Ano[u1]==Ano[u2] || abs(Ano[u1]-Ano[u2])==1)) {
            sum(t in Turnos) (X[u1][d][t]+X[u2][d][t]) <= 1;
        }
    }
    
    // 5. Conflito de DIA SEGUINTE (Apenas para o MESMO ANO)
    forall(a in 1..3) {
        forall(d1, d2 in Dias : ord(Dias, d2) == ord(Dias, d1) + 1) {
            sum(u in UCs, t in Turnos : Ano[u] == a) (X[u][d1][t] + X[u][d2][t]) <= 1;
        }
    }

    // 6. Restrição de Precedência baseada na Última Avaliação
    // Lógica: Se UltimaAval[u1] > UltimaAval[u2], então Dia(u1) <= Dia(u2)
    forall(ordered u1, u2 in UCs : ExameFinal[u1] == 1 && ExameFinal[u2] == 1) {
        if (Ano[u1] == Ano[u2] && DiaAtribuido[u1] == 0 && DiaAtribuido[u2] == 0) {
            if (UltimaAval[u1] > UltimaAval[u2]) {
                sum(d in Dias, t in Turnos) d * X[u1][d][t] <= 
                sum(d in Dias, t in Turnos) d * X[u2][d][t];
            }
        }
    }
}

execute { 
    writeln("========================================================================");
    writeln("                      MAPA DE EXAMES AGENDADOS                         ");
    writeln("========================================================================");
    writeln("DIA\t\tTURNO\t\tANO\tUC");
    writeln("------------------------------------------------------------------------");

    for(var d in Dias) {
        for(var t in Turnos) {
            for(var u in UCs) {
                if(X[u][d][t] == 1) {
                    var turnoStr = (t == 1) ? "Manhã" : "Tarde";
                    write(d + "\t\t");
                    write(turnoStr + "\t\t");
                    write(Ano[u] + "º\t");
                    writeln(u);
                }
            }
        }
    }
    writeln("========================================================================");
}
