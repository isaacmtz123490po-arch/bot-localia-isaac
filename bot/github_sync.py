import json
import logging
import shutil
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse, urlunparse

from bot.database import MemoryDatabase

logger = logging.getLogger(__name__)


class GitHubSyncManager:
    """Sincroniza persistentemente todo lo aprendido, historial, logs y estado SQLite hacia GitHub."""

    def __init__(
        self,
        sync_config: Dict[str, Any],
        db: MemoryDatabase,
        log_file: str,
        repo_root: str = ".",
    ) -> None:
        self.config = sync_config
        self.db = db
        self.log_file = Path(log_file)
        self.repo_root = Path(repo_root).resolve()
        self.backup_dir = (self.repo_root / sync_config.get("backup_dir", "./memory_backup")).resolve()
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _run_git(self, args: List[str], check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *args],
            cwd=str(self.repo_root),
            capture_output=True,
            text=True,
            check=check,
        )

    def _authenticated_remote_url(self) -> Optional[str]:
        repo_url = (self.config.get("repo_url") or "").strip()
        token = (self.config.get("token") or "").strip()
        if not repo_url:
            return None
        if token and repo_url.startswith("https://"):
            parsed = urlparse(repo_url)
            netloc = f"x-access-token:{token}@{parsed.netloc}"
            return urlunparse(parsed._replace(netloc=netloc))
        return repo_url

    def _ensure_git_repo(self) -> None:
        if not (self.repo_root / ".git").exists():
            self._run_git(["init", "-b", self.config.get("branch", "main")])

        self._run_git(
            ["config", "user.name", self.config.get("git_user_name", "TermuxBot")]
        )
        self._run_git(
            ["config", "user.email", self.config.get("git_user_email", "bot@termux.local")]
        )

        remote_name = self.config.get("remote_name", "origin")
        remote_url = self._authenticated_remote_url()
        if remote_url:
            existing = self._run_git(["remote", "get-url", remote_name], check=False)
            if existing.returncode == 0:
                self._run_git(["remote", "set-url", remote_name, remote_url])
            else:
                self._run_git(["remote", "add", remote_name, remote_url])

    def export_snapshots(self) -> List[Path]:
        """Exporta JSON, Markdown de aprendizajes, snapshot SQLite y logs para versionado."""
        exported_paths: List[Path] = []
        data = self.db.export_all_tables()

        # 1. Respaldo JSON completo (historial, usuarios, aprendizajes, archivos)
        full_json_path = self.backup_dir / "full_memory_snapshot.json"
        full_json_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        exported_paths.append(full_json_path)

        # 2. Documento legible con todo lo aprendido por el bot
        learned_md_path = self.backup_dir / "learned_knowledge.md"
        lines = [
            "# Base de Conocimiento Aprendida",
            "",
            f"Última actualización (UTC): {data['exported_at']}",
            "",
        ]
        if data["learning_logs"]:
            for item in data["learning_logs"]:
                lines.append(
                    f"- **[{item['category']}]** (user `{item['user_id']}`, `{item['created_at']}`): {item['fact']}"
                )
        else:
            lines.append("_Sin aprendizajes registrados todavía._")

        learned_md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        exported_paths.append(learned_md_path)

        # 3. Copia consistente del estado binario SQLite
        if self.config.get("include_db_binary", True):
            db_snapshot = self.backup_dir / "bot_memory_snapshot.db"
            self.db.create_consistent_backup(str(db_snapshot))
            exported_paths.append(db_snapshot)

        # 4. Copia de logs actuales
        if self.config.get("include_logs", True) and self.log_file.exists():
            log_snapshot = self.backup_dir / "bot.log"
            shutil.copy2(self.log_file, log_snapshot)
            exported_paths.append(log_snapshot)

        return exported_paths

    def sync_now(self, reason: str = "auto") -> Tuple[bool, str]:
        """Exporta estado actual, hace commit si hay cambios y ejecuta git push."""
        if not self.config.get("enabled", True):
            return False, "Sincronización con GitHub deshabilitada en config.json."

        with self._lock:
            try:
                self._ensure_git_repo()
                self.export_snapshots()

                # Agregar carpeta de respaldo, BD y logs
                self._run_git(["add", str(self.backup_dir)])
                if Path(self.db.db_path).exists():
                    self._run_git(["add", "-f", self.db.db_path], check=False)
                if self.log_file.exists():
                    self._run_git(["add", "-f", str(self.log_file)], check=False)

                status = self._run_git(["status", "--porcelain"])
                if not status.stdout.strip():
                    return True, "Sin cambios nuevos para sincronizar."

                ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
                commit_msg = f"sync({reason}): memoria, historial y BD [{ts}]"
                self._run_git(["commit", "-m", commit_msg])

                remote_url = self._authenticated_remote_url()
                if not remote_url:
                    return (
                        True,
                        "Commit local guardado. Configura GITHUB_REPO_URL para habilitar git push.",
                    )

                remote_name = self.config.get("remote_name", "origin")
                branch = self.config.get("branch", "main")
                push = self._run_git(["push", "-u", remote_name, branch], check=False)
                if push.returncode != 0:
                    err = (push.stderr or push.stdout).strip()
                    logger.error("Error en git push: %s", err)
                    return False, f"Commit local creado, pero falló git push: {err}"

                logger.info("Sincronización con GitHub completada (%s).", reason)
                return True, f"Sincronizado en GitHub ({branch}) correctamente."
            except Exception as exc:
                logger.exception("Error inesperado en GitHubSyncManager.sync_now")
                return False, f"Error de sincronización: {exc}"
