"""KnowledgeSyncExtension — auto-extract and store facts after every agent session.

Hooks into SkillEngine's EventBus AGENT_END event. After each domain agent
finishes, uses a lightweight LLM call to extract structured facts and push
them to the KnowledgeGraph.
"""

from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

EXTRACT_PROMPT = """You are a fact extractor for a personal knowledge graph.

Given a conversation, extract concrete, factual claims about the user.
Output ONLY a JSON array of fact objects. Each fact must have:
- domain: "health" | "finance" | "work" | "learning" | "relationships" | "goals"
- entity_id: what the fact is about (e.g. "self", "project:atlas", "person:alice")
- predicate: the specific metric or attribute
- value: the fact value (string, number, or boolean)
- confidence: 0.0 to 1.0

Example output:
[
  {"domain": "health", "entity_id": "self", "predicate": "sleep_hours", "value": 6.5, "confidence": 0.9},
  {"domain": "work", "entity_id": "project:atlas", "predicate": "project_status", "value": "in progress", "confidence": 1.0}
]

Only include facts that are specific and verifiable. Skip vague opinions.
Output ONLY valid JSON, no other text.

Conversation:
{conversation}"""


class KnowledgeSyncExtension:
    """SkillEngine extension that syncs facts to KnowledgeGraph after each agent session."""

    def __init__(self, knowledge_graph: Any, source_agent: str = "unknown"):
        self.kg = knowledge_graph
        self.source_agent = source_agent

    def activate(self, api: Any) -> None:
        """Register with SkillEngine's ExtensionAPI."""
        try:
            from skillengine.events import AGENT_END
            api.on(AGENT_END, self._on_agent_end, priority=90)
            logger.info("KnowledgeSyncExtension activated for agent: %s", self.source_agent)
        except ImportError:
            logger.warning("SkillEngine EventBus not available — KnowledgeSyncExtension disabled")

    async def _on_agent_end(self, event: Any) -> None:
        """Extract facts from the completed agent conversation."""
        try:
            conversation = self._format_conversation(event)
            if not conversation:
                return

            facts_raw = await self._extract_facts_llm(conversation, event)
            if not facts_raw:
                return

            for fact_dict in facts_raw:
                try:
                    from atlasos.knowledge.schema import fact_from_dict
                    fact_dict["source_agent"] = self.source_agent
                    fact = fact_from_dict(fact_dict)
                    await self.kg.assert_fact(fact)
                except Exception as e:
                    logger.debug("Skipping malformed fact: %s — %s", fact_dict, e)

            logger.info("Synced %d facts from %s session", len(facts_raw), self.source_agent)

        except Exception as e:
            logger.error("KnowledgeSyncExtension error: %s", e)

    def _format_conversation(self, event: Any) -> str:
        """Extract conversation text from the AgentEnd event."""
        messages = getattr(event, "messages", None) or getattr(event, "history", None)
        if not messages:
            return ""

        lines = []
        for msg in messages[-20:]:  # Last 20 messages to keep context focused
            role = getattr(msg, "role", "unknown")
            content = getattr(msg, "content", "")
            if isinstance(content, list):
                content = " ".join(
                    getattr(c, "text", str(c)) for c in content if hasattr(c, "text")
                )
            if content and role in ("user", "assistant"):
                lines.append(f"{role}: {content[:500]}")

        return "\n".join(lines)

    async def _extract_facts_llm(self, conversation: str, event: Any) -> list[dict]:
        """Use a lightweight LLM call to extract structured facts."""
        try:
            # Try to get an adapter from the event's agent runner
            adapter = getattr(event, "adapter", None)
            if adapter is None:
                return []

            prompt = EXTRACT_PROMPT.format(conversation=conversation)
            response = await adapter.chat(
                messages=[{"role": "user", "content": prompt}],
                tools=[],
                system_prompt="Extract facts as JSON. Output only valid JSON array.",
            )

            text = getattr(response, "content", "") or ""
            # Find JSON array in response
            start = text.find("[")
            end = text.rfind("]") + 1
            if start >= 0 and end > start:
                return json.loads(text[start:end])

        except Exception as e:
            logger.debug("LLM fact extraction failed: %s", e)

        return []
