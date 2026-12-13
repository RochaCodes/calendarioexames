import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import checker
import validacao


def pasta_mapa(raiz: Path, nome: str, mapa: str, ucs: dict, **meta) -> Path:
    p = raiz / nome
    p.mkdir()
    (p / "mapa.csv").write_text("UC;Data;Turno\n" + mapa, encoding="utf-8")
    (p / "ucs.csv").write_text("UC;Ano\n" + "".join(f"{u};{a}\n" for u, a in ucs.items()), encoding="utf-8")
    (p / "meta.json").write_text(json.dumps({"inicio": "2026-01-05", "fim": "2026-01-16", **meta}), encoding="utf-8")
    return p


UCS = {"A": 1, "B": 1, "C": 2, "D": 3}
# Segunda 05/01 é o 1.º dia; 12/01 é a segunda da 2.ª semana.
LIMPO = "A;12/01/2026;Manhã\nB;14/01/2026;Manhã\nC;16/01/2026;Manhã\nD;12/01/2026;Tarde\n"
MESMO_ANO = "A;12/01/2026;Manhã\nB;12/01/2026;Tarde\nC;16/01/2026;Manhã\nD;14/01/2026;Manhã\n"
PRIMEIRA_SEMANA = "A;06/01/2026;Manhã\nB;14/01/2026;Manhã\nC;16/01/2026;Manhã\nD;12/01/2026;Tarde\n"


