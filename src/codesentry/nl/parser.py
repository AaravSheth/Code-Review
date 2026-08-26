"""Parse a natural-language request into a structured, reviewable plan.

Deliberately deterministic. An LLM could do this, but making the *command
parser* depend on a network call and a non-deterministic model would mean the
same sentence sometimes scans a different set of files, and that a scan cannot
run offline or without an API key. So keyword and pattern matching does the work,
and the result is always shown back to the user as an explicit plan before
anything executes.

`nl/llm_fallback.py` handles the genuinely ambiguous remainder, and only when a
provider is configured.

Everything here maps onto flags the CLI already has, so NL input is a front-end
over the same engine rather than a second code path with its own behaviour.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from codesentry.models import Category, Severity
from codesentry.nl.resolver import Resolution, resolve_targets


class Action(str, Enum):
    SCAN = "scan"
    REVIEW_PR = "review_pr"
    EXPLAIN_RULE = "explain_rule"
    LIST_RULES = "list_rules"
    SERVE = "serve"
    SCAN_URL = "scan_url"
    SCAN_STAGED = "scan_staged"


#: Verb -> action. Ordered longest-first at match time so "explain rule" beats
#: the bare "explain".
_ACTION_PHRASES: tuple[tuple[str, Action], ...] = (
    (r"\bexplain\s+(?:the\s+)?rule\b", Action.EXPLAIN_RULE),
    (r"\bwhat\s+(?:is|does)\s+(?:the\s+)?rule\b", Action.EXPLAIN_RULE),
    (r"\bwhy\s+(?:is|did|does)\b.*\bflag", Action.EXPLAIN_RULE),
    (r"\bexplain\b", Action.EXPLAIN_RULE),
    (r"\blist\s+(?:all\s+)?(?:the\s+)?rules\b", Action.LIST_RULES),
    (r"\bshow\s+(?:me\s+)?(?:all\s+)?(?:the\s+)?rules\b", Action.LIST_RULES),
    (r"\bwhat\s+rules\b", Action.LIST_RULES),
    (r"\breview\s+(?:the\s+)?pr\b", Action.REVIEW_PR),
    (r"\breview\s+pull\s+request\b", Action.REVIEW_PR),
    (r"\bpull\s+request\s+#?\d+", Action.REVIEW_PR),
    (r"\bpr\s*#?\d+", Action.REVIEW_PR),
    (r"\bstart\s+(?:the\s+)?(?:dashboard|server|web|ui)\b", Action.SERVE),
    (r"\b(?:open|launch|run)\s+(?:the\s+)?dashboard\b", Action.SERVE),
    (r"\bserve\b", Action.SERVE),
    (r"\b(?:staged|uncommitted|unstaged|working\s+tree|working\s+copy)\s+changes?\b",
     Action.SCAN_STAGED),
    (r"\bwhat\s+(?:i|i've|i\s+have|im|i'm|i\s+am)\b[^.]{0,40}"
     r"\b(?:chang\w*|staged?|commit\w*|writ\w*|edit\w*)\b", Action.SCAN_STAGED),
    (r"\b(?:before|prior\s+to)\b[^.]{0,20}\bcommit\w*\b", Action.SCAN_STAGED),
    (r"\babout\s+to\s+(?:commit|push)\b", Action.SCAN_STAGED),
    (r"\bmy\s+(?:latest|last|recent|current)\s+changes?\b", Action.SCAN_STAGED),
    (r"\bwhat\s+changed\b", Action.SCAN_STAGED),
    (r"\b(?:the\s+)?diff\b", Action.SCAN_STAGED),
)

_CATEGORY_WORDS: tuple[tuple[str, Category], ...] = (
    (r"\bsecrets?\b|\bcredentials?\b|\bapi\s*keys?\b|\btokens?\b|\bpasswords?\b", Category.SECRET),
    (r"\bpii\b|\bpersonal\s+(?:data|information)\b|\bprivacy\b|\bgdpr\b", Category.PRIVACY),
    (r"\bsecurity\b|\bvulnerabilit|\binjection\b|\bxss\b|\bsqli?\b|\bcrypto\b", Category.SECURITY),
    (r"\bdependenc|\bpackages?\b|\bsupply\s+chain\b", Category.DEPENDENCY),
    (r"\bbugs?\b|\blogic\s+errors?\b|\bcorrectness\b", Category.BUG),
    (r"\bstyle\b|\bformatting\b|\blint", Category.STYLE),
    (r"\bmaintainab|\btech(?:nical)?\s+debt\b|\bcomplexity\b", Category.MAINTAINABILITY),
    (r"\bcommit\s+messages?\b|\bgit\s+history\b|\bdisclosure\b", Category.DISCLOSURE),
)

_SEVERITY_WORDS: tuple[tuple[str, Severity], ...] = (
    (r"\bcritical\s+only\b|\bonly\s+critical\b|\bcriticals?\b", Severity.CRITICAL),
    (r"\bhigh\s+(?:and\s+above|or\s+(?:higher|above))\b|\bhighs?\b|\bserious\b|\bsevere\b", Severity.HIGH),
    (r"\bmedium\b|\bmoderate\b", Severity.MEDIUM),
    (r"\blow\b|\bminor\b", Severity.LOW),
    (r"\beverything\b|\ball\s+findings\b|\binfo\b", Severity.INFO),
)

_FORMAT_WORDS: tuple[tuple[str, str], ...] = (
    (r"\bsarif\b", "sarif"),
    (r"\bmarkdown\b|\bmd\b|\bpr\s+comment\b", "markdown"),
    (r"\bjson\b", "json"),
    (r"\bconsole\b|\bterminal\b", "console"),
)

_RULE_ID = re.compile(r"\b([a-z][a-z0-9]*(?:\.[a-z0-9][a-z0-9\-]*)+)\b")
_PR_REF = re.compile(
    r"(?:(?P<slug>[\w.\-]+/[\w.\-]+)\s*)?(?:pull\s+request|pr)\s*#?\s*(?P<num>\d+)"
    r"|(?P<slug2>[\w.\-]+/[\w.\-]+)#(?P<num2>\d+)"
    r"|github\.com/(?P<slug3>[\w.\-]+/[\w.\-]+)/pull/(?P<num3>\d+)",
    re.IGNORECASE,
)
_URL = re.compile(
    r"\b(?:https?://)?(?:www\.)?"
    r"(github\.com|gitlab\.com|bitbucket\.org|codeberg\.org|git\.sr\.ht)"
    r"/[\w.\-]+/[\w.\-]+",
    re.IGNORECASE,
)


@dataclass
class Intent:
    """A structured, executable plan derived from a sentence."""

    action: Action = Action.SCAN
    raw_text: str = ""

    paths: list[Path] = field(default_factory=list)
    url: str | None = None
    pr_slug: str | None = None
    pr_number: int | None = None
    rule_id: str | None = None

    min_severity: Severity | None = None
    categories: set[Category] = field(default_factory=set)
    fail_on: Severity | None = None
    output_format: str | None = None

    include_static: bool | None = None
    include_history: bool | None = None
    include_llm: bool | None = None
    post_comment: bool = False

    unresolved: list[str] = field(default_factory=list)
    reasons: dict[str, str] = field(default_factory=dict)
    scope_is_whole_repo: bool = False
    #: 0.0-1.0. Below `AMBIGUOUS_BELOW` the caller should confirm before running.
    confidence: float = 1.0
    notes: list[str] = field(default_factory=list)

    AMBIGUOUS_BELOW = 0.5

    @property
    def is_ambiguous(self) -> bool:
        return self.confidence < self.AMBIGUOUS_BELOW

    def describe(self) -> str:
        """A human-readable plan, shown before execution."""
        lines: list[str] = []
        if self.action is Action.EXPLAIN_RULE:
            lines.append(f"Explain rule: {self.rule_id or '(none identified)'}")
        elif self.action is Action.LIST_RULES:
            lines.append("List every detection rule")
        elif self.action is Action.SERVE:
            lines.append("Start the web dashboard")
        elif self.action is Action.REVIEW_PR:
            lines.append(f"Review pull request {self.pr_slug}#{self.pr_number}")
            if self.post_comment:
                lines.append("Post the report as a PR comment")
        elif self.action is Action.SCAN_URL:
            lines.append(f"Scan remote repository: {self.url}")
        elif self.action is Action.SCAN_STAGED:
            lines.append("Scan staged / uncommitted changes")
        elif self.scope_is_whole_repo:
            lines.append("Scan the whole repository")
        else:
            lines.append(f"Scan {len(self.paths)} file(s)")

        if self.categories:
            lines.append("Focus: " + ", ".join(sorted(c.value for c in self.categories)))
        if self.min_severity:
            lines.append(f"Minimum severity: {self.min_severity.value}")
        if self.fail_on:
            lines.append(f"Fail the run at: {self.fail_on.value}")
        if self.output_format:
            lines.append(f"Output: {self.output_format}")

        toggles = [
            (self.include_static, "static analysers"),
            (self.include_history, "git history"),
            (self.include_llm, "LLM pass"),
        ]
        for value, label in toggles:
            if value is False:
                lines.append(f"Skip {label}")
            elif value is True:
                lines.append(f"Include {label}")

        if self.unresolved:
            lines.append("Could not resolve: " + ", ".join(self.unresolved))
        return "\n".join(f"  - {line}" for line in lines)


def _match_action(text: str) -> tuple[Action, float]:
    for pattern, action in _ACTION_PHRASES:
        if re.search(pattern, text, re.IGNORECASE):
            return action, 1.0
    # No explicit verb. Scanning is the overwhelmingly common intent, but say so.
    return Action.SCAN, 0.75


def _negated(text: str, subject: str) -> bool:
    """True when the request asks to skip `subject`.

    Looks for a negation within a short window before the subject, so "without
    the LLM" and "don't run static tools" are caught but "run static tools and
    do not post a comment" does not disable the static tools.
    """
    for match in re.finditer(subject, text, re.IGNORECASE):
        window = text[max(0, match.start() - 40) : match.start()]
        if re.search(r"\b(?:no|not|non|without|skip|exclude|don'?t|do\s+not|omit|never)\b",
                     window, re.IGNORECASE):
            return True
    return False


def _affirmed(text: str, subject: str) -> bool:
    for match in re.finditer(subject, text, re.IGNORECASE):
        window = text[max(0, match.start() - 30) : match.start()]
        if re.search(r"\b(?:with|include|also|using|use|run|plus|and)\b", window, re.IGNORECASE):
            return True
    return False


def parse(text: str, root: Path | None = None) -> Intent:
    """Parse `text` into an `Intent`. Never raises."""
    raw = (text or "").strip()
    root = (root or Path.cwd()).resolve()
    intent = Intent(raw_text=raw)

    if not raw:
        intent.confidence = 0.0
        intent.notes.append("Empty request.")
        return intent

    action, action_confidence = _match_action(raw)
    intent.action = action
    intent.confidence = action_confidence

    # --- pull request -------------------------------------------------------
    pr = _PR_REF.search(raw)
    if pr:
        slug = pr.group("slug") or pr.group("slug2") or pr.group("slug3")
        number = pr.group("num") or pr.group("num2") or pr.group("num3")
        if number:
            intent.pr_number = int(number)
            intent.pr_slug = slug
            intent.action = Action.REVIEW_PR
            intent.confidence = 1.0 if slug else 0.6
            if not slug:
                intent.notes.append(
                    "No owner/repo given for the pull request; "
                    "it will be inferred from the local git remote."
                )

    # --- remote repository URL ---------------------------------------------
    if intent.action not in {Action.REVIEW_PR, Action.EXPLAIN_RULE}:
        url = _URL.search(raw)
        if url and "/pull/" not in url.group(0):
            intent.url = url.group(0)
            intent.action = Action.SCAN_URL
            intent.confidence = 1.0

    # --- rule id ------------------------------------------------------------
    if intent.action is Action.EXPLAIN_RULE:
        # Prefer a token that looks like a real rule id over any other dotted word.
        for candidate in _RULE_ID.findall(raw):
            if _is_known_rule(candidate):
                intent.rule_id = candidate
                intent.confidence = 1.0
                break
        else:
            dotted = [c for c in _RULE_ID.findall(raw) if not c.endswith(
                (".py", ".js", ".ts", ".md", ".json", ".yml", ".yaml", ".toml")
            )]
            if dotted:
                intent.rule_id = dotted[0]
                intent.confidence = 0.6
                intent.notes.append(f"{dotted[0]!r} is not a known rule id.")
            else:
                intent.confidence = 0.3
                intent.notes.append("No rule id found in the request.")

    # --- categories ---------------------------------------------------------
    for pattern, category in _CATEGORY_WORDS:
        if re.search(pattern, raw, re.IGNORECASE):
            intent.categories.add(category)

    # --- severity -----------------------------------------------------------
    for pattern, severity in _SEVERITY_WORDS:
        if re.search(pattern, raw, re.IGNORECASE):
            intent.min_severity = severity
            break

    fail = re.search(
        r"\b(?:fail|block|gate|reject|break)\b[^.]{0,30}?"
        r"\b(critical|high|medium|low|info)\b",
        raw,
        re.IGNORECASE,
    )
    if fail:
        intent.fail_on = Severity(fail.group(1).lower())

    # --- output format ------------------------------------------------------
    for pattern, fmt in _FORMAT_WORDS:
        if re.search(pattern, raw, re.IGNORECASE):
            intent.output_format = fmt
            break

    # --- analyser toggles ---------------------------------------------------
    static_subject = r"\b(?:static(?:\s+(?:tools?|analy[sz]ers?))?|ruff|bandit|semgrep|lint\w*)\b"
    history_subject = r"\b(?:git\s+history|history|commits?|commit\s+messages?)\b"
    llm_subject = r"\b(?:llm|ai|model|language\s+model|gpt|claude)\b"

    if _negated(raw, static_subject):
        intent.include_static = False
    elif _affirmed(raw, static_subject):
        intent.include_static = True

    if _negated(raw, history_subject):
        intent.include_history = False
    elif _affirmed(raw, history_subject):
        intent.include_history = True

    if _negated(raw, llm_subject):
        intent.include_llm = False
    elif _affirmed(raw, llm_subject):
        intent.include_llm = True

    if re.search(r"\b(?:quick|fast|fastest|quickly|speedy)\b", raw, re.IGNORECASE):
        # "quick scan" means skip the slow passes unless explicitly asked for.
        if intent.include_static is None:
            intent.include_static = False
        if intent.include_llm is None:
            intent.include_llm = False
        intent.notes.append("Interpreted 'quick' as skipping static tools and the LLM pass.")

    if re.search(r"\b(?:deep|thorough|full|complete|exhaustive|everything)\b", raw, re.IGNORECASE):
        if intent.include_static is None:
            intent.include_static = True
        if intent.include_history is None:
            intent.include_history = True

    if re.search(r"\b(?:post|leave|add|write)\b[^.]{0,20}\bcomment\b", raw, re.IGNORECASE):
        intent.post_comment = True

    # --- targets ------------------------------------------------------------
    # Only a plain scan needs target resolution. For a staged/diff review the git
    # diff defines the scope, and for a PR or URL the remote does.
    if intent.action is Action.SCAN:
        resolution = resolve_targets(raw, root)
        _apply_resolution(intent, resolution, root)

    return intent


def _apply_resolution(intent: Intent, resolution: Resolution, root: Path) -> None:
    intent.paths = resolution.paths
    intent.unresolved = resolution.unresolved
    intent.reasons = resolution.reasons

    if resolution.used_default:
        intent.scope_is_whole_repo = True
        intent.paths = [root]
        intent.notes.append("No specific files named, so the whole repository is in scope.")
    elif not resolution.paths and resolution.unresolved:
        intent.confidence = min(intent.confidence, 0.25)
        intent.notes.append(
            "None of the named targets exist: " + ", ".join(resolution.unresolved)
        )
    elif resolution.unresolved:
        intent.confidence = min(intent.confidence, 0.7)


def _is_known_rule(rule_id: str) -> bool:
    try:
        from codesentry.analyzers.insecure_patterns import RULES
        from codesentry.analyzers.secrets import PROVIDER_RULES
    except ImportError:  # pragma: no cover
        return False
    return any(r.rule_id == rule_id for r in RULES) or any(
        r.rule_id == rule_id for r in PROVIDER_RULES
    )
