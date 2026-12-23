"""Единый реестр актуальных ИИ-моделей, пулов и цепочек фоллбэка Dual Agent Studio Pro."""

from __future__ import annotations

DEFAULT_ARCHITECT_MODEL = "gemini-4-neon-medium"
DEFAULT_WORKER_MODEL = "gemini-4-hydrogen-high"
DEFAULT_REVIEWER_MODEL = "gemini-4-carbon-medium"

DEFAULT_ARCHITECT_LABEL = "G4 Neon Med (Pro #4)"
DEFAULT_WORKER_LABEL = "G4 Hydrogen High (1-3)"
DEFAULT_REVIEWER_LABEL = "G4 Carbon Med (Pro #4)"

# Актуальные модели Antigravity CLI (подтверждены через `agy models`)
ACTIVE_AGY_MODELS: tuple[str, ...] = (
    # Gemini 4 Neon (Pro)
    "gemini-4-neon-xhigh",
    "gemini-4-neon-high",
    "gemini-4-neon-medium",
    "gemini-4-neon-low",
    # Gemini 4 Carbon (Pro)
    "gemini-4-carbon-high",
    "gemini-4-carbon-medium",
    "gemini-4-carbon-low",
    # Gemini Helium (новая линейка: Pro + рабочие слоты)
    "gemini-helium-xhigh",
    "gemini-helium-high",
    "gemini-helium-medium",
    "gemini-helium-low",
    # Gemini 4 Hydrogen (Jio 1-3 + Pro)
    "gemini-4-hydrogen-xhigh",
    "gemini-4-hydrogen-high",
    "gemini-4-hydrogen-medium",
    "gemini-4-hydrogen-low",
    # Orchestrator (Pro)
    "gemini-pro-orchestrator-neon",
    "gemini-pro-orchestrator",
    # Claude 5.5 (Pro)
    "claude-opus-5-5-high",
    "claude-opus-5-5-medium",
    "claude-opus-5-5-low",
    "claude-sonnet-5-5-high",
    "claude-sonnet-5-5-medium",
    "claude-sonnet-5-5-low",
)

# Устаревшие ID сохранены в разрешённых множествах для обратной совместимости CLI/тестов
LEGACY_COMPAT_MODELS: tuple[str, ...] = (
    "gemini-4-argon-low",
    "gemini-4-argon-medium",
    "gemini-4-argon-high",
    "gemini-pro-orchestrator-g1-pro",
    "gemini-pro-orchestrator-argon",
    "gemini-3.8-flash-low",
    "gemini-3.8-flash-medium",
    "gemini-3.8-flash-high",
    "gpt-oss-120b-medium",
)

AGY_ARCHITECT_MODELS: frozenset[str] = frozenset(ACTIVE_AGY_MODELS + LEGACY_COMPAT_MODELS)
AGY_REVIEWER_MODELS: frozenset[str] = frozenset(ACTIVE_AGY_MODELS + LEGACY_COMPAT_MODELS)

ALLOWED_ARCHITECT_MODELS: frozenset[str] = frozenset(
    {"auto", "kimi", "claude", "gemini"} | AGY_ARCHITECT_MODELS
)

ALLOWED_WORKER_MODELS: frozenset[str] = frozenset(
    {
        "auto",
        "gemini",
        "kimi",
        "claude",
        "gemini-4-hydrogen-xhigh",
        "gemini-4-hydrogen-high",
        "gemini-4-hydrogen-medium",
        "gemini-4-hydrogen-low",
        "gemini-helium-xhigh",
        "gemini-helium-high",
        "gemini-helium-medium",
        "gemini-helium-low",
        "gemini-3.8-flash-high",
        "gemini-3.8-flash-medium",
        "gemini-3.8-flash-low",
    }
)

ORCHESTRATOR_PRO_CHOICES: tuple[str, ...] = (
    "kimi",
    "auto",
    "claude",
    "gemini",
) + ACTIVE_AGY_MODELS + LEGACY_COMPAT_MODELS

