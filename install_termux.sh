#!/data/data/com.termux/files/usr/bin/bash
# Instalador oficial para Termux. No sincroniza datos con GitHub.
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$SCRIPT_DIR"
MODEL_URL='https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf?download=true'
MODEL_PATH="$REPO_DIR/models/modelo-local.gguf"

fail() {
  rc=$?
  printf '\nInstalación detenida (código %s). No compartas tu token.\n' "$rc" >&2
  exit "$rc"
}
trap fail ERR

if [ -z "${PREFIX:-}" ] || [[ "$PREFIX" != *com.termux* ]]; then
  echo 'Ejecuta este script en Termux para Android.' >&2
  exit 1
fi
if [ "$(dpkg --print-architecture 2>/dev/null || true)" != 'aarch64' ]; then
  echo 'Este instalador necesita Termux de 64 bits (aarch64); llama.cpp no está disponible para esta arquitectura.' >&2
  exit 1
fi

printf '\n==> Actualizando Termux e instalando paquetes nativos\n'
pkg update -y
pkg upgrade -y
pkg install -y git python python-pip curl llama-cpp
if ! command -v llama-server >/dev/null 2>&1; then
  echo 'No se encontró llama-server después de instalar llama-cpp. Actualiza Termux y sus repositorios antes de reintentar.' >&2
  exit 1
fi

cd "$REPO_DIR"
printf '\n==> Preparando Python\n'
if [ ! -f venv/pyvenv.cfg ] || ! grep -q 'include-system-site-packages = true' venv/pyvenv.cfg; then
  rm -rf venv
  python -m venv --system-site-packages venv
fi
# shellcheck disable=SC1091
source venv/bin/activate
python -m pip install --no-cache-dir 'python-telegram-bot[job-queue]>=21.0' 'python-dotenv>=1.0.1'
python -c 'import telegram, dotenv; print("Dependencias de Telegram verificadas.")'

printf '\n==> Descargando el modelo local\n'
mkdir -p models data logs memory_backup tmp_audio generated_files
if [ -s "$MODEL_PATH" ] && [ "$(wc -c < "$MODEL_PATH")" -lt 100000000 ]; then
  mv "$MODEL_PATH" "$MODEL_PATH.incompleto"
fi
if [ ! -s "$MODEL_PATH" ]; then
  touch "$MODEL_PATH.part"
  curl -fL -C - --retry 4 --retry-delay 2 "$MODEL_URL" -o "$MODEL_PATH.part"
  if [ "$(wc -c < "$MODEL_PATH.part")" -lt 100000000 ]; then
    echo 'La descarga del modelo quedó incompleta; revisa internet y vuelve a ejecutar.' >&2
    exit 1
  fi
  mv "$MODEL_PATH.part" "$MODEL_PATH"
else
  echo 'El modelo ya está descargado; se conservará.'
fi

printf '\n==> Configuración del acceso privado\n'
export BOT_TELEGRAM_USER_ID
read -r -p 'Tu ID numérico de Telegram (por ejemplo, el que muestra @userinfobot): ' BOT_TELEGRAM_USER_ID
if [[ ! "$BOT_TELEGRAM_USER_ID" =~ ^[0-9]+$ ]]; then
  echo 'El ID debe contener solo números.' >&2
  exit 1
fi
export BOT_TELEGRAM_USER_ID
python - <<'PY'
import getpass
import json
import os
from pathlib import Path

root = Path.cwd()
example = json.loads((root / 'config.example.json').read_text(encoding='utf-8'))
config_path = root / 'config.json'
config = json.loads(config_path.read_text(encoding='utf-8')) if config_path.exists() else example
for key, value in example.items():
    if key not in config:
        config[key] = value
    elif isinstance(value, dict) and isinstance(config[key], dict):
        for subkey, subvalue in value.items():
            config[key].setdefault(subkey, subvalue)

config['allowed_user_ids'] = [int(os.environ['BOT_TELEGRAM_USER_ID'])]
config['telegram_token'] = ''
config.setdefault('llm', {})['backend'] = 'llama-server'
config['llm']['model_path'] = './models/modelo-local.gguf'
config['llm']['n_ctx'] = 1024
config['llm']['n_threads'] = 2
config.setdefault('voice', {})['auto_voice_reply'] = False
sync = config.setdefault('github_sync', {})
sync['enabled'] = False
sync['sync_on_learn'] = False
(root / 'config.json').write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

# En una reinstalación, Enter conserva el token guardado localmente.
env_path = root / '.env'
old_token = ''
if env_path.exists():
    for line in env_path.read_text(encoding='utf-8').splitlines():
        if line.startswith('TELEGRAM_TOKEN='):
            old_token = line.split('=', 1)[1].strip()
            break
if old_token:
    typed = getpass.getpass('Ya existe un token guardado. Enter lo conserva; pega uno nuevo para cambiarlo: ').strip()
    token = typed or old_token
else:
    token = getpass.getpass('Pega el token de BotFather (entrada oculta): ').strip()
if not token:
    raise SystemExit('No se introdujo el token.')
lines = env_path.read_text(encoding='utf-8').splitlines() if env_path.exists() else []
lines = [line for line in lines if not line.startswith('TELEGRAM_TOKEN=')]
lines.append('TELEGRAM_TOKEN=' + token)
env_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
env_path.chmod(0o600)

# Exclusión local para instalaciones existentes que todavía no tengan .gitignore actualizado.
exclude = root / '.git' / 'info' / 'exclude'
if exclude.parent.exists():
    current = exclude.read_text(encoding='utf-8') if exclude.exists() else ''
    if '.env' not in current.splitlines():
        with exclude.open('a', encoding='utf-8') as f:
            if current and not current.endswith('\n'):
                f.write('\n')
            f.write('.env\nconfig.json\n')
print('Config guardada: acceso restringido a tu ID; sincronización GitHub apagada.')
PY

printf '\n==> Instalación terminada. Iniciando bot\n'
echo 'Deja Termux abierto para que el bot siga activo. Abre @Isaacv1bot y envíale /start.'
python main.py
