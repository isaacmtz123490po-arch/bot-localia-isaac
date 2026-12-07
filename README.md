# Bot local para Telegram (Termux / Android)

Asistente personal de programación para Telegram con generación local mediante modelos GGUF. Ayuda a escribir y explicar código, corregir errores y crear proyectos pequeños. El proyecto guarda historial y aprendizajes en SQLite local. La sincronización con GitHub viene desactivada para no publicar conversaciones por accidente.

## Instalación recomendada en Termux

Usa una versión actual de Termux instalada desde F-Droid o GitHub. Se requiere Android/Termux de 64 bits (`aarch64`) y espacio libre para Python, el motor y un modelo GGUF de unos 491 MB. La velocidad y memoria disponibles dependen del teléfono.

```bash
pkg update -y && pkg upgrade -y
pkg install -y git curl
cd "$HOME"
git clone https://github.com/isaacmtz123490po-arch/bot-localia-isaac.git Isaac
cd Isaac
bash install_termux.sh
```

El instalador:
- instala `llama-cpp` desde los paquetes de Termux (no compila `llama-cpp-python` ni NumPy con pip);
- descarga el modelo GGUF y permite reanudar la descarga;
- pide tu ID numérico de Telegram y el token de BotFather con entrada oculta;
- guarda las credenciales en `.env`, fuera del seguimiento de Git;
- crea `config.json` local con acceso limitado a ese ID;
- deja desactivadas las copias/sincronizaciones a GitHub;
- inicia el bot al terminar.

No subas `.env`, `config.json`, la base de datos, registros ni respaldos a un repositorio público. Si escribiste un token en un archivo público o lo compartiste, revócalo con BotFather y genera otro.

## Arranque posterior

```bash
cd "$HOME/bot-localia-isaac"
source venv/bin/activate
python main.py
```

En Telegram abre el bot, envíale `/start` y luego mensajes de texto. Para pedirle una app o juego pequeño, usa `/project nombre idea`; por ejemplo: `/project nave Un juego de naves con controles táctiles para Android`. El bot genera un ZIP con los archivos y **no ejecuta automáticamente el código**. Revisa el contenido antes de abrirlo o correrlo.

El generador es experimental: el modelo local Qwen 0.5B es pequeño y no equivale a CODEX/Codex; puede producir código incompleto o con errores, sobre todo en proyectos grandes. Conviene pedirle una función pequeña cada vez. El bot debe permanecer ejecutándose en Termux; Android puede detener procesos en segundo plano según sus ajustes de batería.

La generación de proyectos se hace dentro de una carpeta aislada de salida (`generated_files/projects/`); no se permite escribir rutas fuera de ella ni ejecutar comandos arbitrarios generados por el modelo.

## Limitaciones actuales

- El instalador de Termux configura conversación de texto. Whisper para transcribir audios y Coqui TTS no se instalan automáticamente porque sus dependencias nativas pueden fallar en Android.
- La respuesta se genera localmente, sin cargo por llamada a una API de IA, pero usa CPU, memoria, batería y datos para Telegram/descargas.
- Si `llama-server` no arranca, revisa `logs/llama-server.log`.
- `/sync` no subirá datos mientras `github_sync.enabled` siga desactivado.

## Instalación fuera de Termux

El backend Python requiere `llama-cpp-python` compatible con el sistema y sus herramientas de compilación. Instala las dependencias de `requirements.txt`, ajusta `config.json` a tu entorno y define `llm.backend` como `python`. En Termux usa el instalador anterior.
