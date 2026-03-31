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

from atlasos.knowledge.aging import compute_weight
from atlasos.knowledge.cross_domain import CORRELATION_RULES, CrossDomainResult
from atlasos.knowledge.diff import KGDiff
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
        self._local_cache: dict[str, list[dict]] = {}
        self._initialized = False

    async def initialize(self) -> None:
        """Load local cache from disk, migrating flat format to versioned if needed."""
        self._local_path.parent.mkdir(parents=True, exist_ok=True)
        if self._local_path.exists():
            try:
                data = json.loads(self._local_path.read_text())
                # Migrate: old format had {key: fact_dict}, new format is {key: [fact_dict, ...]}
                migrated = False
                for k, v in data.items():
                    if isinstance(v, dict):
                        data[k] = [v]
                        migrated = True
                self._local_cache = data
                if migrated:
                    await self._save_local()
                    logger.info("Migrated knowledge graph to versioned format")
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

        # Local JSON fallback — versioned: prepend, keep last 10
        versions = self._local_cache.get(key, [])
        versions = [fact_dict] + versions
        self._local_cache[key] = versions[:10]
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
        for key, versions in self._local_cache.items():
            if not versions:
                continue
            if domain and f"atlas://{domain}/" not in key:
                continue
            fact_dict = versions[0]  # latest
            text = fact_dict.get("predicate", "") + " " + str(fact_dict.get("value", ""))
            if not query_lower or any(word in text.lower() for word in query_lower.split()):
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
        for key, versions in self._local_cache.items():
            if not versions:
                continue
            fact_dict = versions[0]  # latest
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
            fact_from_dict(versions[0])
            for k, versions in self._local_cache.items()
            if versions and versions[0].get("domain") == domain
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

    # ── Phase 4: Weighted, Diff, Cross-domain ─────────────────────────────────

    async def get_weighted_facts(
        self,
        domain: str,
        query: str = "",
    ) -> list[tuple[Any, float]]:
        """Return (fact, weight) pairs for the latest version of each fact in domain."""
        if not self._initialized:
            await self.initialize()

        results = []
        query_lower = query.lower()
        for key, versions in self._local_cache.items():
            if not versions:
                continue
            if f"atlas://{domain}/" not in key:
                continue
            fact_dict = versions[0]  # latest
            if query_lower:
                text = fact_dict.get("predicate", "") + " " + str(fact_dict.get("value", ""))
                if not any(word in text.lower() for word in query_lower.split()):
                    continue
            fact = fact_from_dict(fact_dict)
            # Parse asserted_at from the stored dict (may be a string)
            asserted_at = fact_dict.get("asserted_at")
            if isinstance(asserted_at, str):
                try:
                    asserted_at = datetime.fromisoformat(asserted_at)
                except ValueError:
                    asserted_at = datetime.utcnow()
            elif not isinstance(asserted_at, datetime):
                asserted_at = datetime.utcnow()
            weight = compute_weight(asserted_at)
            results.append((fact, weight))
        return results

    async def diff_since(self, cutoff: datetime) -> KGDiff:
        """Return facts that are new or changed since cutoff."""
        if not self._initialized:
            await self.initialize()

        diff = KGDiff(cutoff=cutoff)

        for key, versions in self._local_cache.items():
            if not versions:
                continue

            def _parse_dt(v: dict) -> datetime:
                ts = v.get("asserted_at")
                if isinstance(ts, str):
                    try:
                        return datetime.fromisoformat(ts)
                    except ValueError:
                        return datetime.utcnow()
                return ts if isinstance(ts, datetime) else datetime.utcnow()

            after = [v for v in versions if _parse_dt(v) >= cutoff]
            before = [v for v in versions if _parse_dt(v) < cutoff]

            if not after:
                continue  # nothing new

            diff.total_added += len(after)

            if not before:
                # All versions are after cutoff — new key
                diff.new_facts.append(versions[0])
            else:
                # Key existed before cutoff and was updated — changed
                diff.changed_facts.append({"old": before[0], "new": after[0]})

        return diff

    async def cross_domain_query(
        self,
        domains: list[str],
        query: str = "",
    ) -> CrossDomainResult:
        """Get latest facts per domain and run correlation rules."""
        if not self._initialized:
            await self.initialize()

        facts_by_domain: dict[str, list[dict]] = {d: [] for d in domains}

        for key, versions in self._local_cache.items():
            if not versions:
                continue
            fact_dict = versions[0]
            domain = fact_dict.get("domain", "")
            if domain in facts_by_domain:
                facts_by_domain[domain].append(fact_dict)

        # Build a flat predicate → value lookup for rule evaluation
        pred_val: dict[str, Any] = {}
        for domain, facts in facts_by_domain.items():
            for fd in facts:
                pred = fd.get("predicate", "")
                if pred:
                    pred_val[pred] = fd.get("value")

        correlations: list[str] = []
        for domain_a, pred_a, domain_b, pred_b, threshold_fn, template in CORRELATION_RULES:
            # Only evaluate if both domains are queried
            if domain_a not in domains or domain_b not in domains:
                continue
            val_a = pred_val.get(pred_a)
            val_b = pred_val.get(pred_b)
            if val_a is None or val_b is None:
                continue
            try:
                if threshold_fn(val_a, val_b):
                    obs = template.format(**{pred_a: val_a, pred_b: val_b})
                    correlations.append(obs)
            except Exception:
                pass

        return CrossDomainResult(
            domains_queried=domains,
            facts_by_domain=facts_by_domain,
            correlations=correlations,
        )

    # ── Local Persistence ─────────────────────────────────────────────────────

    async def _save_local(self) -> None:
        try:
            self._local_path.write_text(
                json.dumps(self._local_cache, indent=2, default=str)
            )
        except Exception as e:
            logger.error("Failed to save knowledge graph: %s", e)
