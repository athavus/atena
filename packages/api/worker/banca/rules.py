import logging
from typing import Any, Protocol

logger = logging.getLogger(__name__)

MIN_CHARS_REDACAO = 300
MIN_LINHAS_REDACAO = 7
MIN_PALAVRAS_REDACAO = 50


# Calibração pós-hoc monotônica (location-scale) para descomprimir extremos (40 e 200)
# em C1..C4 (ajustada em 100 redações de treino USP/ENEM; C5 preservada intacta).
_CALIBRACAO_ORDINAL_C1_C4: dict[int, tuple[float, float]] = {
    1: (1.249, -18.4),
    2: (1.272, -34.3),
    3: (1.221, -27.3),
    4: (1.164, -11.2),
}


def arredondar_nota_enem(nota: float) -> int:
    """Arredonda a média final da competência para múltiplos de 20 (0..200) conforme espelho do ENEM."""
    valores_validos = list(range(0, 201, 20))
    return min(valores_validos, key=lambda x: abs(x - nota))


def calibrar_nota_competencia(competencia: int, nota: int) -> int:
    """Aplica calibração monotônica pós-hoc em C1..C4 (preserva 0, múltiplos de 20 e C5)."""
    if nota <= 0 or competencia not in _CALIBRACAO_ORDINAL_C1_C4:
        return nota
    slope, intercept = _CALIBRACAO_ORDINAL_C1_C4[competencia]
    ajustada = max(0.0, min(200.0, slope * nota + intercept))
    return arredondar_nota_enem(ajustada)


def _ordenar_competencias(avaliacao: dict[str, Any]) -> list[dict[str, Any]]:
    comps = avaliacao.get("competencias", [])
    return sorted(comps, key=lambda c: c.get("competencia", 0))


def _criar_resultado_anulado(motivo: str) -> dict[str, Any]:
    return {
        "competencias": [
            {
                "competencia": i,
                "nota": 0,
                "analise_critica": f"Redação anulada: {motivo}",
                "justificativa": f"Nota 0 atribuída por critério de anulação ({motivo}).",
            }
            for i in range(1, 6)
        ],
        "nota_final": 0,
        "fonte_resultado": "Anulação automática (critérios oficiais ENEM)",
        "comentarios_gerais": f"Sua redação foi anulada pelo seguinte motivo: {motivo}.",
    }


def _calcular_tetos_inep(triagem: dict[str, Any] | None) -> dict[int, int]:
    """Calcula tetos máximos determinísticos por competência segundo o manual do INEP."""
    tetos = {1: 200, 2: 200, 3: 200, 4: 200, 5: 200}
    if not triagem:
        return tetos

    if triagem.get("violacao_direitos_humanos"):
        tetos[5] = 0
    elif "elementos_c5" in triagem and isinstance(triagem["elementos_c5"], list):
        tetos[5] = min(200, len(set(triagem["elementos_c5"])) * 40)

    if triagem.get("tangenciamento_tema"):
        tetos[2] = min(tetos[2], 40)
    else:
        nivel_rep = triagem.get("nivel_repertorio_c2")
        if nivel_rep == "senso_comum_ou_motivadores":
            tetos[2] = min(tetos[2], 120)
        elif nivel_rep == "legitimado_nao_produtivo":
            tetos[2] = min(tetos[2], 160)

    op_inter = triagem.get("operadores_interparagrafos_c4")
    if isinstance(op_inter, int) and op_inter < 2:
        tetos[4] = min(tetos[4], 160)

    return tetos


