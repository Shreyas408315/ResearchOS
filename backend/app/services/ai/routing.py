from app.core.config import Settings
from app.services.ai.catalog import Deployment, ModelOptions, Task, Tier


class ModelRouter:
    def __init__(self, settings: Settings):
        self.routes = settings.ai_task_routes
        self.models: dict[Tier, tuple[Deployment, ...]] = {}
        for tier, ids in settings.gemini_models.items():
            defaults = frozenset(
                task for task, target in self.routes.items() if target == tier
            )
            self.models[tier] = tuple(
                self.deployment(settings, model_id, defaults)
                for model_id in ids
                if model_id
            )

    @staticmethod
    def deployment(
        settings: Settings, model_id: str, defaults: frozenset[Task]
    ) -> Deployment:
        options = settings.gemini_model_options.get(model_id, ModelOptions())
        return Deployment(
            model_id=model_id,
            tasks=defaults if options.tasks is None else frozenset(options.tasks),
            max_input_chars=min(
                settings.ai_max_input_chars,
                options.max_input_chars or settings.ai_max_input_chars,
            ),
            max_output_tokens=min(
                settings.ai_max_output_tokens,
                options.max_output_tokens or settings.ai_max_output_tokens,
            ),
            timeout_seconds=min(
                settings.ai_provider_timeout_seconds,
                options.timeout_seconds or settings.ai_provider_timeout_seconds,
            ),
            pricing=options.pricing,
        )

    def route(self, task: Task) -> tuple[Tier, tuple[Deployment, ...]]:
        tier = self.routes[task]
        return tier, tuple(model for model in self.models[tier] if task in model.tasks)
