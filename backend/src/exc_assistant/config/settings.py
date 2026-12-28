"""Environment-driven application settings with safe local defaults."""

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    env: str = "local"
    db_url: str = "sqlite:///data/exc_assistant.db"
    data_dir: Path = Path("data/generated")
    xsd_dir: Path = Path("data/xsd")
    llm_mode: str = "scripted"
    llm_model: str = ""
    llm_max_calls_per_case: int = 4
    llm_max_retries_per_node: int = 1
    maker_token: str = "dev-maker-token"
    checker_token: str = "dev-checker-token"


def get_settings() -> Settings:
    return Settings(
        env=os.getenv("EXC_ENV", "local"),
        db_url=os.getenv("EXC_DB_URL", "sqlite:///data/exc_assistant.db"),
        data_dir=Path(os.getenv("EXC_DATA_DIR", "data/generated")),
        xsd_dir=Path(os.getenv("EXC_XSD_DIR", "data/xsd")),
        llm_mode=os.getenv("EXC_LLM_MODE", "scripted"),
        llm_model=os.getenv("EXC_LLM_MODEL", ""),
        llm_max_calls_per_case=int(os.getenv("EXC_LLM_MAX_CALLS_PER_CASE", "4")),
        llm_max_retries_per_node=int(os.getenv("EXC_LLM_MAX_RETRIES_PER_NODE", "1")),
        maker_token=os.getenv("EXC_MAKER_TOKEN", "dev-maker-token"),
        checker_token=os.getenv("EXC_CHECKER_TOKEN", "dev-checker-token"),
    )
