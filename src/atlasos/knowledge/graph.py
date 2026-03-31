"""KnowledgeGraph — typed API over OpenViking for cross-agent fact sharing.

Every domain agent (health-tracker, finance-advisor, etc.) can push facts here.
The chief-of-staff agent pulls relevant facts before responding, enabling
cross-domain awareness without agents directly calling each other.

Usage::

    kg = KnowledgeGraph(session_id="user-123")

    # health-tracker pushes a fact
    await kg.assert_fact(HealthFact(
        metric="sleep_hours",
        value=6.5,
        source_agent="health-tracker",
    ))

    # chief-of-staff reads it
    facts = await kg.query_facts("sleep recovery", domain="health")
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from atlasos.knowledge.schema import KnowledgeFact, fact_from_dict

logger = logging.getLogger(__name__)


class KnowledgeGraph:
    """Typed façade over OpenViking for structured cross-agent fact storage.

    Falls back to local JSON file storage if OpenViking is not configured —
    so the system works without an external vector DB.
    """

    def __init__(
        self,
        session_id: str = "atlas-default",
        ov_client: Any | None = None,           # OpenVikingClient if available
        local_path: Path | str | None = None,   # Fallback JSON store
    ):
        self.session_id = session_id
        self._ov = ov_client
        self._local_path = Path(local_path or "./data/knowledge_graph.json")
        self._local_cache: dict[str, dict] = {}
        self._initialized = False

    async def initialize(self) -> None:
        """Load local cache from disk."""
        self._local_path.parent.mkdir(parents=True, exist_ok=True)
        if self._local_path.exists():
            try:
                data = json.loads(self._local_path.read_text())
                self._local_cache = data
            except Exception as e:
                logger.warning("Could not load knowledge graph: %s", e)
                self._local_cache = {}
        self._initialized = True

    # ── Write ──────────────────────────────────────────────────────────────────

    async def assert_fact(self, fact: KnowledgeFact) -> str:
        """Store a fact. Returns the storage key."""
        if not self._initialized:
            await self.initialize()

        key = fact.storage_key
        fact_dict = json.loads(fact.model_dump_json())

        # Try OpenViking first
        if self._ov is not None:
            try:
                await self._ov.add_resource(
                    uri=key,
                    content=fact.to_text(),
                    metadata=fact_dict,
                    session_id=self.session_id,
                )
                logger.debug("Stored fact in OpenViking: %s", key)
                return key
            except Exception as e:
                logger.warning("OpenViking write failed, falling back to local: %s", e)

        # Local JSON fallback
        self._local_cache[key] = fact_dict
        await self._save_local()
        return key

    async def retract_fact(self, fact: KnowledgeFact) -> None:
        """Remove a fact."""
        key = fact.storage_key
        self._local_cache.pop(key, None)
        await self._save_local()

    # ── Read ───────────────────────────────────────────────────────────────────

    async def query_facts(
        self,
        query: str,
        domain: str | None = None,
        limit: int = 20,
    ) -> list[KnowledgeFact]:
        """Semantic search across all facts."""
        if not self._initialized:
            await self.initialize()

        # Try OpenViking semantic search
        if self._ov is not None:
            try:
                scope = f"atlas://{domain}/" if domain else "atlas://"
                results = await self._ov.search(
                    query=query,
                    target_uri_prefix=scope,
                    limit=limit,
                    session_id=self.session_id,
                )
                return [fact_from_dict(r.metadata) for r in results if r.metadata]
            except Exception as e:
                logger.warning("OpenViking search failed, falling back to local: %s", e)

        # Local keyword search fallback
        matches = []
        query_lower = query.lower()
        for key, fact_dict in self._local_cache.items():
            if domain and f"atlas://{domain}/" not in key:
                continue
            text = fact_dict.get("predicate", "") + " " + str(fact_dict.get("value", ""))
            if any(word in text.lower() for word in query_lower.split()):
                matches.append(fact_from_dict(fact_dict))
        return matches[:limit]

    async def get_facts_by_entity(
        self,
        entity_id: str,
        domain: str | None = None,
    ) -> list[KnowledgeFact]:
        """Get all facts about a specific entity (person, project, goal)."""
        if not self._initialized:
            await self.initialize()

        results = []
        for key, fact_dict in self._local_cache.items():
            if domain and fact_dict.get("domain") != domain:
                continue
            if fact_dict.get("entity_id") == entity_id:
                results.append(fact_from_dict(fact_dict))
        return results

    async def get_domain_summary(self, domain: str) -> str:
        """Generate a text summary of all facts in a domain for LLM context."""
        if not self._initialized:
            await self.initialize()

        facts = [
            fact_from_dict(v)
            for k, v in self._local_cache.items()
            if v.get("domain") == domain
        ]

        if not facts:
            return f"No {domain} facts recorded yet."

        # Filter out expired facts
        now = datetime.utcnow()
        active = [f for f in facts if f.expires_at is None or f.expires_at > now]

        lines = [f"# {domain.title()} Facts"]
        for fact in sorted(active, key=lambda f: f.asserted_at, reverse=True):
            lines.append(f"- {fact.to_text()}")
        return "\n".join(lines)

    async def context_for_llm(self, domains: list[str] | None = None) -> str:
        """Generate a compact knowledge context block for LLM system prompts."""
        if domains is None:
            domains = ["health", "finance", "work", "learning", "relationships", "goals"]

        sections = []
        for domain in domains:
            summary = await self.get_domain_summary(domain)
            if "No " not in summary:
                sections.append(summary)

        if not sections:
            return ""

        return "\n\n".join(["## Your Current Context (from Atlas Knowledge Graph)"] + sections)

    # ── Local Persistence ─────────────────────────────────────────────────────

    async def _save_local(self) -> None:
        try:
            self._local_path.write_text(
                json.dumps(self._local_cache, indent=2, default=str)
            )
        except Exception as e:
            logger.error("Failed to save knowledge graph: %s", e)
