"""AtlasOS — main orchestrator that boots all subsystems.

Usage::

    atlas = AtlasOS.from_config("config/atlas.yaml")
    await atlas.run()                   # blocking: coordinator + scheduler
    await atlas.ask("plan my day")      # one-shot query
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)


class AtlasOS:
    """Personal Agent Operating System — coordinates all subsystems."""

    def __init__(
        self,
        config: dict,
        config_dir: Path = Path("."),
    ):
        self.config = config
        self.config_dir = config_dir

        # Subsystems (initialized lazily in startup())
        self._store: Any = None
        self._coordinator: Any = None
        self._scheduler: Any = None
        self._knowledge: Any = None
        self._value_profile: Any = None
        self._cost_tracker: Any = None
        self._knowledge_sync: Any = None
        self._value_guard: Any = None

    @classmethod
    def from_config(cls, config_path: str | Path = "config/atlas.yaml") -> AtlasOS:
        config_path = Path(config_path)
        if config_path.exists():
            config = yaml.safe_load(config_path.read_text())
        else:
            logger.warning("Config not found at %s — using defaults", config_path)
            config = {}
        return cls(config=config, config_dir=config_path.parent)

    async def startup(self) -> None:
        """Initialize all subsystems in order."""
        from atlasos.coordinator.agent import PersistentCoordinatorAgent
        from atlasos.coordinator.store import CoordinatorStore
        from atlasos.knowledge.graph import KnowledgeGraph
        from atlasos.scheduler.cron_runner import CronRunner
        from atlasos.values.profile import ValueProfile

        data_dir = Path(self.config.get("atlas", {}).get("data_dir", "./data"))
        data_dir.mkdir(parents=True, exist_ok=True)
        db_path = data_dir / "atlas.db"

        # 1. Value profile
        value_profile_path = self.config_dir / "value_profile.yaml"
        self._value_profile = ValueProfile.from_yaml(value_profile_path)
        logger.info("Value profile loaded: %d values", len(self._value_profile.values))

        # 2. Knowledge graph
        self._knowledge = KnowledgeGraph(local_path=data_dir / "knowledge_graph.json")
        await self._knowledge.initialize()
        logger.info("Knowledge graph initialized")

        # 3. Coordinator store + agent
        self._store = CoordinatorStore(db_path=db_path)
        coordinator_cfg = self.config.get("coordinator", {})

        try:
            from skillengine.a2a.coordinator import CoordinatorConfig

            coord_config = CoordinatorConfig(
                name="atlas-coordinator",
                description="Atlas OS Chief of Staff — routes tasks to specialized life-domain agents",
                remote_endpoints=coordinator_cfg.get("remote_endpoints", []),
            )
            self._coordinator = PersistentCoordinatorAgent(
                config=coord_config,
                store=self._store,
                value_profile=self._value_profile,
            )
            await self._coordinator.startup()
            logger.info("Coordinator started")
        except ImportError:
            logger.warning("SkillEngine A2A not available — coordinator disabled")

        # 4. Telegram notifier (optional)
        from atlasos.notify.telegram import TelegramNotifier
        notifier = TelegramNotifier.from_env()
        if notifier:
            logger.info("Telegram notifier configured")

        # 5. Scheduler
        scheduler_cfg = self.config.get("scheduler", {})
        tz_name = scheduler_cfg.get("timezone", "UTC")
        self._scheduler = CronRunner(db_path=db_path, tz_name=tz_name, notifier=notifier)
        await self._scheduler.initialize(seed_defaults=True)

        # Apply builtin job enabled/disabled from config
        builtin_overrides = scheduler_cfg.get("builtin_jobs", {})
        for job_key, job_cfg in builtin_overrides.items():
            job_id = f"builtin-{job_key.replace('_', '-')}"
            enabled = job_cfg.get("enabled", False)
            job = next((j for j in self._scheduler.list_jobs() if j.job_id == job_id), None)
            if job and job.enabled != enabled:
                if enabled:
                    await self._scheduler.enable_job(job_id)
                else:
                    await self._scheduler.disable_job(job_id)

        if scheduler_cfg.get("enabled", True) and self._coordinator:
            await self._scheduler.start(task_callback=self._coordinator.route_task)
            logger.info("Scheduler started (tz=%s)", tz_name)

        # 6. Extensions (require SkillEngine ExtensionAPI)
        await self._activate_extensions(data_dir)

        logger.info("Atlas OS startup complete")

    async def _activate_extensions(self, data_dir: Path) -> None:
        """Wire KnowledgeSync, ValueGuard, and CostTracker into SkillEngine's EventBus."""
        try:
            from skillengine.events import get_extension_api
            api = get_extension_api()
        except (ImportError, Exception):
            logger.debug("SkillEngine ExtensionAPI not available — extensions skipped")
            return

        from atlasos.extensions.cost_tracker import CostTrackerExtension
        from atlasos.extensions.knowledge_sync import KnowledgeSyncExtension
        from atlasos.extensions.value_guard import ValueGuardExtension

        ext_cfg = self.config.get("extensions", {})

        if ext_cfg.get("cost_tracker", {}).get("enabled", True):
            cost_ext = CostTrackerExtension(data_dir=str(data_dir))
            cost_ext.activate(api)
            self._cost_tracker = cost_ext

        if ext_cfg.get("knowledge_sync", {}).get("enabled", True):
            use_llm = ext_cfg.get("knowledge_sync", {}).get("use_llm_extraction", True)
            sync_ext = KnowledgeSyncExtension(
                knowledge_graph=self._knowledge,
                data_dir=str(data_dir),
                use_llm_extraction=use_llm,
            )
            sync_ext.activate(api)
            self._knowledge_sync = sync_ext

        if ext_cfg.get("value_guard", {}).get("enabled", True) and self._value_profile:
            from atlasos.values.history import ValueHistoryStore
            history_store = ValueHistoryStore(data_dir=str(data_dir))
            guard_ext = ValueGuardExtension(value_profile=self._value_profile, history_store=history_store)
            guard_ext.activate(api)
            self._value_guard = guard_ext

    async def shutdown(self) -> None:
        """Graceful shutdown."""
        if self._scheduler:
            await self._scheduler.stop()
        if self._coordinator:
            await self._coordinator.shutdown()
        logger.info("Atlas OS shutdown complete")

    async def run(self) -> None:
        """Run Atlas OS until interrupted."""
        await self.startup()
        try:
            logger.info("Atlas OS running. Press Ctrl+C to stop.")
            while True:
                await asyncio.sleep(60)
        except (KeyboardInterrupt, asyncio.CancelledError):
            pass
        finally:
            await self.shutdown()

    async def ask(self, query: str, skill: str | None = None) -> str:
        """One-shot query through the coordinator."""
        if self._coordinator is None:
            await self.startup()

        try:
            from skillengine.a2a.models import A2ATaskRequest

            task = A2ATaskRequest(
                skill_name=skill or "",
                input_text=query,
            )
            response = await self._coordinator.route_task(task)
            return response.output or ""
        except Exception as e:
            logger.error("Query failed: %s", e)
            return f"Error: {e}"

    @property
    def knowledge(self) -> Any:
        return self._knowledge

    @property
    def value_profile(self) -> Any:
        return self._value_profile

    @property
    def coordinator(self) -> Any:
        return self._coordinator

    @property
    def scheduler(self) -> Any:
        return self._scheduler

    @property
    def cost_tracker(self) -> Any:
        return self._cost_tracker

    @property
    def value_guard(self) -> Any:
        return self._value_guard
