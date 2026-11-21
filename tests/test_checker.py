import unittest
from datetime import date, timedelta

from checker import Marcacao, verificar
from instancia import MANHA, TARDE, Bloqueio
from tests.fabrica import SEGUNDA, dia, instancia, uc


def m(nome, n, turno=MANHA):
    return Marcacao(nome, dia(n), turno)


class TestRegrasHard(unittest.TestCase):
    def test_r1(self):
        inst = instancia([uc("A", 2), uc("B", 2), uc("C", 2, exame=False)])
        rel = verificar(inst, [m("A", 1), m("A", 3), m("C", 5), m("Z", 7)])
        textos = " ".join(v.descricao for v in rel.de("R1_UmExame"))
        for esperado in ("A: tem 2", "B: não tem", "C: está marcada", "Z: não existe"):
            self.assertIn(esperado, textos)
        self.assertFalse(rel.viavel)

    def test_r2_turno_bloqueado_e_fim_de_semana(self):
        inst = instancia([uc("A", 2), uc("B", 3)], bloqueios=[Bloqueio(2, dia(2), dia(2), TARDE)])
        rel = verificar(inst, [m("A", 2, TARDE), Marcacao("B", date(2026, 1, 10), MANHA)])
        self.assertEqual(len(rel.de("R2_Disponivel")), 2)
        self.assertEqual(verificar(inst, [m("A", 2, MANHA), m("B", 3)]).de("R2_Disponivel"), [])

    def test_r3(self):
        inst = instancia([uc("A", 2, fixo=dia(4))])
        self.assertEqual(len(verificar(inst, [m("A", 3)]).de("R3_DiaFixo")), 1)
        self.assertEqual(verificar(inst, [m("A", 4, TARDE)]).de("R3_DiaFixo"), [])

    def test_r4_mesmo_ano_e_anos_seguidos_mas_nao_1_e_3(self):
        inst = instancia([uc("A", 1), uc("B", 1), uc("C", 2), uc("D", 3)])
        rel = verificar(inst, [m("A", 6), m("B", 6, TARDE), m("C", 6), m("D", 6)])
        pares = {v.descricao.split(" no mesmo dia")[0] for v in rel.de("R4_AnosSeguidos")}
        self.assertEqual(pares, {"A (1.º) e B (1.º)", "A (1.º) e C (2.º)", "B (1.º) e C (2.º)", "C (2.º) e D (3.º)"})
        self.assertTrue(verificar(inst, [m("A", 6), m("B", 8), m("C", 10), m("D", 6, TARDE)]).viavel)

    def test_r4_com_um_so_ano(self):
        inst = instancia([uc("A", 1), uc("B", 1)])
        self.assertFalse(verificar(inst, [m("A", 7), m("B", 7, TARDE)]).viavel)


class TestRegrasSoft(unittest.TestCase):
    def test_s1_3o_ano_mesmo_com_o_2o_bloqueado(self):
        # Cenário do bug da guarda da restrição 5: o 2.º ano indisponível na terça
        # não pode esconder dois exames do 3.º ano na segunda e na terça.
        inst = instancia([uc("R1", 3), uc("R2", 3)], bloqueios=[Bloqueio(2, dia(2), dia(2))])
        self.assertEqual(verificar(inst, [m("R1", 1), m("R2", 2)]).totais["S1_DiaSeguido"], 1)

    def test_s1_ano_do_meio_conta_nos_dois_grupos(self):
        inst = instancia([uc("A", 2), uc("B", 2), uc("C", 1), uc("D", 3)])
        rel = verificar(inst, [m("A", 7), m("B", 8), m("C", 1), m("D", 3)])
        self.assertEqual(rel.totais["S1_DiaSeguido"], 2)  # grupos {1,2} e {2,3} (decisão I9)

    def test_s1_sexta_segunda(self):
        ucs = [uc("A", 2), uc("B", 3)]
        marc = [m("A", 5), m("B", 6)]  # sexta e segunda seguinte
        self.assertEqual(verificar(instancia(ucs), marc).totais["S1_DiaSeguido"], 0)
        self.assertEqual(verificar(instancia(ucs, sexta_segunda=True), marc).totais["S1_DiaSeguido"], 1)

    def test_s2_a_mais_antiga_primeiro(self):
        antiga, recente = SEGUNDA - timedelta(days=60), SEGUNDA - timedelta(days=5)
        inst = instancia([uc("Antiga", 2, aval=antiga), uc("Recente", 2, aval=recente)])
        self.assertEqual(verificar(inst, [m("Antiga", 1), m("Recente", 5)]).totais["S2_Ordem"], 0)
        # Ao contrário: atraso de 4 dias de calendário, mais 1.
        self.assertEqual(verificar(inst, [m("Antiga", 5), m("Recente", 1)]).totais["S2_Ordem"], 5)

    def test_s2_ignora_dias_fixos_e_ucs_sem_avaliacao(self):
        antiga, recente = SEGUNDA - timedelta(days=60), SEGUNDA - timedelta(days=5)
        inst = instancia([uc("Antiga", 2, aval=antiga), uc("Fixa", 2, fixo=dia(1), aval=recente), uc("Sem", 2)])
        self.assertEqual(verificar(inst, [m("Antiga", 9), m("Fixa", 1), m("Sem", 3)]).totais["S2_Ordem"], 0)

    def test_s3_distancia_em_dias_de_calendario(self):
        inst = instancia([uc("A", 1), uc("B", 1), uc("C", 1), uc("D", 2)])
        rel = verificar(inst, [m("A", 5), m("B", 6), m("C", 10), m("D", 1)])
        self.assertEqual(rel.espacamento, {1: 3})  # sexta -> segunda = 3 dias; o 2.º ano só tem 1 exame

    def test_s4_tarde_seguida_de_manha(self):
        inst = instancia([uc("A", 1), uc("B", 2)])
        self.assertEqual(verificar(inst, [m("A", 6, TARDE), m("B", 7, MANHA)]).totais["S4_DescansoCurto"], 1)
        self.assertEqual(verificar(inst, [m("A", 6, MANHA), m("B", 7, TARDE)]).totais["S4_DescansoCurto"], 0)

    def test_s5_e_objetivo(self):
        inst = instancia([uc("A", 1), uc("B", 3)])
        rel = verificar(inst, [m("A", 8, TARDE), m("B", 8, TARDE)])
        self.assertEqual(rel.totais["S5_TurnoUnico"], 1)
        self.assertEqual(rel.objetivo, 10)


class TestLeituras(unittest.TestCase):
    def test_i1_a_letra(self):
        from dataclasses import replace
        inst = instancia([uc("A", 1), uc("B", 1), uc("C", 2)])
        ms = [m("A", 6), m("B", 6, TARDE), m("C", 8)]
        self.assertFalse(verificar(inst, ms).viavel)
        self.assertTrue(verificar(replace(inst, r4_mesmo_ano=False), ms).viavel)
        self.assertFalse(verificar(replace(inst, r4_mesmo_ano=False), ms + [m("C", 6)]).viavel)

    def test_i2_sentido(self):
        from dataclasses import replace
        inst = instancia([uc("A", 2, aval=date(2025, 11, 1)), uc("B", 2, aval=date(2025, 12, 1))])
        a_primeiro = [m("A", 1), m("B", 5)]
        self.assertEqual(verificar(inst, a_primeiro).totais["S2_Ordem"], 0)
        self.assertGreater(verificar(replace(inst, s2_sentido=-1), a_primeiro).totais["S2_Ordem"], 0)


if __name__ == "__main__":
    unittest.main()
