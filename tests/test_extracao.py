import unittest

import extracao

TEXTO = """Regras de marcação (email do secretariado)
Não marcar testes de anos seguidos no mesmo dia.
Se uma UC tiver avaliação contínua mais tarde, talvez o exame dela também deva ocorrer mais tarde.
As provas nas salas de computadores têm no máximo 120 minutos."""


def regra(citacao, tipo="hard", arquetipo="nao_mesmo_dia", ambiguidades=()):
    return {"citacao": citacao, "regra": "…", "tipo": tipo, "arquetipo": arquetipo, "ambito": "",
            "parametros": "", "implicita": False, "ambiguidades": list(ambiguidades)}


def falso(respostas):
    """Extrator falso: devolve uma resposta diferente por chamada (uma por amostra)."""
    it = iter(respostas)
    return lambda nome, texto: {"regras": next(it)}


class TestExtracao(unittest.TestCase):
    def test_citacao_tem_de_estar_no_texto(self):
        self.assertTrue(extracao.citacao_valida("não marcar testes de anos  seguidos no mesmo dia", TEXTO))
        self.assertTrue(extracao.citacao_valida("“Não marcar testes de anos seguidos no mesmo dia.”", TEXTO))
        self.assertFalse(extracao.citacao_valida("Não marcar exames do mesmo ano no mesmo dia", TEXTO))

    def test_regra_inventada_e_rejeitada(self):
        r = extracao.extrair_documento("email", TEXTO, falso([[regra("O 1.º ano não tem exames na 1.ª semana")]]), 1)
        self.assertEqual(r["grupos"], [])
        self.assertEqual(len(r["rejeitadas"]), 1)

    def test_discordancia_entre_amostras_e_ambiguidade(self):
        r4 = "Não marcar testes de anos seguidos no mesmo dia."
        s2 = "talvez o exame dela também deva ocorrer mais tarde"
        amostras = [
            [regra(r4), regra(s2, "soft", "ordem")],
            [regra(r4), regra(s2, "hard", "ordem")],                       # tipo diferente
            [regra(r4, ambiguidades=[{"pergunta": "E o mesmo ano?", "leituras": ["só seguidos", "também o mesmo"]}])],
        ]
        r = extracao.extrair_documento("email", TEXTO, falso(amostras), 3)
        g = {x["proposta"]["arquetipo"]: x for x in r["grupos"]}
        self.assertEqual(g["nao_mesmo_dia"]["presenca"], "3/3")
        self.assertTrue(g["nao_mesmo_dia"]["ambigua"])            # o modelo assinalou leituras
        self.assertEqual(g["ordem"]["presenca"], "2/3")
        self.assertEqual(len(g["ordem"]["formas"]), 2)
        self.assertEqual(g["ordem"]["proposta"]["tipo"], "soft")  # na dúvida, preferência

    def test_regra_clara_e_concordante_fica_hard(self):
        c = "As provas nas salas de computadores têm no máximo 120 minutos."
        r = extracao.extrair_documento("email", TEXTO, falso([[regra(c, arquetipo="duracao")]] * 2), 2)
        self.assertFalse(r["grupos"][0]["ambigua"])
        self.assertEqual(r["grupos"][0]["proposta"]["tipo"], "hard")

    def test_comparacao_com_o_catalogo(self):
        amostras = [[regra("Não marcar testes de anos seguidos no mesmo dia."),
                     regra("As provas nas salas de computadores têm no máximo 120 minutos.", arquetipo="duracao")]]
        doc = extracao.extrair_documento("email", TEXTO, falso(amostras), 1)
        comp = extracao.comparar_catalogo([doc])
        self.assertTrue(comp["cobertura"]["R4_AnosSeguidos"])
        self.assertEqual(comp["cobertura"]["R3_DiaFixo"], [])
        self.assertEqual([c["arquetipo"] for c in comp["candidatas_em_falta"]], ["duracao"])
        self.assertIn("Comparação com o catálogo", extracao.relatorio([doc], comp, "falso"))


if __name__ == "__main__":
    unittest.main()
