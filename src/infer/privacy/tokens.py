"""Reversible PII placeholders for model calls.

Raw names, phone numbers, emails, and account numbers are replaced before a
prompt leaves the process. The placeholder map stays in memory and is restored
only after numeric/safety checks, so a translation or reply model never sees
the original PII.
"""

from dataclasses import dataclass, field

from infer.privacy.pii import detect_entities


@dataclass
class TokenMap:
    values: dict[str, str] = field(default_factory=dict)
    reverse: dict[str, str] = field(default_factory=dict)

    def tokenize(self, text: str) -> str:
        entities = detect_entities(text)
        if not entities:
            return text
        counters: dict[str, int] = {}
        parts: list[str] = []
        cursor = 0
        for entity in entities:
            original = text[entity.start : entity.end]
            token = self.values.get(original)
            if token is None:
                label = entity.label.upper().replace(" ", "_")
                counters[label] = counters.get(label, 0) + 1
                token = f"⟦{label}_{counters[label]}⟧"
                self.values[original] = token
                self.reverse[token] = original
            parts.append(text[cursor : entity.start])
            parts.append(token)
            cursor = entity.end
        parts.append(text[cursor:])
        return "".join(parts)

    def restore(self, text: str) -> str:
        restored = text
        for token, original in sorted(
            self.reverse.items(), key=lambda item: len(item[0]), reverse=True
        ):
            restored = restored.replace(token, original)
        return restored

    def all_tokens_present(self, text: str) -> bool:
        return all(token in text for token in self.reverse)


def tokenize(text: str) -> tuple[str, TokenMap]:
    mapping = TokenMap()
    return mapping.tokenize(text), mapping