ORCHESTRATOR_WORKER_CHOICES: tuple[str, ...] = (
    "auto",
    "gemini",
    "kimi",
    "claude",
    "gemini-4-hydrogen-xhigh",
    "gemini-4-hydrogen-high",
    "gemini-4-hydrogen-medium",
    "gemini-4-hydrogen-low",
    "gemini-helium-xhigh",
    "gemini-helium-high",
    "gemini-helium-medium",
    "gemini-helium-low",
    "gemini-3.8-flash-high",
    "gemini-3.8-flash-medium",
    "gemini-3.8-flash-low",
)

# Цепочка мягкого понижения модели воркера при 503 No capacity available
WORKER_CAPACITY_FALLBACK: dict[str, str] = {
    "gemini-helium-xhigh": "gemini-helium-high",
    "gemini-helium-high": "gemini-helium-medium",
    "gemini-helium-medium": "gemini-helium-low",
    "gemini-helium-low": "gemini-4-hydrogen-high",
    "gemini-4-hydrogen-xhigh": "gemini-4-hydrogen-high",
    "gemini-4-hydrogen-high": "gemini-4-hydrogen-medium",
    "gemini-4-hydrogen-medium": "gemini-4-hydrogen-low",
    "gemini-3.8-flash-high": "gemini-3.8-flash-medium",
    "gemini-3.8-flash-medium": "gemini-3.8-flash-low",
}

# Группированные опции для Desktop UI и Remote Web UI: (model_id, label, group)
ARCHITECT_OPTIONS: tuple[tuple[str, str, str], ...] = (
    ("gemini-4-neon-medium", "G4 Neon Med (Pro #4)", "Gemini 4 Neon · Pro"),
    ("gemini-4-neon-high", "G4 Neon High (Pro #4)", "Gemini 4 Neon · Pro"),
    ("gemini-4-neon-xhigh", "G4 Neon XHigh (Pro #4)", "Gemini 4 Neon · Pro"),
    ("gemini-4-neon-low", "G4 Neon Low (Pro #4)", "Gemini 4 Neon · Pro"),
    ("gemini-4-carbon-medium", "G4 Carbon Med (Pro #4)", "Gemini 4 Carbon · Pro"),
    ("gemini-4-carbon-high", "G4 Carbon High (Pro #4)", "Gemini 4 Carbon · Pro"),
    ("gemini-4-carbon-low", "G4 Carbon Low (Pro #4)", "Gemini 4 Carbon · Pro"),
    ("gemini-helium-high", "G4 Helium High (Pro #4)", "Gemini Helium · Новая"),
    ("gemini-helium-xhigh", "G4 Helium XHigh (Pro #4)", "Gemini Helium · Новая"),
    ("gemini-helium-medium", "G4 Helium Med (Pro #4)", "Gemini Helium · Новая"),
    ("gemini-helium-low", "G4 Helium Low (Pro #4)", "Gemini Helium · Новая"),
    ("gemini-4-hydrogen-medium", "G4 Hydrogen Med (Pro #4)", "Gemini 4 Hydrogen"),
    ("gemini-4-hydrogen-high", "G4 Hydrogen High (Pro #4)", "Gemini 4 Hydrogen"),
    ("gemini-4-hydrogen-xhigh", "G4 Hydrogen XHigh (Pro #4)", "Gemini 4 Hydrogen"),
    ("gemini-4-hydrogen-low", "G4 Hydrogen Low (Pro #4)", "Gemini 4 Hydrogen"),
    ("gemini-pro-orchestrator-neon", "Orchestrator Neon (Pro #4)", "Orchestrator · Pro"),
    ("gemini-pro-orchestrator", "Orchestrator Carbon (Pro #4)", "Orchestrator · Pro"),
    ("claude-sonnet-5-5-medium", "Claude Sonnet 5.5 Med (#4)", "Claude 5.5 · Pro"),
    ("claude-sonnet-5-5-high", "Claude Sonnet 5.5 High (#4)", "Claude 5.5 · Pro"),
    ("claude-opus-5-5-medium", "Claude Opus 5.5 Med (#4)", "Claude 5.5 · Pro"),
    ("claude-opus-5-5-high", "Claude Opus 5.5 High (#4)", "Claude 5.5 · Pro"),
    ("auto", "Авто (Pro пулы)", "Автовыбор"),
)

