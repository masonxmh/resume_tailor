"""
config/settings.py
Loads API key and model settings from config/.env
"""

import os
from pathlib import Path

CONFIG_DIR  = Path(__file__).parent
ENV_FILE    = CONFIG_DIR / ".env"
PROMPTS_DIR = CONFIG_DIR / "prompts"

# Resume layout — controls both pre-filter and LLM rules
TOP_K_WORK     = 3   # max work experience entries sent to LLM
TOP_K_PROJECTS = 3   # max project entries sent to LLM (pre-filtered locally)


def load_env() -> dict:
    """Parse key=value pairs from .env file. Lines starting with # are ignored."""
    env = {}
    if not ENV_FILE.exists():
        return env
    with open(ENV_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, _, val = line.partition("=")
                env[key.strip()] = val.strip()
    return env


def get_api_key() -> str:
    # Priority: real environment variable > .env file
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key
    env = load_env()
    key = env.get("ANTHROPIC_API_KEY", "")
    if not key or key.startswith("sk-ant-your"):
        raise ValueError(
            "\n[ERROR]  API key not set.\n"
            "    Edit config/.env and replace the placeholder with your key:\n"
            "    ANTHROPIC_API_KEY=sk-ant-...\n"
            "    Or export it as an environment variable:\n"
            "    export ANTHROPIC_API_KEY='sk-ant-...'"
        )
    return key


def get_model() -> str:
    model = os.environ.get("CLAUDE_MODEL")
    if model:
        return model
    env = load_env()
    return env.get("CLAUDE_MODEL", "claude-sonnet-4-6")


def load_prompt(name: str) -> str:
    """Load a prompt file by name (without extension). Tries .md then .txt."""
    for ext in (".md", ".txt"):
        path = PROMPTS_DIR / f"{name}{ext}"
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                return f.read().strip()
    raise FileNotFoundError(f"Prompt file not found: {PROMPTS_DIR / name}(.md|.txt)")