class BancaStrategy(Protocol):
    """Contrato para regras de correção por banca examinadora."""

    def verificar_anulacao_deterministica(self, texto: str) -> str | None: ...

    def verificar_discrepancia(self, c1: dict[str, Any], c2: dict[str, Any]) -> bool: ...

    def consolidar(
        self,
        c1: dict[str, Any],
        c2: dict[str, Any],
        triagem: dict[str, Any] | None = None,
        calibrar_escala: bool = False,
    ) -> dict[str, Any]: ...

    def aplicar_arbitragem(
        self,
        c1: dict[str, Any],
        c2: dict[str, Any],
        arbitro: dict[str, Any],
        triagem: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


class EnemBanca:
    """Regras oficiais do ENEM (escala individual de 40, média em múltiplos de 20, travas de anulação)."""

    def verificar_anulacao_deterministica(self, texto: str) -> str | None:
        limpo = texto.strip()
        if len(limpo) < MIN_CHARS_REDACAO:
            return "Texto insuficiente (menos de 300 caracteres)."
        linhas = [ln for ln in limpo.splitlines() if ln.strip()]
        palavras = limpo.split()
        if len(linhas) < MIN_LINHAS_REDACAO and len(palavras) < MIN_PALAVRAS_REDACAO:
            return "Texto insuficiente (menos de 7 linhas / 50 palavras)."
        return None

    def verificar_discrepancia(self, c1: dict[str, Any], c2: dict[str, Any]) -> bool:
        comps1 = _ordenar_competencias(c1)
        comps2 = _ordenar_competencias(c2)
        total1 = c1.get("nota_final", sum(c.get("nota", 0) for c in comps1))
        total2 = c2.get("nota_final", sum(c.get("nota", 0) for c in comps2))

        if abs(total1 - total2) > 100:
            logger.info("Discrepância TOTAL detectada: %s vs %s", total1, total2)
            return True
        for comp1, comp2 in zip(comps1, comps2):
            if abs(comp1["nota"] - comp2["nota"]) > 80:
                logger.info(
                    "Discrepância na Competência %s: %s vs %s",
                    comp1.get("competencia", "?"),
                    comp1["nota"],
                    comp2["nota"],
                )
                return True
        return False

    def consolidar(
        self,
        c1: dict[str, Any],
        c2: dict[str, Any],
        triagem: dict[str, Any] | None = None,
        calibrar_escala: bool = False,
    ) -> dict[str, Any]:
        comps1 = _ordenar_competencias(c1)
        comps2 = _ordenar_competencias(c2)

        # Anulação total só por consenso da banca (ambos os corretores dão C2 == 0), evitando falso positivo unilateral do Gatekeeper
        c2_nota_1 = next((c["nota"] for c in comps1 if c.get("competencia") == 2), None)
        c2_nota_2 = next((c["nota"] for c in comps2 if c.get("competencia") == 2), None)
        if c2_nota_1 == 0 and c2_nota_2 == 0:
            motivo = (triagem or {}).get("motivo_anulacao") or "Fuga total ao tema ou texto não dissertativo (consenso da banca)."
            return _criar_resultado_anulado(motivo)

        tetos = _calcular_tetos_inep(triagem)

        competencias_finais = []
        for idx, (comp1, comp2) in enumerate(zip(comps1, comps2), start=1):
            num_comp = comp1.get("competencia", idx)
            teto = tetos.get(num_comp, 200)
            nota_bruta = arredondar_nota_enem((comp1["nota"] + comp2["nota"]) / 2)
            if calibrar_escala:
                nota_bruta = calibrar_nota_competencia(num_comp, nota_bruta)
            nota_final_comp = min(nota_bruta, teto)

            if num_comp == 5 and teto == 0 and triagem and triagem.get("violacao_direitos_humanos"):
                justificativa = "Competência 5 zerada por violação aos direitos humanos."
            else:
                justificativa = (
                    f"[Média C{num_comp}] Corretor 1 ({comp1['nota']}): {comp1.get('justificativa', '')} | "
                    f"Corretor 2 ({comp2['nota']}): {comp2.get('justificativa', '')}"
                )
                if nota_final_comp < nota_bruta:
                    justificativa += f" [Teto INEP aplicado: máx. {teto}]"

            analise_1 = comp1.get("analise_critica", "").strip()
            analise_2 = comp2.get("analise_critica", "").strip()
            analise = analise_1 if len(analise_1) >= len(analise_2) else analise_2
            competencias_finais.append(
                {
                    "competencia": num_comp,
                    "nota": nota_final_comp,
                    "analise_critica": analise,
                    "justificativa": justificativa,
                }
            )

        return {
            "competencias": competencias_finais,
            "nota_final": sum(c["nota"] for c in competencias_finais),
            "fonte_resultado": "Média dos Corretores 1 e 2",
            "comentarios_gerais": c2.get("comentarios_gerais") or c1.get("comentarios_gerais", ""),
            "detalhes": [c1, c2],
        }

    def aplicar_arbitragem(
        self,
        c1: dict[str, Any],
        c2: dict[str, Any],
        arbitro: dict[str, Any],
        triagem: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        comps_arbitro = _ordenar_competencias(arbitro)
        c2_arbitro = next((c["nota"] for c in comps_arbitro if c.get("competencia") == 2), None)
        if c2_arbitro == 0:
            motivo = (triagem or {}).get("motivo_anulacao") or "Fuga total ao tema ou texto não dissertativo (decisão do árbitro)."
            return _criar_resultado_anulado(motivo)

        tetos = _calcular_tetos_inep(triagem)
        competencias_finais = []
        for idx, comp in enumerate(comps_arbitro, start=1):
            num_comp = comp.get("competencia", idx)
            teto = tetos.get(num_comp, 200)
            nota = min(comp["nota"], teto)
            justificativa = (
                "Competência 5 zerada por violação aos direitos humanos."
                if (num_comp == 5 and teto == 0 and triagem and triagem.get("violacao_direitos_humanos"))
                else comp.get("justificativa", "")
            )
            competencias_finais.append(
                {
                    "competencia": num_comp,
                    "nota": nota,
                    "analise_critica": comp.get("analise_critica", ""),
                    "justificativa": justificativa,
                }
            )

        return {
            "competencias": competencias_finais,
            "nota_final": sum(c["nota"] for c in competencias_finais),
            "fonte_resultado": "Decisão do Árbitro Contextual (discrepância resolvida)",
            "comentarios_gerais": arbitro.get("comentarios_gerais", ""),
            "detalhes": [c1, c2, arbitro],
        }


BANCAS: dict[str, BancaStrategy] = {"enem": EnemBanca()}


def get_banca(nome: str = "enem") -> BancaStrategy:
    return BANCAS.get(nome.lower(), BANCAS["enem"])


# --- Wrappers de compatibilidade para testes/chamadores existentes ---
_enem_default = EnemBanca()


def verificar_discrepancia(c1: dict[str, Any], c2: dict[str, Any]) -> bool:
    return _enem_default.verificar_discrepancia(c1, c2)


def calcular_nota_consolidada(c1: dict[str, Any], c2: dict[str, Any]) -> dict[str, Any]:
    return _enem_default.consolidar(c1, c2)


def resolver_discrepancia_com_supervisor(
    c1: dict[str, Any], c2: dict[str, Any], c3: dict[str, Any]
) -> dict[str, Any]:
    return _enem_default.aplicar_arbitragem(c1, c2, c3)
