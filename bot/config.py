import json
import os
from pathlib import Path
from typing import Any, Dict

from dotenv import load_dotenv


def load_config(config_path: str = "config.json") -> Dict[str, Any]:
    """Carga la configuración desde config.json y aplica variables de entorno (.env)."""
    load_dotenv()

    path = Path(config_path)
    if not path.exists():
        example = Path("config.example.json")
        if example.exists():
            path = example
        else:
            raise FileNotFoundError(
                f"No se encontró {config_path} ni config.example.json."
            )

    with path.open("r", encoding="utf-8") as f:
        cfg: Dict[str, Any] = json.load(f)

    # Sobreescribir credenciales sensibles desde .env si existen
    env_tg_token = os.getenv("TELEGRAM_TOKEN", "").strip()
    if env_tg_token:
        cfg["telegram_token"] = env_tg_token

    gh_cfg = cfg.setdefault("github_sync", {})
    env_gh_token = os.getenv("GITHUB_TOKEN", "").strip()
    if env_gh_token:
        gh_cfg["token"] = env_gh_token

    env_gh_repo = os.getenv("GITHUB_REPO_URL", "").strip()
    if env_gh_repo:
        gh_cfg["repo_url"] = env_gh_repo

    env_gh_branch = os.getenv("GITHUB_BRANCH", "").strip()
    if env_gh_branch:
        gh_cfg["branch"] = env_gh_branch

    # Asegurar directorios requeridos
    Path(cfg["database"]["db_path"]).parent.mkdir(parents=True, exist_ok=True)
    Path(cfg["voice"]["temp_audio_dir"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["files"]["output_dir"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["github_sync"]["backup_dir"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["logging"]["log_file"]).parent.mkdir(parents=True, exist_ok=True)

    return cfg
