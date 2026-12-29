import os

from profile_store import get_rules_dir

CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
AGENTS_CONFIG_PATH = os.path.join(CONFIG_DIR, "agents.json")
RULES_CONFIG_PATH = str(get_rules_dir() / "job_rules.json")
LLM_CONFIG_PATH = os.path.join(CONFIG_DIR, "llm_config.json")
HF_MODELS_CONFIG_PATH = os.path.join(CONFIG_DIR, "hf_models.json")

__all__ = [
    "AGENTS_CONFIG_PATH",
    "CONFIG_DIR",
    "HF_MODELS_CONFIG_PATH",
    "LLM_CONFIG_PATH",
    "RULES_CONFIG_PATH",
]
