"""Provider-agnostic LLM client.

Two properties matter more than which provider is used:

**The LLM is optional.** If no API key is configured the scanner still runs every
deterministic analyser and produces a complete report. The LLM adds reasoning about
logic bugs; it is never the only thing detecting a vulnerability. This also means
the hosted dashboard works for anyone, with or without a key.

**Model output is untrusted.** A reply is parsed as strict JSON and validated
field by field into `Finding` objects. Anything unparseable, any unknown severity,
any prose outside the schema is discarded rather than surfaced. This is OWASP
LLM05 (improper output handling): the model's response is data, and it never
reaches a shell, an eval, or a template unescaped.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, Protocol

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from codesentry.llm.prompts import SYSTEM_PROMPT, build_review_prompt
from codesentry.models import Category, Confidence, Finding, Severity, SourceFile
from codesentry.security.redaction import redact

logger = logging.getLogger(__name__)

Provider = Literal["openai", "anthropic", "gemini", "groq", "none"]

_TIMEOUT = httpx.Timeout(connect=10.0, read=90.0, write=15.0, pool=10.0)

_VALID_SEVERITIES = {s.value for s in Severity}
_VALID_CATEGORIES = {c.value for c in Category}
_VALID_CONFIDENCE = {"high", "medium", "low"}

_MAX_FINDINGS_PER_CALL = 40

#: Default model per provider.
#:
#: Model ids drift, and a dead id produces an opaque 404 from the provider. Two
#: things guard against that: these defaults are overridable per provider via the
#: environment, and `codesentry llm-check` calls each configured provider for real
#: so a stale id is reported as a clear error instead of silently disabling the
#: LLM pass.
#:
#: Default model per provider.
#:
#: Gemini deliberately uses the `-latest` ALIAS rather than a pinned version.
#: Google retires pinned ids for new users and returns 404 with a message naming
#: the replacement, which silently disables the LLM pass. `gemini-2.5-flash-lite`
#: was hardcoded here and had already been retired. The alias tracks forward, so
#: a retirement stops being an outage.
#:
#: Groq's llama-3.x ids were shut down 2026-08-16; gpt-oss-120b is the official
#: replacement. Groq has no `-latest` alias, so this one is pinned and
#: `codesentry llm-check` is how you find out it has moved.
DEFAULT_MODELS: dict[str, str] = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-latest",
    "gemini": "gemini-flash-lite-latest",
    "groq": "openai/gpt-oss-120b",
    "none": "none",
}


class LlmError(RuntimeError):
    """Raised when the provider cannot be reached or returns an unusable reply."""


@dataclass(frozen=True)
class LlmConfig:
    provider: Provider = "none"
    api_key: str | None = None
    model: str | None = None
    max_output_tokens: int = 4096
    temperature: float = 0.0

    @property
    def enabled(self) -> bool:
        return self.provider != "none" and bool(self.api_key)

    def resolved_model(self) -> str:
        if self.model:
            return self.model
        return DEFAULT_MODELS[self.provider]


def _raise_for_status(response: httpx.Response, cfg: LlmConfig) -> None:
    """Turn an HTTP error into an `LlmError` carrying the provider's own message.

    `response.raise_for_status()` produces "Client error '400 Bad Request' for url
    ..." and nothing else, which is useless for diagnosis: a 400 could be a retired
    model, an unsupported parameter, or a malformed request, and the provider
    already tells you which in the response body. Surfacing that body is the
    difference between a five-second fix and an afternoon of guessing.

    The body is redacted before use, since an echoed request can contain the
    prompt, and the API key is never part of the message.
    """
    if response.status_code < 400:
        return

    detail = ""
    try:
        payload = response.json()
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict):
                detail = str(error.get("message") or error.get("code") or "")
            elif isinstance(error, str):
                detail = error
            if not detail:
                detail = str(payload.get("message") or "")
    except ValueError:
        detail = response.text[:300]

    detail = redact(detail).strip()
    hint = ""
    if response.status_code == 404:
        hint = f" (model {cfg.resolved_model()!r} may have been retired)"
    elif response.status_code == 401:
        hint = " (check the API key)"
    elif response.status_code == 429:
        hint = " (rate limit or quota exhausted)"

    raise LlmError(
        f"{cfg.provider} HTTP {response.status_code}{hint}: {detail or 'no detail returned'}"
    )


class _Transport(Protocol):
    def complete(self, system: str, user: str, cfg: LlmConfig) -> str: ...


#: Models that reason before answering, where the reasoning shares the output
#: token budget with the answer.
_REASONING_MODELS: Final = ("gpt-oss", "o1", "o3", "o4", "qwen3", "deepseek-r1")


class _OpenAiCompatible:
    """OpenAI and Groq share the chat-completions shape."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    def complete(self, system: str, user: str, cfg: LlmConfig) -> str:
        model = cfg.resolved_model()
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": cfg.temperature,
            "max_tokens": cfg.max_output_tokens,
            "response_format": {"type": "json_object"},
        }

        # Reasoning models spend the output budget thinking before they answer. With
        # JSON mode on, a budget consumed entirely by reasoning yields an EMPTY
        # generation, and the provider then rejects the request with
        # `json_validate_failed` -- an error that looks like a bad prompt but is
        # really a budget problem. Capping reasoning effort leaves room for the
        # answer and keeps the failure mode out of the way.
        #
        # This is also the right setting on merit: the deterministic analysers
        # supply the evidence, so the model is doing classification, not deep
        # multi-step reasoning.
        if any(marker in model.lower() for marker in _REASONING_MODELS):
            payload["reasoning_effort"] = "low"
        with httpx.Client(timeout=_TIMEOUT) as client:
            response = client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {cfg.api_key}"},
                json=payload,
            )
            _raise_for_status(response, cfg)
            data = response.json()

        choices = data.get("choices") or []
        if not choices:
            raise LlmError("provider returned no choices")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            # Reasoning models can return an empty content with the answer in a
            # separate field. Treat it as a failure so the chain falls through
            # rather than silently reporting "no findings".
            reason = choices[0].get("finish_reason")
            raise LlmError(f"provider returned empty content (finish_reason={reason})")
        return content


