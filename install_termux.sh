#!/data/data/com.termux/files/usr/bin/bash
set -e

echo "=== 1. Actualizando paquetes de Termux ==="
pkg update -y && pkg upgrade -y

echo "=== 2. Instalando dependencias del sistema y compilación ==="
pkg install -y python git clang cmake ninja make ffmpeg sqlite espeak-ng rust binutils pkg-config

echo "=== 3. Creando entorno virtual ==="
python -m venv venv
source venv/bin/activate

pip install --upgrade pip wheel setuptools

echo "=== 4. Instalando python-telegram-bot, dotenv y pydantic ==="
pip install "python-telegram-bot[job-queue]>=21.0" python-dotenv pydantic

echo "=== 5. Compilando e instalando llama-cpp-python (CPU optimizado para Termux) ==="
CMAKE_ARGS="-DGGML_BLAS=OFF" pip install --no-cache-dir llama-cpp-python

echo "=== 6. Instalando Whisper local ==="
pip install --no-cache-dir openai-whisper

echo "=== 7. Intentando instalar Coqui TTS (opcional si el dispositivo tiene suficiente RAM) ==="
if ! pip install --no-cache-dir TTS; then
  echo "[AVISO] No se pudo instalar Coqui TTS (común en algunos dispositivos ARM). El bot usará espeak-ng como respaldo automático."
fi

echo "=== 8. Creando carpetas del proyecto ==="
mkdir -p models data memory_backup logs tmp_audio generated_files

if [ ! -f config.json ]; then
  cp config.example.json config.json
  echo "Creado config.json desde config.example.json"
fi

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Creado .env desde .env.example"
fi

echo "=== Instalación completada ==="
echo "1. Coloca tu modelo .gguf en ./models/modelo-local.gguf"
echo "2. Edita .env con TELEGRAM_TOKEN, GITHUB_TOKEN y GITHUB_REPO_URL"
echo "3. Ejecuta: source venv/bin/activate && python main.py"
