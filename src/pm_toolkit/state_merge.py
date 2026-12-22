# <anchor7 module="pm_toolkit.state_merge" layer="application" domain="workspace" classifiers="LAYER-APPLICATION, DOMAIN-WORKSPACE" summary="Чистые правила слияния состояния при восстановлении исторической редакции.">
#   <invariant id="INV-STATE-MERGE-001" requirement="REQ-STORE-RESTORE-001" checks="EXP-STORE-RESTORE-001" accepts="merge_by_key,merge_questions,merge_decisions,merge_scope_reviews" proof="manual">EXP-STORE-RESTORE-001 добавочные записи сохраняются при восстановлении: источники, свидетельства и проверки по id или ключу, вопросы по позиции, решения по более длинной истории, сверки по более позднему решению.</invariant>
# </anchor7>
"""Pure merge rules for restoring an old revision without deleting later records."""

from __future__ import annotations

from typing import Any


def merge_by_key(old: list[dict[str, Any]], new: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    merged = list(old)
    seen = {item.get(key) for item in old}
    for item in new:
        if item.get(key) not in seen:
            merged.append(item)
            seen.add(item.get(key))
    return merged


def merge_questions(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # На вопрос ссылаются по позиции, поэтому добавить можно только хвост.
    return list(old) + list(new[len(old):]) if len(new) > len(old) else list(old)


def merge_decisions(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged = {card["question"]: card for card in old}
    order = [card["question"] for card in old]
    for card in new:
        question = card["question"]
        if question not in merged:
            merged[question] = card
            order.append(question)
        elif len(card.get("history", [])) > len(merged[question].get("history", [])):
            merged[question] = card
    return [merged[question] for question in order]


def merge_scope_reviews(
    old: dict[str, dict[str, Any]], new: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    merged = {version: dict(decisions) for version, decisions in old.items()}
    for version, decisions in new.items():
        merged.setdefault(version, {}).update(decisions)
    return merged
