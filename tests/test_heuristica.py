import unittest
from pathlib import Path

import checker
import heuristica
from instancia import Bloqueio, ler_excel
from tests.fabrica import dia, instancia, uc

EXEMPLO = Path(__file__).resolve().parent.parent / "dados" / "exemplo.xlsx"


class TestHeuristica(unittest.TestCase):
    def test_exemplo_viavel_e_perto_do_otimo(self):
        inst = ler_excel(EXEMPLO)
        ms = heuristica.gerar(inst, segundos=5)
        rel = checker.verificar(inst, ms)
        self.assertTrue(rel.viavel, [v.descricao for v in rel.violacoes if v.regra in checker.REGRAS_HARD])
        self.assertEqual({m.uc for m in ms}, {u.nome for u in inst.com_exame})
        self.assertLessEqual(rel.objetivo, -200)  # o ótimo do CPLEX é -220 (test_modelo)

    def test_respeita_dia_fixo_e_bloqueios(self):
        inst = instancia([uc("A", 1, fixo=dia(3)), uc("B", 1), uc("C", 2)],
                         bloqueios=[Bloqueio(1, dia(3), dia(3), 1)])
        ms = {m.uc: m for m in heuristica.gerar(inst, segundos=2)}
        self.assertEqual((ms["A"].data, ms["A"].turno), (dia(3), 2))
        self.assertTrue(checker.verificar(inst, list(ms.values())).viavel)


if __name__ == "__main__":
    unittest.main()
