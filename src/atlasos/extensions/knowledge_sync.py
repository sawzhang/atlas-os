"""KnowledgeSyncExtension — push domain facts to KnowledgeGraph after each agent session.

Hooks into SkillEngine's AGENT_END event. After health-tracker finishes,
we extract HealthFacts and store them so chief-of-staff can read them.

Two sync strategies:
1. LLM extraction: ask a small model to parse the conversation into facts
2. Data parser sync: directly push facts from the data parsers after a run
   (more reliable, no LLM cost)
"""

from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

# Which skill names map to which domain for direct parser sync
SKILL_DOMAIN_MAP = {
    "health-tracker": "health",
    "finance-advisor": "finance",
    "work-focus": "work",
    "learning-coach": "learning",
    "relationship-manager": "relationships",
}

EXTRACT_SYSTEM = (
    "You extract structured facts from AI assistant conversations. "
    "Output ONLY a valid JSON array, no other text."
)

EXTRACT_PROMPT = """\
Extract concrete factual claims about the user from this conversation.
Each fact must have: domain, entity_id, predicate, value, confidence (0-1).

Domains: health, finance, work, learning, relationships, goals
Example output:
[
  {{"domain":"health","entity_id":"self","predicate":"sleep_hours","value":7.2,"confidence":0.9}},
  {{"domain":"work","entity_id":"project:atlas","predicate":"project_status","value":"in_progress","confidence":1.0}}
]

Only include specific, verifiable facts (not opinions or vague statements).
Conversation (last 20 messages):
{conversation}"""


class KnowledgeSyncExtension:
    """Syncs domain facts to the KnowledgeGraph after each agent session."""

    def __init__(
        self,
        knowledge_graph: Any,
        data_dir: str = "./data",
        use_llm_extraction: bool = True,
    ):
        self.kg = knowledge_graph
        self.data_dir = data_dir
        self.use_llm = use_llm_extraction

    def activate(self, api: Any) -> None:
        """Register with SkillEngine's ExtensionAPI."""
        try:
            from skillengine.events import AGENT_END
            api.on(AGENT_END, self._on_agent_end, priority=90)
            logger.info("KnowledgeSyncExtension activated")
        except ImportError:
            logger.warning("SkillEngine not available — KnowledgeSyncExtension disabled")

    async def _on_agent_end(self, event: Any) -> None:
        skill_name = getattr(event, "skill_name", None) or ""
        domain = SKILL_DOMAIN_MAP.get(skill_name)

        # Strategy 1: Direct data parser sync (fast, no LLM cost)
        if domain:
            await self._sync_from_parser(skill_name, domain)

        # Strategy 2: LLM fact extraction from conversation
        if self.use_llm:
            await self._sync_from_conversation(event, skill_name)

    async def _sync_from_parser(self, skill_name: str, domain: str) -> None:
        """Push fresh facts directly from the data parsers."""
        try:
            from pathlib import Path
            facts = []

            if skill_name == "health-tracker":
                from atlasos.data.health import HealthParser
                from atlasos.knowledge.schema import HealthFact

                parser = HealthParser(data_dir=Path(self.data_dir) / "health")
                records = parser.load_records(days=1)
                if records:
                    r = records[0]  # Most recent
                    if r.sleep_hours is not None:
                        facts.append(HealthFact(
                            metric="sleep_hours", value=r.sleep_hours,
                            source_agent=skill_name,
                        ))
                    if r.steps is not None:
                        facts.append(HealthFact(
                            metric="steps", value=r.steps,
                            source_agent=skill_name,
                        ))
                    if r.recovery_score is not None:
                        facts.append(HealthFact(
                            metric="recovery_score", value=r.recovery_score,
                            source_agent=skill_name,
                        ))

            elif skill_name == "finance-advisor":
                from atlasos.data.finance import FinanceParser
                from atlasos.knowledge.schema import FinanceFact
                from datetime import date

                parser = FinanceParser(data_dir=Path(self.data_dir) / "finance")
                summary = parser.monthly_summary()
                if summary["income"] > 0:
                    facts.append(FinanceFact(
                        metric="savings_rate", value=summary["savings_rate"],
                        source_agent=skill_name,
                    ))
                    facts.append(FinanceFact(
                        metric="budget_remaining",
                        value=summary["income"] - summary["expenses"],
                        source_agent=skill_name,
                    ))

            for fact in facts:
                await self.kg.assert_fact(fact)

            if facts:
                logger.info(
                    "KnowledgeSync[%s]: pushed %d facts from data parser",
                    skill_name, len(facts),
                )
        except Exception as e:
            logger.debug("Parser sync failed for %s: %s", skill_name, e)

    async def _sync_from_conversation(self, event: Any, skill_name: str) -> None:
        """Use LLM to extract facts from the conversation."""
        try:
            messages = getattr(event, "messages", None) or getattr(event, "history", None)
            if not messages:
                return

            conversation = self._format_conversation(messages)
            if not conversation:
                return

            adapter = getattr(event, "adapter", None)
            if adapter is None:
                return

            prompt = EXTRACT_PROMPT.format(conversation=conversation)
            response = await adapter.chat(
                messages=[{"role": "user", "content": prompt}],
                tools=[],
                system_prompt=EXTRACT_SYSTEM,
            )

            text = getattr(response, "content", "") or ""
            start = text.find("[")
            end = text.rfind("]") + 1
            if start < 0 or end <= start:
                return

            facts_raw = json.loads(text[start:end])
            pushed = 0
            for fact_dict in facts_raw:
                try:
                    from atlasos.knowledge.schema import fact_from_dict
                    fact_dict["source_agent"] = skill_name
                    fact = fact_from_dict(fact_dict)
                    await self.kg.assert_fact(fact)
                    pushed += 1
                except Exception:
                    pass

            if pushed:
                logger.info(
                    "KnowledgeSync[%s]: extracted %d facts via LLM",
                    skill_name, pushed,
                )
        except Exception as e:
            logger.debug("LLM fact extraction failed: %s", e)

    @staticmethod
    def _format_conversation(messages: list) -> str:
        lines = []
        for msg in messages[-20:]:
            role = getattr(msg, "role", "unknown")
            content = getattr(msg, "content", "")
            if isinstance(content, list):
                content = " ".join(
                    getattr(c, "text", str(c)) for c in content if hasattr(c, "text")
                )
            if content and role in ("user", "assistant"):
                lines.append(f"{role}: {str(content)[:400]}")
        return "\n".join(lines)
