import logging


class GatewayAccessFilter(logging.Filter):
    """Keep Uvicorn's AI access status while dropping the query string."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) == 5:
            client, method, target, version, status = record.args
            if isinstance(target, str):
                path, _, _ = target.partition("?")
                if path.rstrip("/") == "/api/v1/ai/generate":
                    record.args = (client, method, path, version, status)
        return True
