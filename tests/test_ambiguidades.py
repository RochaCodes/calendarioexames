import json
import tempfile
import unittest
from pathlib import Path

import ambiguidades as amb
import checker
from checker import Marcacao
from instancia import MANHA, TARDE
from tests.fabrica import dia, instancia, uc


class TestAmbiguidades(unittest.TestCase):
    def setUp(self):
        self.pontos = amb.ler_pontos()
        self.i1 = amb.ponto(self.pontos, "I1")

    def test_catalogo_valido(self):
        regras = set(checker.REGRAS_HARD + checker.REGRAS_SOFT)
        for p in self.pontos:
            self.assertTrue(set(p["regras"]) <= regras, p["id"])
            self.assertIsNotNone(amb.leitura(p, p["atual"]), p["id"])
            if amb.executavel(p):  # aplicar não pode dar erro
                for l in p["leituras"]:
                    amb.aplicar(instancia([uc("A", 1)]), l["parametros"])

    def test_aplicar_i6(self):
        inst = instancia([uc("A", 1)])
        com = amb.aplicar(inst, {"primeira_semana_1o_ano": True})
        self.assertFalse(com.disponivel(1, 1, MANHA))
        self.assertTrue(amb.aplicar(com, {"primeira_semana_1o_ano": False}).disponivel(1, 1, MANHA))

    def test_parametro_desconhecido(self):
        with self.assertRaises(ValueError):
            amb.aplicar(instancia([uc("A", 1)]), {"inventado": 1})

    def test_evidencia_e_estado(self):
        inst = instancia([uc("A", 2), uc("B", 2), uc("C", 1)])
        mesmo_dia = [Marcacao("A", dia(6), MANHA), Marcacao("B", dia(6), TARDE), Marcacao("C", dia(8), MANHA)]
        separado = [Marcacao("A", dia(6), MANHA), Marcacao("B", dia(9), TARDE), Marcacao("C", dia(3), MANHA)]
        e1 = amb.evidencia_mapa(self.i1, inst, mesmo_dia)
        e2 = amb.evidencia_mapa(self.i1, inst, separado)
        self.assertEqual((e1["favorece"], e1["forca"]), (["a"], "forte"))
        self.assertEqual(e2["favorece"], [])
        est = amb.estado(self.i1, {"m1": e1, "m2": e2}, [], [])
        self.assertEqual((est["estado"], est["leitura"]), ("provável", "a"))
        self.assertIn("aviso", est)

    def test_humanos_e_registo_tem_prioridade(self):
        e = amb.evidencia_mapa(self.i1, instancia([uc("A", 2), uc("B", 2)]),
                               [Marcacao("A", dia(6), MANHA), Marcacao("B", dia(6), TARDE)])
        humanas = [{"leitura": "b", "origem": "x", "comentario": ""}]
        self.assertEqual(amb.estado(self.i1, {"m": e}, humanas, [])["leitura"], "b")
        conflito = humanas + [{"leitura": "a", "origem": "y", "comentario": ""}]
        self.assertEqual(amb.estado(self.i1, {}, conflito, [])["estado"], "em conflito")
        registo = [{"ponto": "I1", "leitura": "a", "quem": "Secretaria", "quando": "2026-11-25", "porque": "..."}]
        est = amb.estado(self.i1, {}, conflito, registo)
        self.assertEqual((est["estado"], est["leitura"]), ("resolvido", "a"))

    def test_respostas_da_interface(self):
        with tempfile.TemporaryDirectory() as d:
            fb = Path(d) / "feedback.json"
            fb.write_text(json.dumps({
                "exemplos": {"I1-1": {"ponto": "I1", "resposta": "ambos", "leitura_A": "a", "leitura_B": "b", "se_ambos": "a"}},
                "decisoes": {"I3": {"avaliacao": "errado"}, "I4": {"avaliacao": "certo"}},
            }), encoding="utf-8")
            r = amb.respostas_humanas(self.pontos, fb)
        self.assertEqual(r["I1"][0]["leitura"], "a")
        self.assertEqual(r["I3"][0]["leitura"], "b")   # "errado" sobre a leitura atual (a) -> a outra
        self.assertEqual(r["I4"][0]["leitura"], "a")


if __name__ == "__main__":
    unittest.main()
