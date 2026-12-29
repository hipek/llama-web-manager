from __future__ import annotations

import pathlib
from dataclasses import dataclass, field

import yaml


@dataclass(frozen=True)
class ServerConfig:
    llama_server_path: str
    models_dir: str
    server_port: int = 11434
    server_host: str = "0.0.0.0"
    web_port: int = 9000
    log_lines: int = 10
    context_size: int = 80000
    threads: int = 8
    temp: float = 0.2
    top_p: float = 0.9
    top_k: int = 10
    min_p: float = 0.05
    embeddings: bool = True
    jinja: bool = True
    reasoning_budget: int = 8192
    reasoning_budget_message: str = ""
    custom_params: dict[str, str | None] = field(default_factory=dict)


def normalize_param_name(key: str) -> str:
    """llama.cpp CLI flags use dashes; accept the underscore spelling users type."""
    return str(key).strip().lstrip("-").replace("_", "-")


def load_config(path: str | pathlib.Path = "config.yaml") -> ServerConfig:
    with open(path) as f:
        data = yaml.safe_load(f)
    # Flatten llamacpp_params into top-level fields
    llm = data.pop("llamacpp_params", {})
    custom_params = llm.get("custom_params")
    if "custom_params" in llm:
        if not isinstance(custom_params, dict):
            raise ValueError("llamacpp_params.custom_params must be a mapping")
        llm["custom_params"] = {
            normalize_param_name(key): (None if value is None else str(value))
            for key, value in custom_params.items()
            if normalize_param_name(key) and (value is None or str(value).strip())
        }
        if not llm["custom_params"]:
            llm.pop("custom_params")
    # A stale typed key (e.g. the removed n_cpu_moe, where 0 meant "disabled")
    # is folded into custom_params instead of crashing the server. Values are
    # kept so a falsy one does not turn into a valueless (enabled) flag.
    for key in [k for k in llm if k not in ServerConfig.__dataclass_fields__]:
        value = llm.pop(key)
        llm.setdefault("custom_params", {})[normalize_param_name(key)] = str(value)
    data.update(llm)
    return ServerConfig(**data)
