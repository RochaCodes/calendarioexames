import unittest

import ambiguidades as amb
import checker
import exemplos
from instancia import Bloqueio
from tests.fabrica import dia, instancia, uc


def resolver_rapido():
    return exemplos.Resolvedor("heuristica", segundos=1)


class TestExemplos(unittest.TestCase):
    def setUp(self):
        self.pontos = amb.ler_pontos()

    def so(self, *ids):
        return [amb.ponto(self.pontos, i) for i in ids]

    def test_i1_forca_dois_exames_do_mesmo_ano(self):
        inst = instancia([uc("A", 1), uc("B", 1), uc("C", 2), uc("D", 3)], n_dias=10)
        res = exemplos.gerar_exemplos(inst, resolver_rapido(), self.so("I1"))
        self.assertEqual(len(res["exemplos"]), 1, res["sem_diferenca"])
        e = res["exemplos"][0]
        self.assertEqual((e["leitura_A"], e["leitura_B"], e["se_ambos"]), ("a", "b", "a"))
        self.assertTrue(any("(1.º) e" in d and "mesmo dia" in d for d in e["destaque_A"]), e)
        # O calendário A é válido à letra e inválido com a I1; o B é válido com a I1.
        from datetime import date
        cal = lambda c: [checker.Marcacao(x["uc"], date.fromisoformat(x["data"]), x["turno"]) for x in c]
        self.assertTrue(checker.verificar(amb.aplicar(inst, {"r4_mesmo_ano": False}), cal(e["calendario_A"])).viavel)
        self.assertFalse(checker.verificar(inst, cal(e["calendario_A"])).viavel)
        self.assertTrue(checker.verificar(inst, cal(e["calendario_B"])).viavel)

    def test_i6_sem_bloqueio_explicito_gera_exemplo(self):
        inst = instancia([uc("A", 1), uc("B", 2), uc("C", 3)], n_dias=8)
        res = exemplos.gerar_exemplos(inst, resolver_rapido(), self.so("I6"))
        self.assertEqual(len(res["exemplos"]), 1, res["sem_diferenca"])
        self.assertTrue(res["exemplos"][0]["destaque_A"])

    def test_i6_com_bloqueio_explicito_nao_precisa_de_decisao(self):
        inst = instancia([uc("A", 1), uc("B", 2)], n_dias=8,
                         bloqueios=[Bloqueio(1, dia(1), dia(5), None, "folha indisponibilidade")])
        res = exemplos.gerar_exemplos(inst, resolver_rapido(), self.so("I6"))
        self.assertEqual(res["exemplos"], [])
        self.assertIn("mesmos dados", res["sem_diferenca"][0]["motivo"])

    def test_pontos_nao_executaveis_ficam_de_fora(self):
        res = exemplos.gerar_exemplos(instancia([uc("A", 1)]), resolver_rapido(), self.so("I4", "I5"))
        self.assertEqual((res["exemplos"], res["sem_diferenca"]), ([], []))


if __name__ == "__main__":
    unittest.main()