class TestValidacao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mapa_sem_excel_nao_aplica_i6_nem_r3(self):
        mp = validacao.carregar_mapa(pasta_mapa(self.raiz, "m", PRIMEIRA_SEMANA, UCS))
        self.assertFalse(mp.com_excel)
        self.assertEqual(mp.inst.bloqueios, [])
        self.assertTrue(checker.verificar(mp.inst, mp.marcacoes).viavel)  # a I6 não é aplicada
        info = validacao.analisar_regras([mp])["R3_DiaFixo"]
        self.assertEqual(info["aplicavel_em"], 0)

    def test_regra_hard_violada_num_mapa_aprovado(self):
        pasta_mapa(self.raiz, "limpo", LIMPO, UCS)
        pasta_mapa(self.raiz, "mesmo_ano", MESMO_ANO, UCS)
        mapas, erros = validacao.carregar_todos([self.raiz])
        self.assertEqual(erros, [])
        r4 = validacao.analisar_regras(mapas)["R4_AnosSeguidos"]
        self.assertEqual((r4["violada_em"], r4["aplicavel_em"]), (1, 2))
        self.assertIn("VIOLADA em 1 de 2", validacao.veredicto("R4_AnosSeguidos", r4))

    def test_mapas_rejeitados_nao_contam(self):
        pasta_mapa(self.raiz, "rej", MESMO_ANO, UCS, estado="rejeitado")
        mapas, _ = validacao.carregar_todos([self.raiz])
        self.assertEqual(validacao.analisar_regras(mapas)["R4_AnosSeguidos"]["aplicavel_em"], 0)

    def test_decisoes_i1_e_i6(self):
        pasta_mapa(self.raiz, "mesmo_ano", MESMO_ANO, UCS)
        pasta_mapa(self.raiz, "primeira", PRIMEIRA_SEMANA, UCS)
        with mock.patch("ambiguidades.FEEDBACK_JSON", self.raiz / "nada.json"), \
                mock.patch("ambiguidades.REGISTO_JSON", self.raiz / "nada.json"):
            d = {x["ponto"]["id"]: x for x in validacao.analisar_decisoes(validacao.carregar_todos([self.raiz])[0])}
        self.assertEqual(d["I1"]["evidencias"]["mesmo_ano"]["favorece"], ["a"])
        self.assertEqual(d["I1"]["evidencias"]["primeira"]["favorece"], [])
        self.assertEqual(d["I1"]["estado"]["estado"], "provável")
        self.assertIn("aviso", d["I1"]["estado"])  # o modelo segue a leitura b
        self.assertEqual(d["I6"]["evidencias"]["primeira"]["favorece"], ["b"])
        self.assertEqual(d["I4"]["estado"]["estado"], "em aberto")

    def test_mapa_sintetico_nao_conta_como_prova(self):
        pasta_mapa(self.raiz, "sint", MESMO_ANO, UCS, sintetico=True)
        mapas, _ = validacao.carregar_todos([self.raiz])
        with mock.patch("ambiguidades.FEEDBACK_JSON", self.raiz / "nada.json"), \
                mock.patch("ambiguidades.REGISTO_JSON", self.raiz / "nada.json"):
            d = {x["ponto"]["id"]: x for x in validacao.analisar_decisoes(mapas)}
            texto = validacao.relatorio(mapas, [])
        self.assertEqual(d["I1"]["evidencias"], {})
        self.assertEqual(d["I1"]["estado"]["estado"], "em aberto")
        self.assertIn("Não contam como prova", texto)
        # Continua a aparecer na secção 1, para se ver o que a validação deteta, mas fora das contagens.
        r4 = validacao.analisar_regras(mapas)["R4_AnosSeguidos"]
        self.assertEqual((r4["violada_em"], r4["aplicavel_em"]), (0, 0))
        self.assertEqual(r4["mapas"]["sint"]["n"], 1)

    def test_mapa_marcado_sem_prova(self):
        pasta_mapa(self.raiz, "rec", PRIMEIRA_SEMANA, UCS, prova=False, prova_motivo="regras do recurso por confirmar")
        mapas, _ = validacao.carregar_todos([self.raiz])
        self.assertEqual(mapas[0].porque_nao_conta, "regras do recurso por confirmar")
        with mock.patch("ambiguidades.FEEDBACK_JSON", self.raiz / "nada.json"), \
                mock.patch("ambiguidades.REGISTO_JSON", self.raiz / "nada.json"):
            d = {x["ponto"]["id"]: x for x in validacao.analisar_decisoes(mapas)}
            texto = validacao.relatorio(mapas, [])
        self.assertEqual(d["I6"]["estado"]["estado"], "em aberto")
        self.assertIn("regras do recurso por confirmar", texto)

    def test_mutantes_todos_detetados(self):
        mp = validacao.carregar_mapa(pasta_mapa(self.raiz, "limpo", LIMPO, UCS))
        res = validacao.analisar_mutantes(mp)
        for rid in ("R1_UmExame", "R2_Disponivel", "R4_AnosSeguidos"):
            self.assertGreater(res[rid]["gerados"], 0, rid)
            self.assertEqual(res[rid]["detetados"], res[rid]["gerados"], (rid, res[rid]["falhados"]))

    def test_mutantes_apanham_uma_regra_enfraquecida(self):
        # Se a R4 deixar de ver anos seguidos (uma restrição "demasiado fraca"),
        # os mutantes da R4 passam a não ser detetados.
        mp = validacao.carregar_mapa(pasta_mapa(self.raiz, "limpo", LIMPO, UCS))
        with mock.patch.object(checker, "_anos_vizinhos", lambda a, b, mesmo_ano=True: False):
            res = validacao.analisar_mutantes(mp)
        self.assertGreater(res["R4_AnosSeguidos"]["gerados"], 0)
        self.assertEqual(res["R4_AnosSeguidos"]["detetados"], 0)

    def test_uc_sem_ano_da_erro(self):
        pasta_mapa(self.raiz, "m", LIMPO + "Z;15/01/2026;Manhã\n", UCS)
        mapas, erros = validacao.carregar_todos([self.raiz])
        self.assertEqual(mapas, [])
        self.assertIn("Z", erros[0])

    def test_relatorio_tem_rastreabilidade(self):
        pasta_mapa(self.raiz, "mesmo_ano", MESMO_ANO, UCS)
        texto = validacao.relatorio(*validacao.carregar_todos([self.raiz]))
        self.assertIn("Não marcar testes de anos seguidos no mesmo dia.", texto)  # citação da fonte
        self.assertIn("A rever:** I1", texto)                                     # decisão a rever
        self.assertIn("rever a regra e o modelo", texto)                            # ponto de variação


if __name__ == "__main__":
    unittest.main()
