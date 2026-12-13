"""Leituras I7 a I10: o checker, o modelo e os exemplos seguem cada uma.

Os casos são pequenos e fixam dias e turnos de propósito: o ótimo do exemplo
quase nunca cai nestas situações, por isso não as testaria.
"""
import tempfile
import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import ambiguidades as amb
import checker
import exemplos
from checker import Marcacao
from instancia import MANHA, TARDE, Bloqueio, bloqueios_por_omissao, ler_excel
from run_cplex import PROJETO, comparar, correr_modelo, encontrar_oplrun
from tests.fabrica import SEGUNDA, dia, instancia, uc

OPLRUN = encontrar_oplrun()


def totais(inst, ms):
    return checker.verificar(inst, ms).totais


class TestLeiturasNoChecker(unittest.TestCase):
    def test_i7_tarde_seguida_da_manha_seguinte(self):
        inst = instancia([uc("A", 1), uc("B", 1)])
        curto = [Marcacao("A", dia(1), TARDE), Marcacao("B", dia(2), MANHA)]
        self.assertEqual(totais(inst, curto)["S1_DiaSeguido"], 1)              # a: conta nas duas
        self.assertEqual(totais(inst, curto)["S4_DescansoCurto"], 1)
        b = replace(inst, s1_s4_somam=False)
        self.assertEqual(totais(b, curto)["S1_DiaSeguido"], 0)                 # b: só na S4
        self.assertEqual(totais(b, curto)["S4_DescansoCurto"], 1)
        manhas = [Marcacao("A", dia(1), MANHA), Marcacao("B", dia(2), MANHA)]
        self.assertEqual(totais(b, manhas)["S1_DiaSeguido"], 1)                # os outros casos continuam na S1

    def test_i9_dois_exames_do_2o_ano_em_dias_seguidos(self):
        inst = instancia([uc("A", 2), uc("B", 2), uc("C", 1), uc("D", 3)])
        ms = [Marcacao("A", dia(2), MANHA), Marcacao("B", dia(3), MANHA),
              Marcacao("C", dia(6), MANHA), Marcacao("D", dia(9), MANHA)]
        self.assertEqual(totais(inst, ms)["S1_DiaSeguido"], 2)                 # a: grupos {1,2} e {2,3}
        self.assertEqual(totais(replace(inst, s1_s4_por_grupo=False), ms)["S1_DiaSeguido"], 1)
        # Um do 1.º e um do 2.º em dias seguidos conta uma vez nas duas leituras.
        ms2 = [Marcacao("C", dia(2), MANHA), Marcacao("A", dia(3), MANHA),
               Marcacao("B", dia(6), MANHA), Marcacao("D", dia(9), MANHA)]
        self.assertEqual(totais(inst, ms2)["S1_DiaSeguido"], 1)
        self.assertEqual(totais(replace(inst, s1_s4_por_grupo=False), ms2)["S1_DiaSeguido"], 1)

    def test_i8_distancias_em_dias_uteis(self):
        antiga, recente = SEGUNDA - timedelta(days=40), SEGUNDA - timedelta(days=5)
        inst = instancia([uc("Recente", 1, aval=recente), uc("Antiga", 1, aval=antiga)])
        ms = [Marcacao("Recente", dia(5), MANHA), Marcacao("Antiga", dia(6), MANHA)]  # sexta e segunda
        rel_a = checker.verificar(inst, ms)
        uteis = amb.aplicar(inst, {"distancia_dias_uteis": True})
        rel_b = checker.verificar(uteis, ms)
        self.assertEqual((rel_a.espacamento[1], rel_b.espacamento[1]), (3, 1))
        self.assertEqual((rel_a.totais["S2_Ordem"], rel_b.totais["S2_Ordem"]), (4, 2))  # atraso + 1
        self.assertEqual(uteis.calendario.posicao(dia(6)), 5)
        self.assertEqual(uteis.calendario.posicao(SEGUNDA - timedelta(days=3)), -1)  # sexta antes da época

    def test_i10_uc_sem_data(self):
        inst = instancia([uc("SemData", 2), uc("Antiga", 2, aval=SEGUNDA - timedelta(days=30))])
        ms = [Marcacao("SemData", dia(2), MANHA), Marcacao("Antiga", dia(6), MANHA)]
        self.assertEqual(totais(inst, ms)["S2_Ordem"], 0)                      # a: fica de fora
        b = replace(inst, s2_sem_data_no_inicio=True)
        self.assertGreater(totais(b, ms)["S2_Ordem"], 0)                       # b: avaliada no início, vai depois
        self.assertIn("sem data de avaliação", checker.verificar(b, ms).de("S2_Ordem")[0].descricao)


