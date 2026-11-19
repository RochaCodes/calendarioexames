import unittest

import checker
import interface
from tests.fabrica import dia, instancia, uc


class TestInterface(unittest.TestCase):
    def test_catalogo_tem_todas_as_regras_do_checker(self):
        cat = interface.ler_regras()
        ids = {r["id"] for r in cat["regras"]}
        self.assertEqual(ids, set(checker.REGRAS_HARD + checker.REGRAS_SOFT))
        for r in cat["regras"]:
            for d in r["decisoes"]:
                self.assertIn(d, cat["decisoes"], f"{r['id']} cita {d}, que não está nas decisões")

    def test_violacoes_dizem_que_ucs_envolvem(self):
        inst = instancia([uc("A", 1), uc("B", 2), uc("C", 2)])
        rel = checker.verificar(inst, [checker.Marcacao("A", dia(1), 1), checker.Marcacao("B", dia(1), 1)])
        por_regra = {v.regra: set(v.ucs) for v in rel.violacoes}
        self.assertEqual(por_regra["R4_AnosSeguidos"], {"A", "B"})
        self.assertEqual(por_regra["R1_UmExame"], {"C"})
        self.assertEqual(por_regra["S5_TurnoUnico"], {"A", "B"})
        self.assertTrue(all(v.ucs for v in rel.violacoes))

    def test_json_ida_e_volta(self):
        ms = [checker.Marcacao("A", dia(3), 2)]
        self.assertEqual(interface.marcacoes_de_json(interface.marcacoes_json(ms)), ms)


if __name__ == "__main__":
    unittest.main()