WORKER_OPTIONS: tuple[tuple[str, str, str], ...] = (
    ("gemini-4-hydrogen-high", "G4 Hydrogen High (1-3)", "Gemini 4 Hydrogen · Слоты 1–3"),
    ("gemini-4-hydrogen-xhigh", "G4 Hydrogen XHigh (1-3)", "Gemini 4 Hydrogen · Слоты 1–3"),
    ("gemini-4-hydrogen-medium", "G4 Hydrogen Med (1-3)", "Gemini 4 Hydrogen · Слоты 1–3"),
    ("gemini-4-hydrogen-low", "G4 Hydrogen Low (1-3)", "Gemini 4 Hydrogen · Слоты 1–3"),
    ("gemini-helium-high", "G4 Helium High (1-3)", "Gemini Helium · Новая"),
    ("gemini-helium-xhigh", "G4 Helium XHigh (1-3)", "Gemini Helium · Новая"),
    ("gemini-helium-medium", "G4 Helium Med (1-3)", "Gemini Helium · Новая"),
    ("gemini-helium-low", "G4 Helium Low (1-3)", "Gemini Helium · Новая"),
    ("auto", "Авто (Gemini 1-3)", "Автовыбор"),
)

REVIEWER_OPTIONS: tuple[tuple[str, str, str], ...] = (
    ("gemini-4-carbon-medium", "G4 Carbon Med (Pro #4)", "Gemini 4 Carbon · Pro"),
    ("gemini-4-carbon-high", "G4 Carbon High (Pro #4)", "Gemini 4 Carbon · Pro"),
    ("gemini-4-carbon-low", "G4 Carbon Low (Pro #4)", "Gemini 4 Carbon · Pro"),
    ("gemini-4-neon-medium", "G4 Neon Med (Pro #4)", "Gemini 4 Neon · Pro"),
    ("gemini-4-neon-high", "G4 Neon High (Pro #4)", "Gemini 4 Neon · Pro"),
    ("gemini-4-neon-xhigh", "G4 Neon XHigh (Pro #4)", "Gemini 4 Neon · Pro"),
    ("gemini-4-neon-low", "G4 Neon Low (Pro #4)", "Gemini 4 Neon · Pro"),
    ("gemini-helium-high", "G4 Helium High (Pro #4)", "Gemini Helium · Новая"),
    ("gemini-helium-xhigh", "G4 Helium XHigh (Pro #4)", "Gemini Helium · Новая"),
    ("gemini-helium-medium", "G4 Helium Med (Pro #4)", "Gemini Helium · Новая"),
    ("gemini-helium-low", "G4 Helium Low (Pro #4)", "Gemini Helium · Новая"),
    ("gemini-4-hydrogen-medium", "G4 Hydrogen Med (Pro #4)", "Gemini 4 Hydrogen"),
    ("gemini-4-hydrogen-high", "G4 Hydrogen High (Pro #4)", "Gemini 4 Hydrogen"),
    ("gemini-4-hydrogen-xhigh", "G4 Hydrogen XHigh (Pro #4)", "Gemini 4 Hydrogen"),
    ("gemini-4-hydrogen-low", "G4 Hydrogen Low (Pro #4)", "Gemini 4 Hydrogen"),
    ("gemini-pro-orchestrator", "Orchestrator Carbon (Pro #4)", "Orchestrator · Pro"),
    ("gemini-pro-orchestrator-neon", "Orchestrator Neon (Pro #4)", "Orchestrator · Pro"),
    ("claude-opus-5-5-medium", "Claude Opus 5.5 Med (#4)", "Claude 5.5 · Pro"),
    ("claude-opus-5-5-high", "Claude Opus 5.5 High (#4)", "Claude 5.5 · Pro"),
    ("claude-sonnet-5-5-medium", "Claude Sonnet 5.5 Med (#4)", "Claude 5.5 · Pro"),
    ("claude-sonnet-5-5-high", "Claude Sonnet 5.5 High (#4)", "Claude 5.5 · Pro"),
    ("auto", "Авто (Pro пулы)", "Автовыбор"),
)