class _Anthropic:
    def complete(self, system: str, user: str, cfg: LlmConfig) -> str:
        payload = {
            "model": cfg.resolved_model(),
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "max_tokens": cfg.max_output_tokens,
            "temperature": cfg.temperature,
        }
        with httpx.Client(timeout=_TIMEOUT) as client:
            response = client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": cfg.api_key or "",
                    "anthropic-version": "2023-06-01",
                },
                json=payload,
            )
            _raise_for_status(response, cfg)
            data = response.json()
        return "".join(
            block.get("text", "") for block in data.get("content", []) if block.get("type") == "text"
        )


class _Gemini:
    def complete(self, system: str, user: str, cfg: LlmConfig) -> str:
        model = cfg.resolved_model()
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": cfg.temperature,
                "maxOutputTokens": cfg.max_output_tokens,
                "responseMimeType": "application/json",
            },
        }
        with httpx.Client(timeout=_TIMEOUT) as client:
            response = client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": cfg.api_key or ""},
                json=payload,
            )
            _raise_for_status(response, cfg)
            data = response.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return ""

        # A candidate can legitimately arrive with no `parts`: the newer thinking
        # models spend the whole output budget reasoning and return only a
        # finishReason. Indexing into parts blindly raises KeyError there, which
        # would surface as a crash instead of an empty answer, so walk every
        # candidate and tolerate missing keys throughout.
        chunks: list[str] = []
        for candidate in candidates:
            content = candidate.get("content") or {}
            for part in content.get("parts") or []:
                text = part.get("text")
                if isinstance(text, str):
                    chunks.append(text)
            if chunks:
                break

        if not chunks:
            reason = candidates[0].get("finishReason")
            if reason and reason != "STOP":
                # Surfaced as an LlmError so the chain falls through to the next
                # provider rather than treating a truncated reply as "no findings".
                raise LlmError(f"gemini returned no text (finishReason={reason})")
        return "".join(chunks)


def _transport_for(provider: Provider) -> _Transport:
    if provider == "openai":
        return _OpenAiCompatible("https://api.openai.com/v1")
    if provider == "groq":
        return _OpenAiCompatible("https://api.groq.com/openai/v1")
    if provider == "anthropic":
        return _Anthropic()
    if provider == "gemini":
        return _Gemini()
    raise LlmError(f"provider {provider!r} has no transport")


