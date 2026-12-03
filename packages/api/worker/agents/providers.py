from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Sequence
from enum import Enum
from typing import TYPE_CHECKING, Any, Protocol, TypeVar

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel
    from langchain_core.prompts import ChatPromptTemplate

logger = logging.getLogger(__name__)

T = TypeVar("T")

_PROVIDER_ALIASES: dict[str, str] = {
    "gemini": "google",
}


class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class AllProvidersUnavailableError(RuntimeError):
    """Lançada quando todos os provedores LLM falham ou estão com circuit breaker OPEN."""


class CircuitBreaker:
    """Circuit breaker simples por provedor para evitar retries em cascata."""

    def __init__(
        self,
        failure_threshold: int = 3,
        recovery_timeout: float = 60.0,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold deve ser >= 1.")
        if recovery_timeout < 0:
            raise ValueError("recovery_timeout deve ser >= 0.")

        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.state: CircuitState = CircuitState.CLOSED
        self.failure_count: int = 0
        self.opened_at: float | None = None

    def can_execute(self) -> bool:
        if self.state == CircuitState.CLOSED:
            return True
        if self.state == CircuitState.OPEN:
            if (
                self.opened_at is not None
                and (time.monotonic() - self.opened_at) >= self.recovery_timeout
            ):
                self.state = CircuitState.HALF_OPEN
                return True
            return False
        return True

    def record_success(self) -> None:
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.opened_at = None

    def record_failure(self) -> None:
        if self.state == CircuitState.HALF_OPEN:
            self.state = CircuitState.OPEN
            self.opened_at = time.monotonic()
            self.failure_count = self.failure_threshold
            return

        self.failure_count += 1
        if self.failure_count >= self.failure_threshold:
            self.state = CircuitState.OPEN
            self.opened_at = time.monotonic()


class LLMProviderStrategy(Protocol):
    name: str

    def is_configured(self) -> bool: ...

    def build_chat_model(
        self,
        temperature: float,
        json_mode: bool,
        model_override: str | None = None,
    ) -> BaseChatModel: ...


class GoogleGeminiProvider:
    """Estratégia para modelos Google Gemini via LangChain."""

    name: str = "google"

    def __init__(self, api_key: str | None, model: str) -> None:
        self.api_key = api_key
        self.model = model

    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    def build_chat_model(
        self,
        temperature: float,
        json_mode: bool = True,
        model_override: str | None = None,
    ) -> BaseChatModel:
        from langchain_google_genai import ChatGoogleGenerativeAI

        kwargs: dict[str, Any] = {}
        if json_mode:
            kwargs["response_mime_type"] = "application/json"

        is_vertex_express = bool(self.api_key and self.api_key.strip().startswith("AQ."))

        return ChatGoogleGenerativeAI(
            model=model_override or self.model,
            temperature=temperature,
            google_api_key=self.api_key,
            vertexai=is_vertex_express,
            max_output_tokens=4096,
            timeout=60.0,
            model_kwargs=kwargs,
        )


class OpenAICompatibleProvider:
    """Estratégia para provedores compatíveis com a API OpenAI (OpenAI, Perplexity)."""

    def __init__(
        self,
        name: str,
        api_key: str | None,
        model: str,
        base_url: str | None = None,
    ) -> None:
        self.name = name
        self.api_key = api_key
        self.model = model
        self.base_url = base_url

    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    def build_chat_model(
        self,
        temperature: float,
        json_mode: bool = True,
        model_override: str | None = None,
    ) -> BaseChatModel:
        from langchain_openai import ChatOpenAI

        kwargs: dict[str, Any] = {
            "model": model_override or self.model,
            "temperature": temperature,
            "api_key": self.api_key,
            "max_tokens": 4096,
            "timeout": 60.0,
        }
        if self.base_url:
            kwargs["base_url"] = self.base_url

        return ChatOpenAI(**kwargs)


def _normalize_provider_name(name: str) -> str:
    cleaned = name.strip().lower()
    return _PROVIDER_ALIASES.get(cleaned, cleaned)


def _is_rate_limit_error(exc: BaseException) -> bool:
    visited: set[int] = set()
    current: BaseException | None = exc

    for _ in range(4):
        if current is None or id(current) in visited:
            break
        visited.add(id(current))

        for cls in type(current).__mro__:
            cls_name = cls.__name__.lower()
            if (
                cls_name in {"resourceexhausted", "ratelimiterror", "toomanyrequests"}
                or "ratelimit" in cls_name
                or "resourceexhausted" in cls_name
            ):
                return True

        status_code = getattr(current, "status_code", None)
        code = getattr(current, "code", None)
        response_status = getattr(getattr(current, "response", None), "status_code", None)
        if 429 in (status_code, code, response_status):
            return True

        current = current.__cause__ or current.__context__

    return False


def _build_configured_providers_from_settings() -> tuple[list[LLMProviderStrategy], int, float]:
    from shared.config import settings

    catalog: dict[str, LLMProviderStrategy] = {
        "google": GoogleGeminiProvider(
            api_key=settings.GOOGLE_API_KEY,
            model=settings.LLM_MODEL,
        ),
        "openai": OpenAICompatibleProvider(
            name="openai",
            api_key=settings.OPENAI_API_KEY,
            model=settings.OPENAI_MODEL,
        ),
        "groq": OpenAICompatibleProvider(
            name="groq",
            api_key=settings.GROQ_API_KEY,
            model=settings.GROQ_MODEL,
            base_url="https://api.groq.com/openai/v1",
        ),
        "mistral": OpenAICompatibleProvider(
            name="mistral",
            api_key=settings.MISTRAL_API_KEY,
            model=settings.MISTRAL_MODEL,
            base_url="https://api.mistral.ai/v1",
        ),
        "openrouter": OpenAICompatibleProvider(
            name="openrouter",
            api_key=settings.OPENROUTER_API_KEY,
            model=settings.OPENROUTER_MODEL,
            base_url="https://openrouter.ai/api/v1",
        ),
        "perplexity": OpenAICompatibleProvider(
            name="perplexity",
            api_key=settings.PPLX_API_KEY,
            model=settings.PPLX_MODEL,
            base_url="https://api.perplexity.ai",
        ),
    }

    raw_order = [settings.LLM_PROVIDER] + settings.LLM_FALLBACK_ORDER.split(",")
    ordered_providers: list[LLMProviderStrategy] = []
    seen: set[str] = set()

    for raw_name in raw_order:
        if not raw_name or not raw_name.strip():
            continue
        name = _normalize_provider_name(raw_name)
        if name in seen:
            continue
        seen.add(name)

        strategy = catalog.get(name)
        if strategy is None:
            logger.warning("Provedor LLM desconhecido ignorado: %s", raw_name.strip())
            continue
        if strategy.is_configured():
            ordered_providers.append(strategy)

    return (
        ordered_providers,
        settings.CIRCUIT_BREAKER_THRESHOLD,
        float(settings.CIRCUIT_BREAKER_RECOVERY_SEC),
    )


class ResilientLLMRouter:
    """Roteador de LLMs com circuit breaker por provedor e failover automático."""

    def __init__(
        self,
        providers: Sequence[LLMProviderStrategy] | None = None,
        failure_threshold: int | None = None,
        recovery_timeout: float | None = None,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._recovery_timeout = recovery_timeout

        if providers is not None:
            threshold = 3 if failure_threshold is None else failure_threshold
            timeout = 60.0 if recovery_timeout is None else float(recovery_timeout)
            self._providers: list[LLMProviderStrategy] = [
                p for p in providers if p.is_configured()
            ]
            self._breakers: dict[str, CircuitBreaker] = {
                p.name: CircuitBreaker(failure_threshold=threshold, recovery_timeout=timeout)
                for p in self._providers
            }
            self._initialized = True
        else:
            self._providers = []
            self._breakers = {}
            self._initialized = False

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        providers, cfg_threshold, cfg_timeout = _build_configured_providers_from_settings()
        threshold = cfg_threshold if self._failure_threshold is None else self._failure_threshold
        timeout = (
            cfg_timeout if self._recovery_timeout is None else float(self._recovery_timeout)
        )
        self._providers = providers
        self._breakers = {
            p.name: CircuitBreaker(failure_threshold=threshold, recovery_timeout=timeout)
            for p in self._providers
        }
        self._initialized = True

    @property
    def providers(self) -> list[LLMProviderStrategy]:
        self._ensure_initialized()
        return self._providers

    @property
    def breakers(self) -> dict[str, CircuitBreaker]:
        self._ensure_initialized()
        return self._breakers

    async def ainvoke_structured(
        self,
        prompt: ChatPromptTemplate | Any,
        schema: type[T],
        payload: dict[str, Any],
        temperature: float = 0.2,
        max_attempts_per_provider: int = 2,
        model_override: str | None = None,
    ) -> T:
        if max_attempts_per_provider < 1:
            raise ValueError("max_attempts_per_provider deve ser >= 1.")

        self._ensure_initialized()
        if not self._providers:
            raise AllProvidersUnavailableError("Nenhum provedor LLM configurado.")

        errors: list[str] = []

        for provider in self._providers:
            breaker = self._breakers[provider.name]
            if not breaker.can_execute():
                logger.warning(
                    "Provedor %s ignorado (circuit breaker %s).",
                    provider.name,
                    breaker.state.value,
                )
                errors.append(f"{provider.name}: circuit breaker {breaker.state.value}")
                continue

            for attempt in range(max_attempts_per_provider):
                try:
                    llm = (
                        provider.build_chat_model(
                            temperature=temperature,
                            json_mode=True,
                            model_override=model_override,
                        )
                        if model_override
                        else provider.build_chat_model(temperature=temperature, json_mode=True)
                    )
                    structured_llm = llm.with_structured_output(schema)
                    chain = prompt | structured_llm
                    resultado = await chain.ainvoke(payload)

                    if isinstance(resultado, schema):
                        breaker.record_success()
                        return resultado
                    if hasattr(schema, "model_validate"):
                        validated = schema.model_validate(resultado)
                        breaker.record_success()
                        return validated

                    breaker.record_success()
                    return resultado
                except Exception as exc:
                    if _is_rate_limit_error(exc) and attempt < max_attempts_per_provider - 1:
                        wait_time = 1.0 if attempt == 0 else 2.0
                        logger.warning(
                            "Rate limit no provedor %s (%s/%s). Aguardando %.1fs...",
                            provider.name,
                            attempt + 1,
                            max_attempts_per_provider,
                            wait_time,
                        )
                        await asyncio.sleep(wait_time)
                        continue

                    breaker.record_failure()
                    logger.exception(
                        "Falha no provedor %s (%s). Realizando failover.",
                        provider.name,
                        type(exc).__name__,
                    )
                    errors.append(f"{provider.name}: {type(exc).__name__}: {exc}")
                    break

        raise AllProvidersUnavailableError(
            f"Todos os provedores LLM falharam ou estão indisponíveis: {'; '.join(errors)}"
        )


llm_router = ResilientLLMRouter()
