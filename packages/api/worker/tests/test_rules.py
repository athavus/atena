from worker.banca.rules import (
    EnemBanca,
    calcular_nota_consolidada,
    calibrar_nota_competencia,
    verificar_discrepancia,
)


def criar_correcao_mock(nota_total, competencias: list[int] | None = None):
    if competencias is None:
        competencias = [nota_total // 5] * 5
    return {
        "nota_final": nota_total,
        "competencias": [
            {"competencia": idx + 1, "nota": n, "analise_critica": "", "justificativa": ""}
            for idx, n in enumerate(competencias)
        ],
    }


def test_verificar_discrepancia_nota_total():
    c1 = criar_correcao_mock(800)
    c2 = criar_correcao_mock(600)
    assert verificar_discrepancia(c1, c2) is True

    c1 = criar_correcao_mock(800)
    c2 = criar_correcao_mock(700)
    assert verificar_discrepancia(c1, c2) is False


def test_verificar_discrepancia_competencia():
    c1 = criar_correcao_mock(680, [200, 120, 120, 120, 120])
    c2 = criar_correcao_mock(560, [80, 120, 120, 120, 120])
    assert verificar_discrepancia(c1, c2) is True

    c1 = criar_correcao_mock(600, [120, 120, 120, 120, 120])
    c2 = criar_correcao_mock(600, [120, 120, 120, 120, 120])
    assert verificar_discrepancia(c1, c2) is False


def test_calcular_nota_consolidada_multiplos_de_20():
    c1 = criar_correcao_mock(1000, [200, 200, 200, 200, 200])
    c2 = criar_correcao_mock(800, [160, 160, 160, 160, 160])
    final = calcular_nota_consolidada(c1, c2)
    assert final["nota_final"] == 900
    assert all(comp["nota"] == 180 for comp in final["competencias"])


def test_enem_banca_anulacao_e_tetos_inep():
    banca = EnemBanca()
    assert banca.verificar_anulacao_deterministica("texto curto") is not None

    c1 = criar_correcao_mock(1000, [200, 200, 200, 200, 200])
    c2 = criar_correcao_mock(1000, [200, 200, 200, 200, 200])
    res_tetos = banca.consolidar(
        c1,
        c2,
        {
            "violacao_direitos_humanos": True,
            "nivel_repertorio_c2": "senso_comum_ou_motivadores",
            "operadores_interparagrafos_c4": 1,
        },
    )
    assert res_tetos["competencias"][1]["nota"] == 120  # Teto C2 = 120
    assert res_tetos["competencias"][3]["nota"] == 160  # Teto C4 = 160
    assert res_tetos["competencias"][4]["nota"] == 0    # C5 = 0 (DH)
    assert res_tetos["nota_final"] == 680

    res_c5 = banca.consolidar(c1, c2, {"elementos_c5": ["Agente", "Acao", "Meio"]})
    assert res_c5["competencias"][4]["nota"] == 120     # 3 elementos = teto 120

    # Falso positivo do Gatekeeper (fuga_total_tema=True) não anula se banca deu C2 > 0
    res_fp = banca.consolidar(c1, c2, {"fuga_total_tema": True})
    assert res_fp["nota_final"] == 1000

    # Consenso da banca (ambos C2 == 0) anula todas as competências
    c_zero = criar_correcao_mock(600, [160, 0, 160, 160, 120])
    res_anulada = banca.consolidar(c_zero, c_zero, {"fuga_total_tema": True, "motivo_anulacao": "Fuga ao tema"})
    assert res_anulada["nota_final"] == 0


def test_calibracao_ordinal_monotonica_preserva_invariantes():
    # Preserva 0, C5 intacta, múltiplos de 20 e monotonia
    for comp in range(1, 6):
        assert calibrar_nota_competencia(comp, 0) == 0
        seq = [calibrar_nota_competencia(comp, n) for n in range(0, 201, 20)]
        assert seq == sorted(seq)
        assert all(v % 20 == 0 and 0 <= v <= 200 for v in seq)

    # C5 nunca é alterada
    for n in range(0, 201, 20):
        assert calibrar_nota_competencia(5, n) == n

    # Descomprime extremos em C1..C4 e mantém soma == nota_final
    banca = EnemBanca()
    c_alto = criar_correcao_mock(800, [160, 160, 160, 160, 160])
    res = banca.consolidar(c_alto, c_alto, calibrar_escala=True)
    assert res["nota_final"] == sum(c["nota"] for c in res["competencias"])
    assert res["nota_final"] > 800
    assert res["competencias"][4]["nota"] == 160
