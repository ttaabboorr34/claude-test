"""
Claude API Client.
Sendet Anfragen an die Anthropic Claude API und verwaltet den Gesprächsverlauf.
"""

import anthropic
from typing import Optional


class ClaudeClient:
    def __init__(self, api_key: str, model: str = "claude-sonnet-4-6", max_tokens: int = 1024):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        self.max_tokens = max_tokens
        self.history: list[dict] = []

    def ask(self, query: str) -> str:
        """
        Schickt eine Anfrage an Claude und gibt die Antwort zurück.
        Der Gesprächsverlauf wird für Kontext beibehalten.
        """
        self.history.append({"role": "user", "content": query})

        message = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            messages=self.history,
        )

        response_text = message.content[0].text
        self.history.append({"role": "assistant", "content": response_text})
        return response_text

    def reset_history(self) -> None:
        """Setzt den Gesprächsverlauf zurück."""
        self.history = []

    def get_history_summary(self) -> str:
        """Gibt eine kurze Zusammenfassung des bisherigen Gesprächs zurück."""
        if not self.history:
            return "Kein Gespräch bisher."
        turns = len([m for m in self.history if m["role"] == "user"])
        return f"{turns} Frage(n) gestellt."
