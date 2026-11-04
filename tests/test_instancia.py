import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from instancia import MANHA, TARDE, Calendario, ErroDados, dias_uteis, escrever_dat, ler_excel
from tests.fabrica import SEGUNDA, dia, excel


class TestCalendario(unittest.TestCase):
    def test_dias_uteis_saltam_fins_de_semana(self):
        dias = dias_uteis(SEGUNDA, n=7)
        self.assertEqual([d.weekday() for d in dias], [0, 1, 2, 3, 4, 0, 1])
        self.assertEqual(dias_uteis(SEGUNDA, SEGUNDA + timedelta(days=8)), dias)

    def test_dia_calendario_conta_os_fins_de_semana(self):
        cal = Calendario(dias_uteis(SEGUNDA, n=7))
        self.assertEqual([cal.dia_calendario(i) for i in range(1, 8)], [0, 1, 2, 3, 4, 7, 8])

    def test_sexta_segunda_so_conta_se_pedido(self):
        dias = dias_uteis(SEGUNDA, n=7)
        self.assertEqual(Calendario(dias).consecutivos, [(1, 2), (2, 3), (3, 4), (4, 5), (6, 7)])
        self.assertIn((5, 6), Calendario(dias, sexta_segunda_seguidos=True).consecutivos)


class TestLerExcel(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def ler(self, linhas, **kw):
        return ler_excel(excel(self.pasta / "d.xlsx", linhas, **kw))

    def dat(self, inst):
        escrever_dat(inst, self.pasta / "d.dat")
        return (self.pasta / "d.dat").read_text(encoding="utf-8")

    def test_dia_fixo_igual_ao_inicio_e_o_dia_1(self):
        # Antes, a data de início dava DiaAtribuido = 0 e o dia fixo perdia-se sem aviso.
        inst = self.ler([("A", 2, 1, SEGUNDA, None)])
        self.assertIn("DiaAtribuido = [1];", self.dat(inst))

    def test_dia_fixo_ao_fim_de_semana_e_erro(self):
        with self.assertRaises(ErroDados) as e:
            self.ler([("A", 2, 1, date(2026, 1, 10), None)])
        self.assertIn("D4", str(e.exception))
        self.assertIn("sábado", str(e.exception))

    def test_dia_fixo_fora_da_epoca_e_erro(self):
        with self.assertRaises(ErroDados) as e:
            self.ler([("A", 2, 1, dia(16), None)])
        self.assertIn("fora da época", str(e.exception))

    def test_varios_erros_vem_todos_na_mesma_mensagem(self):
        with self.assertRaises(ErroDados) as e:
            self.ler([("A", 2, 1, date(2026, 1, 10), None), ("B", "x", 1, None, None), ("A", 2, 1, None, None)])
        msg = str(e.exception)
        for esperado in ("sábado", "B5", "repetida"):
            self.assertIn(esperado, msg)

    def test_sem_data_de_avaliacao_fica_fora_da_ordem(self):
        # Antes, ficava com UltimaAval = 0, como se fosse a avaliada mais recentemente.
        inst = self.ler([("A", 2, 1, None, None), ("B", 2, 1, None, SEGUNDA - timedelta(days=9))])
        self.assertIn("DiasDesdeUltimaAval = [-1, 9];", self.dat(inst))
        self.assertTrue(any("F4" in a for a in inst.avisos))

    def test_avaliacao_depois_do_inicio_e_erro(self):
        with self.assertRaises(ErroDados):
            self.ler([("A", 2, 1, None, dia(2))])

    def test_dias_fixos_impossiveis_sao_detetados_antes_do_cplex(self):
        with self.assertRaises(ErroDados) as e:
            self.ler([("A", 2, 1, dia(3), None), ("B", 3, 1, dia(3), None)])
        self.assertIn("R4", str(e.exception))
        with self.assertRaises(ErroDados) as e:
            self.ler([("A", 1, 1, dia(2), None)])  # 1.º ano bloqueado na 1.ª semana, por omissão
        self.assertIn("R2", str(e.exception))

    def test_anos_1_e_3_podem_ter_o_mesmo_dia_fixo(self):
        self.ler([("A", 1, 1, dia(8), None), ("B", 3, 1, dia(8), None)])

    def test_fim_da_epoca_em_d2(self):
        inst = self.ler([("A", 1, 1, None, None)], fim=dia(20))
        self.assertEqual(len(inst.calendario.dias), 20)

    def test_folha_indisponibilidade_por_turno(self):
        inst = self.ler([("A", 1, 1, None, None), ("B", 2, 1, None, None)],
                        indisponibilidade=[(2, dia(5), None, "Tarde", "sexta à tarde"),
                                           (None, dia(3), dia(4), None, "feriado")])
        self.assertTrue(inst.disponivel(1, 1, MANHA))  # a folha substitui a regra por omissão
        self.assertFalse(inst.disponivel(2, 5, TARDE))
        self.assertTrue(inst.disponivel(2, 5, MANHA))
        self.assertFalse(inst.disponivel(1, 3, MANHA))
        self.assertFalse(inst.disponivel(3, 4, TARDE))

    def test_regra_por_omissao_sem_folha(self):
        inst = self.ler([("A", 1, 1, None, None)])
        self.assertFalse(inst.disponivel(1, 5, TARDE))
        self.assertTrue(inst.disponivel(1, 6, MANHA))
        self.assertTrue(inst.disponivel(2, 1, MANHA))


if __name__ == "__main__":
    unittest.main()
