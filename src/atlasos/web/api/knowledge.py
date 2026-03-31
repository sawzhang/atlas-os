"""GET /api/knowledge/facts, /api/knowledge/domains."""
from fastapi import APIRouter, Request

router = APIRouter()


def _get_data_dir(request: Request):
    from atlasos.web.deps import get_config, get_data_dir
    config_path = getattr(request.app.state, "config_path", "config/atlas.yaml")
    config = get_config(config_path)
    return get_data_dir(config)


@router.get("/facts")
async def get_facts(request: Request, domain: str | None = None, limit: int = 50):
    """Return knowledge graph facts, optionally filtered by domain."""
    try:
        data_dir = _get_data_dir(request)
        kg_path = data_dir / "knowledge_graph.json"

        from atlasos.knowledge.graph import KnowledgeGraph
        kg = KnowledgeGraph(local_path=kg_path)
        await kg.initialize()

        query = domain or ""
        facts = await kg.query_facts(query, domain=domain, limit=limit)

        from atlasos.knowledge.aging import compute_weight

        result = []
        for f in facts:
            try:
                weight = compute_weight(f)
            except Exception:
                weight = f.confidence
            result.append({
                "fact_id": f.fact_id,
                "domain": f.domain,
                "entity_id": f.entity_id,
                "predicate": f.predicate,
                "value": f.value,
                "confidence": f.confidence,
                "weight": weight,
                "source_agent": f.source_agent,
                "asserted_at": f.asserted_at.isoformat() if f.asserted_at else None,
                "expires_at": f.expires_at.isoformat() if f.expires_at else None,
            })
        return result
    except Exception:
        return []


@router.get("/domains")
async def get_domains(request: Request):
    """Return list of domains present in the knowledge graph."""
    try:
        data_dir = _get_data_dir(request)
        kg_path = data_dir / "knowledge_graph.json"

        if not kg_path.exists():
            return []

        import json
        cache = json.loads(kg_path.read_text())

        domains: set[str] = set()
        for key in cache:
            # keys are like atlas://domain/entity/predicate
            parts = key.replace("atlas://", "").split("/")
            if parts:
                domains.add(parts[0])

        return sorted(domains)
    except Exception:
        return []
