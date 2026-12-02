import logging


class GatewayAccessFilter(logging.Filter):
    """Keep Uvicorn's AI access status while dropping the query string."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) == 5:
            client, method, target, version, status = record.args
            if isinstance(target, str):
                path, _, _ = target.partition("?")
                route = path.rstrip("/")
                is_research_question = route.startswith("/api/v1/projects/") and route.endswith("/research/ask")
                if route == "/api/v1/ai/generate" or is_research_question:
                    record.args = (client, method, path, version, status)
        return True
