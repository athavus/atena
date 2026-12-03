from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class RedacaoStatusEnum(str, Enum):
    PENDENTE = "PENDENTE"
    PROCESSANDO = "PROCESSANDO"
    CONCLUIDO = "CONCLUIDO"
    ERRO = "ERRO"


class RedacaoCreate(BaseModel):
    tema: str = Field(..., min_length=5, max_length=200)
    texto_redacao: str = Field(..., min_length=300, max_length=5000)


class UserCreate(BaseModel):
    email: str
    password: str
    name: str | None = None


class User(BaseModel):
    id: int
    email: str
    name: str | None = None

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    email: str | None = None


class RedacaoStatus(BaseModel):
    id: int
    status: RedacaoStatusEnum
    message: str


class RedacaoResult(BaseModel):
    id: int
    status: RedacaoStatusEnum
    tema: str
    resultado_json: dict[str, Any] | None

    model_config = ConfigDict(from_attributes=True)


NotaCompetenciaEnem = Literal[0, 40, 80, 120, 160, 200]


class AvaliacaoCompetencia(BaseModel):
    competencia: Literal[1, 2, 3, 4, 5] = Field(description="Número da competência (1 a 5)")
    trechos_citados: list[str] = Field(
        default_factory=list,
        description="1 a 3 trechos literais curtos da redação que fundamentam a nota atribuída",
    )
    analise_critica: str = Field(
        description="Pontos fortes, evidências do texto e melhorias em formato '- <melhoria>'."
    )
    nota: NotaCompetenciaEnem = Field(description="Nota oficial ENEM: 0, 40, 80, 120, 160 ou 200")
    justificativa: str = Field(
        description="Justificativa contrastiva de fronteira (por que esta nota e não a adjacente)."
    )


class TriagemEvidencias(BaseModel):
    fuga_total_tema: bool = Field(description="True apenas se fugir completamente ao tema proposto")
    tangenciamento_tema: bool = Field(
        description="True se abordar apenas o assunto geral sem atender ao recorte específico do tema"
    )
    nao_dissertativo: bool = Field(description="True se não for texto dissertativo-argumentativo")
    violacao_direitos_humanos: bool = Field(
        description="True se a proposta de intervenção violar direitos humanos"
    )
    motivo_anulacao: str | None = Field(
        default=None, description="Motivo objetivo se fuga_total_tema ou nao_dissertativo for True"
    )
    desvios_c1: list[str] = Field(description="Lista concisa dos desvios gramaticais/sintáticos reais encontrados")
    estrutura_sintatica_c1: Literal["excelente", "boa", "regular", "deficitaria", "precaria"] = Field(
        description="Qualidade da estrutura sintática (períodos completos, pontuação estrutural)"
    )
    repertorios_c2: list[str] = Field(description="Repertórios socioculturais citados no texto")
    nivel_repertorio_c2: Literal[
        "legitimado_produtivo", "legitimado_nao_produtivo", "senso_comum_ou_motivadores"
    ] = Field(description="Classificação oficial do melhor repertório sociocultural do texto")
    tese_e_argumentos_c3: str = Field(description="Resumo da tese, projeto de texto e eventuais lacunas argumentativas")
    conectivos_c4: str = Field(description="Avaliação dos conectivos inter/intraparágrafos e repetições")
    operadores_interparagrafos_c4: int = Field(
        ge=0, description="Quantidade de parágrafos (após introdução) iniciados com operador argumentativo explícito"
    )
    elementos_c5: list[Literal["Agente", "Acao", "Meio", "Efeito", "Detalhamento"]] = Field(
        description="Elementos válidos e concretos presentes na proposta de intervenção"
    )


class AvaliacaoEspecialista(BaseModel):
    competencia: Literal[1, 2, 3, 4, 5] = Field(description="Número da competência (1 a 5)")
    nota: NotaCompetenciaEnem = Field(description="Nota oficial ENEM: 0, 40, 80, 120, 160 ou 200")
    confianca: Literal["alta", "media", "baixa"] = Field(description="Nível de confiança na nota atribuída")
    trechos_citados: list[str] = Field(
        default_factory=list,
        description="1 a 3 trechos literais curtos da redação que comprovam a nota",
    )
    analise_critica: str = Field(
        description="Pontos fortes, evidências literais e melhorias acionáveis iniciadas por '- '."
    )
    justificativa: str = Field(
        description="Raciocínio contrastivo de fronteira (por que esta nota e não a adjacente)."
    )
    fuga_total_tema: bool = Field(default=False, description="Usado na C2: True apenas se fugir totalmente ao tema")
    nao_dissertativo: bool = Field(default=False, description="Usado na C2: True apenas se não for dissertativo")
    violacao_direitos_humanos: bool = Field(
        default=False, description="Usado na C5: True apenas se a proposta violar direitos humanos"
    )
    elementos_c5: list[Literal["Agente", "Acao", "Meio", "Efeito", "Detalhamento"]] = Field(
        default_factory=list, description="Usado na C5: elementos válidos presentes na proposta"
    )


class AvaliacaoBancaCompleta(BaseModel):
    competencias: list[AvaliacaoCompetencia] = Field(min_length=5, max_length=5)
    comentarios_gerais: str = Field(description="Feedback geral curto e construtivo para o aluno")


class ProfileUpdate(BaseModel):
    name: str | None = None