_LABEL_TO_MODEL: dict[str, str] = {
    label: model_id
    for group in (ARCHITECT_OPTIONS, WORKER_OPTIONS, REVIEWER_OPTIONS)
    for model_id, label, _ in group
}


def is_pro_pool_model(model: str) -> bool:
    """Определяет модели, использующие выделенный PRO-слот #4."""
    return model.startswith(
        (
            "gemini-4-",
            "gemini-helium-",
            "gemini-pro-",
            "claude-",
            "gpt-oss-",
        )
    )


def next_pro_pool_model(model: str) -> str:
    """Возвращает модель из независимого PRO-пула при исчерпании квоты/ёмкости."""
    low = model.lower()
    if low.startswith(("gemini-4-carbon", "gemini-4-argon", "gemini-pro-orchestrator")):
        return "claude-sonnet-5-5-medium"
    if low.startswith(("claude-", "gpt-oss-")):
        return "gemini-4-neon-medium"
    if low.startswith("gemini-4-neon"):
        return "gemini-4-carbon-medium"
    return "gemini-4-carbon-medium"


def map_ui_label_to_model(sel: str) -> str:
    """Преобразует подпись пункта UI в идентификатор модели CLI."""
    if sel in _LABEL_TO_MODEL:
        return _LABEL_TO_MODEL[sel]
    low = sel.lower()
    tier = "medium"
    if "xhigh" in low:
        tier = "xhigh"
    elif "high" in low:
        tier = "high"
    elif "low" in low:
        tier = "low"
    elif "med" in low:
        tier = "medium"

    if "orchestrator" in low:
        return "gemini-pro-orchestrator-neon" if "neon" in low else "gemini-pro-orchestrator"
    if "helium" in low:
        return f"gemini-helium-{tier}"
    if "neon" in low:
        return f"gemini-4-neon-{tier}"
    if "hydrogen" in low:
        return f"gemini-4-hydrogen-{tier}"
    if "carbon" in low:
        return f"gemini-4-carbon-{tier if tier != 'xhigh' else 'high'}"
    if "argon" in low:
        return f"gemini-4-argon-{tier if tier != 'xhigh' else 'high'}"
    if "#4" in low and "claude opus" in low:
        return f"claude-opus-5-5-{tier if tier != 'xhigh' else 'high'}"
    if "#4" in low and "claude sonnet" in low:
        return f"claude-sonnet-5-5-{tier if tier != 'xhigh' else 'high'}"
    if ("gemini 3.8" in low or "g3.8" in low) and "авто" not in low:
        return f"gemini-3.8-flash-{tier if tier != 'xhigh' else 'high'}"
    if "kimi" in low and "авто" not in low:
        return "kimi"
    if "claude" in low and "авто" not in low:
        return "claude"
    return "auto"


def render_html_options(
    options: tuple[tuple[str, str, str], ...],
    default_model: str,
) -> str:
    """Формирует HTML `<optgroup>` + `<option>` для веб-пульта."""
    groups: list[tuple[str, list[tuple[str, str]]]] = []
    by_name: dict[str, list[tuple[str, str]]] = {}
    for model_id, label, group_name in options:
        if group_name not in by_name:
            bucket: list[tuple[str, str]] = []
            by_name[group_name] = bucket
            groups.append((group_name, bucket))
        by_name[group_name].append((model_id, label))

    lines: list[str] = []
    for group_name, items in groups:
        lines.append(f'              <optgroup label="{group_name}">')
        for model_id, label in items:
            sel = " selected" if model_id == default_model else ""
            lines.append(f'                <option value="{model_id}"{sel}>{label}</option>')
        lines.append("              </optgroup>")
    return "\n".join(lines)
