import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, List

from telegram import Update
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from bot.database import MemoryDatabase
from bot.decision_engine import DecisionEngine
from bot.github_sync import GitHubSyncManager
from bot.llm_engine import LocalLLMEngine
from bot.voice_processor import VoiceProcessor
from bot.project_builder import ProjectBuilder

logger = logging.getLogger(__name__)


class TelegramBotApp:
    """Controlador principal de Telegram (polling, texto, voz, archivos y sync)."""

    def __init__(
        self,
        config: Dict[str, Any],
        db: MemoryDatabase,
        llm: LocalLLMEngine,
        decision: DecisionEngine,
        voice: VoiceProcessor,
        github_sync: GitHubSyncManager,
    ) -> None:
        self.config = config
        self.db = db
        self.llm = llm
        self.decision = decision
        self.voice = voice
        self.github_sync = github_sync
        self.project_builder = ProjectBuilder(config["files"]["output_dir"])
        self.allowed_ids: List[int] = config.get("allowed_user_ids", [])

    def _is_authorized(self, user_id: int) -> bool:
        # Una lista vacía nunca debe abrir el bot públicamente.
        return bool(self.allowed_ids) and user_id in self.allowed_ids

    async def _register_user(self, update: Update) -> int:
        user = update.effective_user
        self.db.upsert_user(user.id, user.username, user.first_name)
        return user.id

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._register_user(update)
        if not self._is_authorized(user_id):
            await update.message.reply_text("Acceso no autorizado.")
            return

        await update.message.reply_text(
            "Soy tu asistente de programación en Termux. Puedo ayudarte con código, errores y proyectos pequeños.\n\n"
            "Comandos:\n"
            "/learn <dato> - Enseñarme algo de forma permanente\n"
            "/memory - Ver lo que he aprendido\n"
            "/file <nombre.ext> <instrucción> - Crear y enviar un archivo\n"
            "/project <nombre> <idea> - Crear una app/juego y enviarlo en ZIP\n"
            "/voice on|off - Activar o desactivar respuestas por nota de voz\n"
            "/sync - Respaldar memoria, historial, logs y BD en GitHub ahora\n"
            "/reset - Limpiar historial de conversación reciente"
        )

    async def cmd_learn(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._register_user(update)
        if not self._is_authorized(user_id):
            return

        fact = " ".join(context.args).strip()
        if not fact:
            await update.message.reply_text("Uso: /learn <dato o instrucción a recordar>")
            return

        self.db.add_learning(user_id, fact, category="manual", source="command")
        msg = "Aprendizaje guardado en SQLite."
        if self.config.get("github_sync", {}).get("sync_on_learn", True):
            ok, sync_msg = await asyncio.to_thread(self.github_sync.sync_now, "learn")
            msg += f"\nGitHub: {sync_msg}" if ok else f"\nAviso GitHub: {sync_msg}"
        await update.message.reply_text(msg)

    async def cmd_memory(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._register_user(update)
        if not self._is_authorized(user_id):
            return

        items = self.db.get_learnings(user_id)
        if not items:
            await update.message.reply_text("Aún no hay aprendizajes guardados.")
            return

        lines = [f"- [{i['category']}] {i['fact']}" for i in items[-25:]]
        await update.message.reply_text("Aprendizajes guardados:\n" + "\n".join(lines))

    async def cmd_voice(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._register_user(update)
        if not self._is_authorized(user_id):
            return

        arg = context.args[0].lower() if context.args else ""
        if arg == "on":
            self.db.set_voice_enabled(user_id, True)
            await update.message.reply_text("Respuestas de voz activadas.")
        elif arg == "off":
            self.db.set_voice_enabled(user_id, False)
            await update.message.reply_text("Respuestas de voz desactivadas.")
        else:
            state = "activadas" if self.db.is_voice_enabled(user_id) else "desactivadas"
            await update.message.reply_text(f"Respuestas de voz actualmente {state}. Usa /voice on|off")

    async def cmd_reset(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._register_user(update)
        if not self._is_authorized(user_id):
            return

        self.db.clear_history(user_id)
        await update.message.reply_text("Historial de conversación reciente limpiado (los aprendizajes se conservan).")

    async def cmd_sync(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._register_user(update)
        if not self._is_authorized(user_id):
            return

        await update.message.reply_text("Sincronizando memoria, historial, logs y BD con GitHub...")
        _, status_msg = await asyncio.to_thread(self.github_sync.sync_now, "manual")
        await update.message.reply_text(status_msg)

    async def cmd_file(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._register_user(update)
        if not self._is_authorized(user_id):
            return

        if len(context.args) < 2:
            await update.message.reply_text("Uso: /file <nombre.ext> <instrucción>")
            return

        filename = context.args[0]
        instruction = " ".join(context.args[1:])
        prompt = self.decision.build_explicit_file_prompt(filename, instruction)
        await self._process_prompt(update, user_id, prompt, input_type="command_file", force_voice=False)

    async def cmd_project(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._register_user(update)
        if not self._is_authorized(user_id):
            return
        if len(context.args) < 2:
            await update.message.reply_text(
                "Uso: /project <nombre> <qué quieres crear>\n"
                "Ejemplo: /project nave Un juego de naves con controles táctiles para Android"
            )
            return

        project_name = context.args[0]
        idea = " ".join(context.args[1:]).strip()
        project_prompt = (
            "Crea un proyecto completo y pequeño según la idea del usuario. "
            "Elige una app web HTML/CSS/JavaScript de un solo index.html para juegos o interfaces visuales; "
            "si el usuario pide explícitamente una utilidad de terminal, crea un programa Python sencillo. "
            "Devuelve solo archivos completos usando etiquetas exactas <file name=\"ruta/archivo.ext\">contenido</file>. "
            "No uses bloques Markdown alrededor de las etiquetas, no pongas instrucciones de terminal ni ejecutes código. "
            "Mantén las rutas relativas, usa como máximo 4 archivos y evita dependencias externas cuando sea posible. "
            f"Nombre del proyecto: {project_name}. Idea solicitada: {idea}"
        )
        history = self.db.get_recent_messages(
            user_id, limit=int(self.config["database"].get("max_history_messages", 20))
        )
        learned_facts = [item["fact"] for item in self.db.get_learnings(user_id)]
        self.db.add_message(user_id, "user", f"/project {project_name} {idea}", input_type="command_project")
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="upload_document")

        try:
            raw_reply = await asyncio.to_thread(
                self.llm.generate_chat_response,
                self.config["llm"]["system_prompt"],
                history,
                project_prompt,
                learned_facts,
            )
            archive, files = await asyncio.to_thread(
                self.project_builder.build, raw_reply, user_id, project_name
            )
        except Exception as exc:
            logger.exception("No se pudo crear el proyecto para el usuario %s", user_id)
            await update.message.reply_text(
                "No pude armar el proyecto esta vez. El modelo local es pequeño y a veces no entrega "
                "los archivos en el formato esperado; prueba con una idea más sencilla."
            )
            return

        file_list = ", ".join(files)
        reply = f"Proyecto listo: {archive.stem}. Incluye: {file_list}.\nNo ejecuté el código; revisa el ZIP antes de abrirlo."
        self.db.add_message(user_id, "assistant", reply, input_type="text")
        self.db.log_generated_file(user_id, archive.name, str(archive), archive.stat().st_size)
        with archive.open("rb") as project_file:
            await update.message.reply_document(
                document=project_file,
                filename=archive.name,
                caption=reply[:900],
            )

    async def handle_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._register_user(update)
        if not self._is_authorized(user_id):
            return

        text = (update.message.text or "").strip()
        if not text:
            return
        await self._process_prompt(update, user_id, text, input_type="text", force_voice=False)

    async def handle_voice(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._register_user(update)
        if not self._is_authorized(user_id):
            return

        voice_obj = update.message.voice or update.message.audio
        if not voice_obj:
            return

        tg_file = await context.bot.get_file(voice_obj.file_id)
        local_ogg = Path(self.config["voice"]["temp_audio_dir"]) / f"{voice_obj.file_unique_id}.ogg"
        await tg_file.download_to_drive(str(local_ogg))

        try:
            try:
                transcript = await asyncio.to_thread(self.voice.transcribe_audio, str(local_ogg))
            except Exception:
                logger.exception("No se pudo transcribir audio en este Termux")
                await update.message.reply_text(
                    "La transcripción de notas de voz no está instalada en este dispositivo. "
                    "Por ahora, envíame un mensaje de texto."
                )
                return
        finally:
            if local_ogg.exists():
                local_ogg.unlink()

        if not transcript:
            await update.message.reply_text("No pude transcribir el audio. Intenta hablar más cerca del micrófono.")
            return

        await update.message.reply_text(f"Transcripción: {transcript}")
        await self._process_prompt(update, user_id, transcript, input_type="voice", force_voice=True)

    async def _process_prompt(
        self,
        update: Update,
        user_id: int,
        user_text: str,
        input_type: str,
        force_voice: bool,
    ) -> None:
        heuristic = self.decision.extract_auto_learning_heuristic(user_text)
        learned_something = False
        if heuristic:
            cat, fact = heuristic
            self.db.add_learning(user_id, fact, category=cat, source="heuristic")
            learned_something = True

        history = self.db.get_recent_messages(
            user_id, limit=int(self.config["database"].get("max_history_messages", 20))
        )
        learned_facts = [item["fact"] for item in self.db.get_learnings(user_id)]

        self.db.add_message(user_id, "user", user_text, input_type=input_type)

        try:
            raw_reply = await asyncio.to_thread(
                self.llm.generate_chat_response,
                self.config["llm"]["system_prompt"],
                history,
                user_text,
                learned_facts,
            )
        except Exception:
            logger.exception("Falló la generación local para el usuario %s", user_id)
            await update.message.reply_text(
                "No pude generar la respuesta. Revisa si el modelo local sigue activo e inténtalo de nuevo."
            )
            return

        decision_res = self.decision.process_llm_output(raw_reply, user_id)

        for fact in decision_res.learned_facts:
            self.db.add_learning(user_id, fact, category="llm_extracted", source="auto")
            learned_something = True

        self.db.add_message(user_id, "assistant", decision_res.reply_text, input_type="text")

        if decision_res.reply_text:
            await update.message.reply_text(decision_res.reply_text)

        for artifact in decision_res.artifacts:
            self.db.log_generated_file(
                user_id, artifact.filename, artifact.filepath, artifact.size_bytes
            )
            with open(artifact.filepath, "rb") as f:
                await update.message.reply_document(document=f, filename=artifact.filename)

        should_reply_voice = (
            force_voice or self.config["voice"].get("auto_voice_reply", True)
        ) and self.db.is_voice_enabled(user_id)

        if should_reply_voice and decision_res.reply_text:
            ogg_out = await asyncio.to_thread(
                self.voice.synthesize_speech, decision_res.reply_text
            )
            if ogg_out:
                try:
                    with open(ogg_out, "rb") as vf:
                        await update.message.reply_voice(voice=vf)
                finally:
                    Path(ogg_out).unlink(missing_ok=True)

        if learned_something and self.config.get("github_sync", {}).get("sync_on_learn", True):
            await asyncio.to_thread(self.github_sync.sync_now, "auto_learn")

    async def _periodic_sync_job(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        await asyncio.to_thread(self.github_sync.sync_now, "scheduled")

    def run(self) -> None:
        token = self.config.get("telegram_token", "").strip()
        if not token or token == "TU_TOKEN_DE_TELEGRAM_AQUI":
            raise ValueError("Debes configurar TELEGRAM_TOKEN en .env o config.json.")

        app: Application = ApplicationBuilder().token(token).build()

        app.add_handler(CommandHandler("start", self.cmd_start))
        app.add_handler(CommandHandler("help", self.cmd_start))
        app.add_handler(CommandHandler("learn", self.cmd_learn))
        app.add_handler(CommandHandler("memory", self.cmd_memory))
        app.add_handler(CommandHandler("voice", self.cmd_voice))
        app.add_handler(CommandHandler("reset", self.cmd_reset))
        app.add_handler(CommandHandler("sync", self.cmd_sync))
        app.add_handler(CommandHandler("file", self.cmd_file))
        app.add_handler(CommandHandler("project", self.cmd_project))
        app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, self.handle_voice))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_text))

        interval_min = int(self.config.get("github_sync", {}).get("sync_interval_minutes", 15))
        if self.config.get("github_sync", {}).get("enabled", True) and interval_min > 0:
            app.job_queue.run_repeating(
                self._periodic_sync_job,
                interval=interval_min * 60,
                first=interval_min * 60,
            )

        logger.info("Bot de Telegram local iniciado. Esperando mensajes (polling)...")
        app.run_polling()