class LlmReviewer:
    """Optional LLM pass over source files, with provider fallback.

    Accepts an ordered chain of providers and uses the first that answers. This
    exists because the intended setup is two *free* tiers (Gemini, then Groq), and
    free tiers rate-limit aggressively: a 429 on the primary is an expected
    condition, not an error. Falling through to the second provider turns that into
    a non-event instead of a silently skipped LLM pass.

    Failure is never fatal. The deterministic analysers carry the review, so if
    every provider is exhausted the scan still completes with full pattern, secret,
    PII and history coverage — only the LLM commentary is missing.
    """

    def __init__(self, config: LlmConfig | Sequence[LlmConfig]) -> None:
        chain = [config] if isinstance(config, LlmConfig) else list(config)
        self.chain = [c for c in chain if c.enabled]
        #: Kept so callers can report which provider actually answered.
        self.used_provider: str | None = None
        self.attempts: list[str] = []

    @property
    def config(self) -> LlmConfig:
        """The primary provider. Retained for backwards compatibility."""
        return self.chain[0] if self.chain else LlmConfig(provider="none")

    @property
    def enabled(self) -> bool:
        return bool(self.chain)

    def review(self, files: list[SourceFile]) -> tuple[list[Finding], list[str]]:
        """Return (findings, injection_signals). Never raises."""
        if not self.enabled or not files:
            return [], []

        prompt, signals = build_review_prompt(files)
        if not prompt.strip():
            return [], signals

        for config in self.chain:
            try:
                raw = self._complete(prompt, config)
            except Exception as exc:  # noqa: BLE001 - LLM is best-effort by design
                # redact(): a provider error can echo back part of the request body.
                # Keep the provider's own message, not just the exception class.
                # "gemini: HTTPStatusError" is unactionable; "gemini HTTP 429:
                # quota exceeded" tells you exactly what to do.
                reason = redact(str(exc)).replace("\n", " ").strip()[:220]
                if not reason:
                    reason = type(exc).__name__
                logger.warning(
                    "LLM provider %s unavailable, trying next: %s", config.provider, reason
                )
                self.attempts.append(f"{config.provider}: {reason}")
                continue

            findings = self._parse(raw, files)
            self.used_provider = config.provider
            return findings, signals

        logger.warning("every LLM provider failed: %s", "; ".join(self.attempts))
        return [], signals

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.TransportError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        reraise=True,
    )
    def _complete(self, prompt: str, config: LlmConfig) -> str:
        """Call one provider.

        Only transport-level errors are retried. An HTTP status error is not:
        a 429 or a 404 on a retired model id will not fix itself, and burning
        three attempts on it just delays the fallback to the next provider.
        """
        transport = _transport_for(config.provider)
        return transport.complete(SYSTEM_PROMPT, prompt, config)

    def _parse(self, raw: str, files: list[SourceFile]) -> list[Finding]:
        """Strictly validate the model's reply. Anything off-schema is dropped."""
        payload = _extract_json(raw)
        if payload is None:
            logger.warning("LLM returned no parseable JSON; discarding reply")
            return []

        raw_findings = payload.get("findings")
        if not isinstance(raw_findings, list):
            return []

        known_paths = {f.path for f in files}
        by_path = {f.path: f for f in files}
        findings: list[Finding] = []

        for item in raw_findings[:_MAX_FINDINGS_PER_CALL]:
            if not isinstance(item, dict):
                continue
            finding = _coerce_finding(item, known_paths, by_path)
            if finding is not None:
                findings.append(finding)
        return findings


def _extract_json(raw: str) -> dict[str, Any] | None:
    text = (raw or "").strip()
    if not text:
        return None
    # Strip a markdown fence if the model added one despite instructions.
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            return None
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return parsed if isinstance(parsed, dict) else None


def _coerce_finding(
    item: dict[str, Any], known_paths: set[str], by_path: dict[str, SourceFile]
) -> Finding | None:
    """Build a `Finding` only if every field validates. Otherwise drop it."""
    title = str(item.get("title") or "").strip()
    message = str(item.get("message") or "").strip()
    if not title or not message:
        return None

    severity_raw = str(item.get("severity") or "").lower().strip()
    if severity_raw not in _VALID_SEVERITIES:
        severity_raw = Severity.LOW.value

    category_raw = str(item.get("category") or "").lower().strip()
    if category_raw == "performance":
        category_raw = Category.MAINTAINABILITY.value
    if category_raw not in _VALID_CATEGORIES:
        category_raw = Category.BUG.value

    confidence_raw = str(item.get("confidence") or "").lower().strip()
    confidence: Confidence = (
        confidence_raw if confidence_raw in _VALID_CONFIDENCE else "low"  # type: ignore[assignment]
    )

    # A hallucinated path is a strong signal the finding is invented.
    path = item.get("file")
    file_path = str(path) if path else None
    if file_path and file_path not in known_paths:
        matches = [p for p in known_paths if p.endswith(file_path) or file_path.endswith(p)]
        if len(matches) != 1:
            return None
        file_path = matches[0]

    line: int | None = None
    raw_line = item.get("line")
    if isinstance(raw_line, int) and raw_line > 0:
        line = raw_line
    elif isinstance(raw_line, str) and raw_line.isdigit() and int(raw_line) > 0:
        line = int(raw_line)

    # Drop a line number beyond the file's length, and honour diff-mode scope.
    if file_path and line is not None:
        source = by_path.get(file_path)
        if source is not None:
            total = source.content.count("\n") + 1
            if line > total:
                line = None
            elif not source.can_report(line):
                return None

    rule_id = str(item.get("rule_id") or "llm.finding").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._\-]{0,60}", rule_id):
        rule_id = "llm.finding"
    if not rule_id.startswith("llm."):
        rule_id = f"llm.{rule_id}"

    suggestion = item.get("suggestion")

    return Finding(
        rule_id=rule_id,
        title=redact(title)[:160],
        message=redact(message)[:2000],
        severity=Severity(severity_raw),
        category=Category(category_raw),
        confidence=confidence,
        file=file_path,
        line=line,
        analyzer="llm-reviewer",
        suggestion=redact(str(suggestion))[:800] if suggestion else None,
    )
