"""Console + JSON-lines logging with secret redaction."""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
from pathlib import Path

from .config import SECRET_NAMES

_PATTERNS = [
    re.compile(r"bot\d{6,}:[A-Za-z0-9_-]{20,}"),         # Telegram token inside URLs
    re.compile(r"AIza[0-9A-Za-z_-]{25,}"),                # Google API keys
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(r"ya29\.[0-9A-Za-z_-]{20,}"),              # Google OAuth access tokens
    re.compile(r"1//[0-9A-Za-z_-]{30,}"),                 # Google refresh tokens
]


class Redactor(logging.Filter):
    def __init__(self, env=None):
        super().__init__()
        env = os.environ if env is None else env
        vals = []
        for n in SECRET_NAMES:
            v = env.get(n, "")
            if v and len(v) >= 8:
                vals.append(v)
                # JSON secrets: also mask the individual string values inside
                try:
                    obj = json.loads(v)
                    if isinstance(obj, dict):
                        vals += [x for x in obj.values() if isinstance(x, str) and len(x) >= 8]
                except Exception:
                    pass
        self.values = sorted(set(vals), key=len, reverse=True)

    def redact(self, text: str) -> str:
        for v in self.values:
            text = text.replace(v, "***")
        for p in _PATTERNS:
            text = p.sub("***", text)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = self.redact(record.getMessage())
            record.args = ()
        except Exception:
            record.msg = "<unprintable log record>"
            record.args = ()
        return True


class JsonlHandler(logging.Handler):
    def __init__(self, path: Path):
        super().__init__()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(path, "a", encoding="utf-8")

    def emit(self, record: logging.LogRecord) -> None:
        row = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        extra = getattr(record, "ctx", None)
        if extra:
            row["ctx"] = extra
        self.f.write(json.dumps(row, ensure_ascii=False) + "\n")
        self.f.flush()


def setup_logging(log_dir: str | Path = "logs", run_id: str = "local",
                  level: str = "INFO", env=None) -> logging.Logger:
    root = logging.getLogger("geonews")
    root.handlers.clear()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    red = Redactor(env)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S"))
    console.addFilter(red)
    root.addHandler(console)
    jl = JsonlHandler(Path(log_dir) / f"run-{run_id}.jsonl")
    jl.addFilter(red)
    root.addHandler(jl)
    root.propagate = False
    return root


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger("geonews." + name)
