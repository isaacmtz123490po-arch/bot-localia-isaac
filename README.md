# Bot Local de Telegram para Termux (IA Offline + Voz + Persistencia en GitHub)

Bot de Telegram autónomo, modular y privado diseñado para ejecutarse localmente en **Termux** (Android) sin depender de APIs de IA externas.

## Características
- **LLM local sin restricciones:** Inferencia offline con `llama-cpp-python` (modelos `.gguf` cuantizados).
- **Voz a Texto (STT) local:** Transcripción automática de notas de voz con `openai-whisper`.
- **Texto a Voz (TTS) local:** Generación de respuestas habladas con **Coqui TTS** (con respaldo automático a `espeak-ng`).
- **Motor de decisión y archivos dinámicos:** Genera archivos de código o texto y los envía directamente por Telegram.
- **Memoria persistente en SQLite + Respaldo automático en GitHub:** Guarda todo lo aprendido, el historial de conversaciones, los logs y el estado de la base de datos SQLite en `memory_backup/` y `data/bot_memory.db`, sincronizándolos automáticamente con tu repositorio de GitHub.

## Estructura del Proyecto
- `main.py`: Punto de entrada y configuración de logging.
- `bot/config.py`: Carga de `config.json` y variables seguras en `.env`.
- `bot/database.py`: Persistencia local en SQLite y exportación segura de snapshots.
- `bot/llm_engine.py`: Motor `llama-cpp-python` con inyección de aprendizajes previos.
- `bot/decision_engine.py`: Detección de aprendizajes (`<learn>`) y generación de archivos (`<file>`).
- `bot/voice_processor.py`: Pipeline local Whisper + Coqui TTS / `espeak-ng` + `ffmpeg`.
- `bot/github_sync.py`: Exportación de JSON/Markdown/SQLite/logs y sincronización automática con `git push`.
- `bot/telegram_handler.py`: Manejador de comandos, mensajes, notas de voz y sincronización programada.
- `install_termux.sh`: Instalador de dependencias y compilación en Termux.

## Instalación rápida en Termux
1. Descomprime el proyecto y entra a la carpeta:
   ```bash
   chmod +x install_termux.sh
   ./install_termux.sh
   ```
2. Descarga un modelo `.gguf` compatible (ej. Qwen2.5 o Llama-3 cuantizado Q4_K_M) y colócalo en `models/modelo-local.gguf`.
3. Configura tus credenciales en `.env`:
   ```env
   TELEGRAM_TOKEN=tu_token_de_botfather
   GITHUB_TOKEN=ghp_tu_personal_access_token
   GITHUB_REPO_URL=https://github.com/tu-usuario/tu-repositorio.git
   GITHUB_BRANCH=main
   ```
4. Ejecuta el bot:
   ```bash
   source venv/bin/activate
   python main.py
   ```

## Subir el repositorio por primera vez a GitHub
```bash
git remote add origin https://github.com/tu-usuario/tu-repositorio.git
git push -u origin main
```

## Comandos de Telegram
- `/learn <dato>`: Guarda un dato o regla permanentemente y sincroniza con GitHub.
- `/memory`: Muestra los aprendizajes almacenados.
- `/file <nombre.ext> <instrucción>`: Crea un archivo y lo envía al chat.
- `/voice on|off`: Activa o desactiva respuestas en nota de voz.
- `/sync`: Fuerza una copia de seguridad inmediata (aprendizajes, historial, logs y BD) a GitHub.
- `/reset`: Limpia el historial reciente sin borrar lo aprendido.
