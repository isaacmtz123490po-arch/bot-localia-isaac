import logging
from pathlib import Path

from bot.config import load_config
from bot.database import MemoryDatabase
from bot.decision_engine import DecisionEngine
from bot.github_sync import GitHubSyncManager
from bot.llm_engine import LocalLLMEngine
from bot.telegram_handler import TelegramBotApp
from bot.voice_processor import VoiceProcessor


def setup_logging(log_file: str, level_name: str = "INFO") -> None:
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    # httpx registra la URL completa de las peticiones, que contiene el token de Telegram.
    # Desactivar esos logs evita guardar credenciales en consola y logs del bot.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def main() -> None:
    config = load_config("config.json")
    log_cfg = config.get("logging", {})
    setup_logging(log_cfg.get("log_file", "./logs/bot.log"), log_cfg.get("level", "INFO"))

    db = MemoryDatabase(config["database"]["db_path"])
    llm = LocalLLMEngine(config["llm"])
    decision = DecisionEngine(config["files"]["output_dir"])
    voice = VoiceProcessor(config["voice"])
    github_sync = GitHubSyncManager(
        config.get("github_sync", {}),
        db=db,
        log_file=log_cfg.get("log_file", "./logs/bot.log"),
        repo_root=".",
    )

    app = TelegramBotApp(
        config=config,
        db=db,
        llm=llm,
        decision=decision,
        voice=voice,
        github_sync=github_sync,
    )
    app.run()


if __name__ == "__main__":
    main()
