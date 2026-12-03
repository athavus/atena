from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

API_ROOT = Path(__file__).resolve().parents[2]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from worker.agents.providers import (
    AllProvidersUnavailableError,
    CircuitBreaker,
    CircuitState,
    ResilientLLMRouter,
)


class _DummyResult:
    def __init__(self, value: str) -> None:
        self.value = value

    @classmethod
    def model_validate(cls, data: Any) -> _DummyResult:
        if isinstance(data, cls):
            return data
        if isinstance(data, dict):
            return cls(str(data["value"]))
        return cls(str(data))


class _FakePrompt:
    def __or__(self, runnable: Any) -> Any:
        return runnable


class _FakeStructuredRunnable:
    def __init__(self, behavior: Any) -> None:
        self._behavior = behavior

    async def ainvoke(self, payload: dict[str, Any]) -> Any:
        return await self._behavior(payload)


class _FakeChatModel:
    def __init__(self, behavior: Any) -> None:
        self._behavior = behavior

    def with_structured_output(self, schema: type[Any]) -> _FakeStructuredRunnable:
        return _FakeStructuredRunnable(self._behavior)


class _FakeProvider:
    def __init__(self, name: str, behavior: Any, configured: bool = True) -> None:
        self.name = name
        self._behavior = behavior
        self._configured = configured
        self.calls = 0

    def is_configured(self) -> bool:
        return self._configured

    def build_chat_model(self, temperature: float, json_mode: bool) -> Any:
        async def _wrapped(payload: dict[str, Any]) -> Any:
            self.calls += 1
            return await self._behavior(payload)

        return _FakeChatModel(_wrapped)


def test_circuit_breaker_lifecycle() -> None:
    now = [100.0]

    def fake_monotonic() -> float:
        return now[0]

    with patch("worker.agents.providers.time.monotonic", side_effect=fake_monotonic):
        breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=10.0)
        assert breaker.state == CircuitState.CLOSED
        assert breaker.can_execute() is True

        breaker.record_failure()
        breaker.record_failure()
        assert breaker.state == CircuitState.CLOSED
        assert breaker.can_execute() is True

        breaker.record_failure()
        assert breaker.state == CircuitState.OPEN
        assert breaker.can_execute() is False

        # Antes do timeout continua bloqueado
        now[0] = 109.0
        assert breaker.can_execute() is False
        assert breaker.state == CircuitState.OPEN

        # Após recovery_timeout vai para HALF_OPEN e fecha no sucesso
        now[0] = 110.0
        assert breaker.can_execute() is True
        assert breaker.state == CircuitState.HALF_OPEN

        breaker.record_success()
        assert breaker.state == CircuitState.CLOSED
        assert breaker.failure_count == 0
        assert breaker.can_execute() is True

        # Em HALF_OPEN, nova falha reabre imediatamente
        for _ in range(3):
            breaker.record_failure()
        now[0] = 125.0
        assert breaker.can_execute() is True
        assert breaker.state == CircuitState.HALF_OPEN
        breaker.record_failure()
        assert breaker.state == CircuitState.OPEN
        assert breaker.can_execute() is False


def test_router_failover_and_opens_breaker() -> None:
    async def fail_behavior(payload: dict[str, Any]) -> Any:
        raise RuntimeError("provedor 1 indisponível")

    async def ok_behavior(payload: dict[str, Any]) -> Any:
        return {"value": f"ok:{payload['item']}"}

    p1 = _FakeProvider("google", fail_behavior)
    p2 = _FakeProvider("openai", ok_behavior)

    router = ResilientLLMRouter(
        providers=[p1, p2],
        failure_threshold=1,
        recovery_timeout=60.0,
    )

    res1 = asyncio.run(
        router.ainvoke_structured(_FakePrompt(), _DummyResult, {"item": "1"}, temperature=0.1)
    )
    assert res1.value == "ok:1"
    assert p1.calls == 1
    assert p2.calls == 1
    assert router.breakers["google"].state == CircuitState.OPEN
    assert router.breakers["openai"].state == CircuitState.CLOSED

    # Na segunda chamada, provedor 1 já está OPEN e é pulado sem nova invocação
    res2 = asyncio.run(
        router.ainvoke_structured(_FakePrompt(), _DummyResult, {"item": "2"}, temperature=0.1)
    )
    assert res2.value == "ok:2"
    assert p1.calls == 1
    assert p2.calls == 2


def test_router_raises_when_all_providers_fail_or_open() -> None:
    async def fail_behavior(payload: dict[str, Any]) -> Any:
        raise RuntimeError("erro de rede")

    p1 = _FakeProvider("google", fail_behavior)
    p2 = _FakeProvider("openai", fail_behavior)

    router = ResilientLLMRouter(
        providers=[p1, p2],
        failure_threshold=1,
        recovery_timeout=60.0,
    )

    # 1ª chamada: ambos falham -> abre os dois breakers e lança erro
    try:
        asyncio.run(router.ainvoke_structured(_FakePrompt(), _DummyResult, {}, temperature=0.2))
        raise AssertionError("Era esperado AllProvidersUnavailableError")
    except AllProvidersUnavailableError:
        pass

    assert p1.calls == 1
    assert p2.calls == 1
    assert router.breakers["google"].state == CircuitState.OPEN
    assert router.breakers["openai"].state == CircuitState.OPEN

    # 2ª chamada: ambos OPEN -> lança imediatamente sem chamar nenhum provedor
    try:
        asyncio.run(router.ainvoke_structured(_FakePrompt(), _DummyResult, {}, temperature=0.2))
        raise AssertionError("Era esperado AllProvidersUnavailableError")
    except AllProvidersUnavailableError:
        pass

    assert p1.calls == 1
    assert p2.calls == 1


def test_router_rate_limit_short_backoff_and_failover() -> None:
    class RateLimitError(Exception):
        status_code = 429

    sleep_calls: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    async def rate_limited(payload: dict[str, Any]) -> Any:
        raise RateLimitError("429 too many requests")

    async def ok_behavior(payload: dict[str, Any]) -> Any:
        return _DummyResult("fallback-ok")

    p1 = _FakeProvider("google", rate_limited)
    p2 = _FakeProvider("perplexity", ok_behavior)

    router = ResilientLLMRouter(
        providers=[p1, p2],
        failure_threshold=2,
        recovery_timeout=60.0,
    )

    with patch("worker.agents.providers.asyncio.sleep", side_effect=fake_sleep):
        result = asyncio.run(
            router.ainvoke_structured(
                _FakePrompt(),
                _DummyResult,
                {},
                temperature=0.2,
                max_attempts_per_provider=2,
            )
        )

    assert result.value == "fallback-ok"
    assert p1.calls == 2
    assert p2.calls == 1
    assert sleep_calls == [1.0]


if __name__ == "__main__":
    test_circuit_breaker_lifecycle()
    test_router_failover_and_opens_breaker()
    test_router_raises_when_all_providers_fail_or_open()
    test_router_rate_limit_short_backoff_and_failover()
    print("4/4 provider tests passed")