class TestLeiturasNasAmbiguidades(unittest.TestCase):
    def setUp(self):
        self.pontos = amb.ler_pontos()

    def test_omissao_e_a_leitura_atual(self):
        # Uma instância lida do Excel segue a leitura "atual" de cada ponto executável.
        inst = instancia([uc("A", 1), uc("B", 2)])
        inst = replace(inst, bloqueios=bloqueios_por_omissao(inst.calendario))
        for p in self.pontos:
            if amb.executavel(p):
                atual = amb.leitura(p, p["atual"])
                self.assertEqual(amb.aplicar(inst, atual["parametros"]), inst, p["id"])

    def test_i7_i8_i9_nao_usam_os_mapas_como_prova(self):
        for pid in ("I7", "I8", "I9"):
            p = amb.ponto(self.pontos, pid)
            self.assertTrue(amb.executavel(p))
            self.assertFalse(amb.mapas_distinguem(p))
            self.assertIn("perguntar", amb.estado(p, {}, [], [])["porque"])
        self.assertTrue(amb.mapas_distinguem(amb.ponto(self.pontos, "I3")))

    def test_i10_so_muda_os_dados_se_houver_ucs_sem_data(self):
        i10 = amb.ponto(self.pontos, "I10")
        com_datas = instancia([uc("A", 1, aval=SEGUNDA - timedelta(days=9)), uc("B", 1, aval=SEGUNDA - timedelta(days=3))])
        a, b = (amb.aplicar(com_datas, l["parametros"]) for l in i10["leituras"])
        self.assertTrue(exemplos._mesmos_dados(a, b))
        sem_data = instancia([uc("A", 1), uc("B", 1, aval=SEGUNDA - timedelta(days=3))])
        a, b = (amb.aplicar(sem_data, l["parametros"]) for l in i10["leituras"])
        self.assertFalse(exemplos._mesmos_dados(a, b))

    def test_destaque_da_i9_compara_por_regra_e_ucs(self):
        i9 = amb.ponto(self.pontos, "I9")
        inst = instancia([uc("A", 2), uc("B", 2), uc("C", 1), uc("D", 3)])
        ms = [Marcacao("A", dia(2), MANHA), Marcacao("B", dia(3), MANHA),
              Marcacao("C", dia(6), MANHA), Marcacao("D", dia(9), MANHA)]
        la, lb = i9["leituras"]
        # Visto da leitura b, a leitura a conta o mesmo par mais uma vez.
        self.assertEqual(len(exemplos._destaque(i9, amb.aplicar(inst, lb["parametros"]), ms, la)), 1)
        # Visto da leitura a, a leitura b não vê nada de novo (só conta menos).
        self.assertEqual(exemplos._destaque(i9, inst, ms, lb), [])

    def test_destaque_da_i8_mostra_o_espacamento(self):
        i8 = amb.ponto(self.pontos, "I8")
        inst = instancia([uc("A", 1), uc("B", 1)])
        ms = [Marcacao("A", dia(5), MANHA), Marcacao("B", dia(6), MANHA)]
        d = exemplos._destaque(i8, inst, ms, amb.leitura(i8, "b"))
        self.assertTrue(any("passa de 3 para 1" in x for x in d), d)


@unittest.skipUnless(OPLRUN, "oplrun não encontrado")
class TestLeiturasNoModelo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def resolver(self, inst):
        res = correr_modelo(inst, self.pasta, OPLRUN)
        self.assertIsNotNone(res, "o modelo não encontrou solução")
        rel = checker.verificar(inst, res.marcacoes)
        self.assertTrue(rel.viavel, [v.descricao for v in rel.violacoes])
        self.assertEqual(comparar(res.totais, rel), [])
        self.assertEqual(round(res.totais["Objetivo"]), rel.objetivo)
        return res, rel

    def test_i7_so_descanso_curto(self):
        # A tem de ser à tarde do dia 1 e B de manhã do dia 2 (bloqueios por turno no 1.º ano).
        inst = instancia([uc("A", 1, fixo=dia(1)), uc("B", 1, fixo=dia(2))], n_dias=3,
                         bloqueios=[Bloqueio(1, dia(1), dia(1), MANHA), Bloqueio(1, dia(2), dia(2), TARDE)])
        inst = replace(inst, r4_mesmo_ano=False)
        _, rel_a = self.resolver(inst)
        _, rel_b = self.resolver(replace(inst, s1_s4_somam=False))
        self.assertEqual((rel_a.totais["S1_DiaSeguido"], rel_a.totais["S4_DescansoCurto"]), (1, 1))
        self.assertEqual((rel_b.totais["S1_DiaSeguido"], rel_b.totais["S4_DescansoCurto"]), (0, 1))

    def test_i9_por_par_de_anos(self):
        inst = instancia([uc("A", 2, fixo=dia(2)), uc("B", 2, fixo=dia(3)), uc("C", 1), uc("D", 3)], n_dias=10)
        _, rel_a = self.resolver(inst)
        _, rel_b = self.resolver(replace(inst, s1_s4_por_grupo=False))
        self.assertEqual(rel_a.totais["S1_DiaSeguido"], 2)
        self.assertEqual(rel_b.totais["S1_DiaSeguido"], 1)

    def test_i8_dias_uteis(self):
        inst = instancia([uc("A", 1, fixo=dia(5)), uc("B", 1, fixo=dia(6))], n_dias=8)
        _, rel = self.resolver(amb.aplicar(inst, {"distancia_dias_uteis": True}))
        self.assertEqual(rel.espacamento[1], 1)

    def test_i10_uc_sem_data_vai_depois(self):
        inst = instancia([uc("SemData", 2), uc("Antiga", 2, aval=SEGUNDA - timedelta(days=30))], n_dias=5)
        res, rel = self.resolver(replace(inst, s2_sem_data_no_inicio=True))
        data = {m.uc: m.data for m in res.marcacoes}
        self.assertLess(data["Antiga"], data["SemData"])
        self.assertEqual(rel.totais["S2_Ordem"], 0)

    def test_outras_leituras_no_exemplo(self):
        # Em cada leitura que não é a atual, o modelo e o checker dão os mesmos totais.
        # (A leitura atual é a do test_modelo.test_exemplo.)
        base = ler_excel(PROJETO / "dados" / "exemplo.xlsx")
        for p in amb.ler_pontos():
            if not amb.executavel(p):
                continue
            for l in p["leituras"]:
                if l["id"] == p["atual"]:
                    continue
                with self.subTest(ponto=p["id"], leitura=l["id"]):
                    self.resolver(amb.aplicar(base, l["parametros"]))


if __name__ == "__main__":
    unittest.main()
