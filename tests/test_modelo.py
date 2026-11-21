"""Testes ponta a ponta: correm o modelo OPL com o CPLEX e conferem com o checker.

Saltam se o oplrun não estiver instalado.
"""
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

import checker
from instancia import Bloqueio, ler_excel
from run_cplex import PROJETO, comparar, correr_modelo, encontrar_oplrun, regras_em_conflito
from tests.fabrica import SEGUNDA, dia, instancia, uc

OPLRUN = encontrar_oplrun()


@unittest.skipUnless(OPLRUN, "oplrun não encontrado")
class TestModelo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def resolver(self, inst):
        """Resolve e confirma que o checker concorda com o modelo em todas as regras."""
        res = correr_modelo(inst, self.pasta, OPLRUN)
        self.assertIsNotNone(res, "o modelo não encontrou solução")
        rel = checker.verificar(inst, res.marcacoes)
        self.assertTrue(rel.viavel, [v.descricao for v in rel.violacoes])
        self.assertEqual(comparar(res.totais, rel), [])
        self.assertEqual(round(res.totais["Objetivo"]), rel.objetivo)
        return res, rel

    def test_exemplo(self):
        inst = ler_excel(PROJETO / "dados" / "exemplo.xlsx")
        res, rel = self.resolver(inst)
        self.assertEqual(len(res.marcacoes), 12)
        self.assertEqual(rel.objetivo, -220)

    def test_ano_com_um_so_exame_tem_solucao(self):
        # Antes, MinDistAno do 3.º ano ficava sem limite e o modelo era ilimitado.
        _, rel = self.resolver(instancia([uc("A", 1), uc("B", 1), uc("C", 3)]))
        self.assertEqual(set(rel.espacamento), {1})

    def test_dias_seguidos_do_3o_ano_com_o_2o_bloqueado(self):
        # Antes, a guarda da restrição 5 escondia este par: penalização 0 em vez de 1.
        inst = instancia([uc("R1", 3, fixo=dia(1)), uc("R2", 3, fixo=dia(2))],
                         bloqueios=[Bloqueio(2, dia(2), dia(2))])
        res, _ = self.resolver(inst)
        self.assertEqual(res.totais["S1_DiaSeguido"], 1)

    def test_ordem_pela_ultima_avaliacao(self):
        # Antes, a UC avaliada há mais tempo ia para o fim.
        inst = instancia([uc("Antiga", 2, aval=SEGUNDA - timedelta(days=60)),
                          uc("Recente", 2, aval=SEGUNDA - timedelta(days=5))], n_dias=5)
        res, _ = self.resolver(inst)
        data = {mc.uc: mc.data for mc in res.marcacoes}
        self.assertLess(data["Antiga"], data["Recente"])
        self.assertEqual(res.totais["S2_Ordem"], 0)

    def test_um_so_ano_nao_pode_ter_dois_exames_no_mesmo_dia(self):
        self.resolver(instancia([uc("A", 1), uc("B", 1), uc("C", 1)], n_dias=3))

    def test_i1_a_letra_deixa_o_mesmo_ano_no_mesmo_dia(self):
        # Dois exames do 2.º ano com o mesmo dia fixo: impossível com a I1, possível à letra.
        from dataclasses import replace
        inst = instancia([uc("A", 2, fixo=dia(3)), uc("B", 2, fixo=dia(3)), uc("C", 1), uc("D", 3)])
        self.assertIsNone(correr_modelo(inst, self.pasta, OPLRUN))
        res, rel = self.resolver(replace(inst, r4_mesmo_ano=False))
        datas = {m.uc: m.data for m in res.marcacoes}
        self.assertNotEqual(datas["C"], dia(3))  # os anos seguidos continuam proibidos
        self.assertNotEqual(datas["D"], dia(3))

    def test_i2_sentido_inverso(self):
        from dataclasses import replace
        antiga, recente = SEGUNDA - timedelta(days=40), SEGUNDA - timedelta(days=5)
        inst = instancia([uc("Antiga", 2, aval=antiga), uc("Recente", 2, aval=recente)], n_dias=6)
        res, _ = self.resolver(replace(inst, s2_sentido=-1))
        data = {mc.uc: mc.data for mc in res.marcacoes}
        self.assertGreater(data["Antiga"], data["Recente"])

    def test_conflito_diz_as_regras(self):
        # Sem passar pela validação do Excel: dois dias fixos impossíveis chegam ao CPLEX.
        inst = instancia([uc("A", 2, fixo=dia(3)), uc("B", 2, fixo=dia(3))])
        self.assertIsNone(correr_modelo(inst, self.pasta, OPLRUN))
        conflito = regras_em_conflito(self.pasta, OPLRUN)
        self.assertIn('R3_DiaFixo["A"]', conflito)
        self.assertIn('R3_DiaFixo["B"]', conflito)
        self.assertTrue(any(c.startswith("R4_AnosSeguidos") for c in conflito))


if __name__ == "__main__":
    unittest.main()
