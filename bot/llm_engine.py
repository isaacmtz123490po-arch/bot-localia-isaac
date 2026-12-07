import atexit
import json
import logging
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class LocalLLMEngine:
    """Motor GGUF local: llama-server nativo en Termux o llama-cpp-python en otros equipos."""

    def __init__(self, llm_config: Dict[str, Any]) -> None:
        self.config = llm_config
        self.model_path = Path(llm_config['model_path']).expanduser()
        self.llm = None
        self.process: Optional[subprocess.Popen] = None
        self.log_handle = None
        self.port: Optional[int] = None
        if not self.model_path.is_file():
            raise FileNotFoundError(f"No se encontró el modelo GGUF en '{self.model_path}'.")

        backend = str(llm_config.get('backend', 'python')).lower()
        if backend == 'llama-server':
            self._start_server()
        elif backend == 'python':
            self._load_python_backend()
        else:
            raise ValueError("llm.backend debe ser 'python' o 'llama-server'.")

    def _load_python_backend(self) -> None:
        from llama_cpp import Llama

        logger.info('Cargando modelo GGUF local desde %s...', self.model_path)
        self.llm = Llama(
            model_path=str(self.model_path),
            n_ctx=int(self.config.get('n_ctx', 2048)),
            n_threads=int(self.config.get('n_threads', 4)),
            n_gpu_layers=int(self.config.get('n_gpu_layers', 0)),
            chat_format=self.config.get('chat_format', 'chatml'),
            verbose=False,
        )
        logger.info('Modelo local cargado correctamente.')

    def _start_server(self) -> None:
        binary = self.config.get('server_binary', 'llama-server')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.port = sock.getsockname()[1]

        log_path = Path(self.config.get('server_log', './logs/llama-server.log'))
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_handle = log_path.open('a', encoding='utf-8')
        command = [
            binary, '--model', str(self.model_path),
            '--host', '127.0.0.1', '--port', str(self.port),
            '--ctx-size', str(int(self.config.get('n_ctx', 1024))),
            '--threads', str(int(self.config.get('n_threads', 2))),
            '--n-gpu-layers', str(int(self.config.get('n_gpu_layers', 0))),
        ]
        logger.info('Iniciando llama-server local en 127.0.0.1:%s', self.port)
        try:
            self.process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL,
                stdout=self.log_handle, stderr=subprocess.STDOUT, close_fds=True,
            )
        except FileNotFoundError as exc:
            self.log_handle.close()
            raise RuntimeError(f"No se encontró {binary}. Instala el paquete nativo llama-cpp de Termux.") from exc

        atexit.register(self._stop_server)
        health_url = f'http://127.0.0.1:{self.port}/health'
        deadline = time.monotonic() + int(self.config.get('startup_timeout', 300))
        last_error = None
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(self._server_failure(log_path))
            try:
                with urllib.request.urlopen(health_url, timeout=3) as response:
                    if response.status == 200:
                        logger.info('Servidor y modelo local listos.')
                        return
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = exc
            time.sleep(2)
        self._stop_server()
        raise TimeoutError(
            f'llama-server no quedó listo tras {self.config.get("startup_timeout", 300)} s '
            f'(último error: {last_error}). Revisa {log_path}.'
        )

    @staticmethod
    def _server_failure(log_path: Path) -> str:
        try:
            tail = log_path.read_text(encoding='utf-8', errors='replace')[-4000:]
        except OSError:
            tail = '(no se pudo leer el registro del servidor)'
        return 'llama-server terminó durante el arranque. Revisa el registro:\n' + tail

    def _stop_server(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        if self.log_handle is not None and not self.log_handle.closed:
            self.log_handle.close()

    def _messages(self, system_prompt: str, history: List[Dict[str, str]],
                  user_message: str, learned_facts: List[str]) -> List[Dict[str, str]]:
        # Mantener un rol estable incluso si el config.json local conserva un prompt viejo.
        # Este bot se presenta como ayudante de programación, no como ejecutor de código.
        system = (
            'Eres Isaac, un asistente personal especializado en programación y desarrollo de software. '
            'Responde en español claro y directo, siguiendo exactamente lo que pide el usuario. '
            'Ayuda a escribir, explicar, corregir y mejorar código; propone soluciones para Python, '
            'JavaScript, HTML/CSS y Termux, y crea juegos o aplicaciones pequeñas cuando se solicite. '
            'Si la petición requiere código, entrega una solución completa y lista para probar; '
            'si piden un archivo, usa <file name="nombre.ext">contenido completo</file>. '
            'Explica brevemente cómo probarlo y señala dependencias o límites reales. '
            'No inventes que ejecutaste, instalaste o verificaste algo. No ejecutes ni afirmes ejecutar '
            'comandos en el teléfono: solo puedes explicar comandos para que el usuario decida correrlos. '
            'Prioriza solicitudes de programación; si la pregunta no es sobre programación, dilo brevemente '
            'y vuelve a ofrecer ayuda de código. No agregues funciones ni archivos que no pidieron.'
        )
        if system_prompt.strip():
            system += '\n\nPreferencias adicionales de configuración del usuario (si no contradicen el rol anterior):\n'
            system += system_prompt.strip()[:2000]
        # No se permite que una bandera heredada convierta el modelo en un ejecutor irrestricto.
        _ = self.config.get('unrestricted_mode', False)
        if learned_facts:
            facts_block = '\n'.join(f'- {fact}' for fact in learned_facts[-25:])
            system += f'\n\n[MEMORIA Y APRENDIZAJES PREVIOS DEL USUARIO]:\n{facts_block}'
        messages: List[Dict[str, str]] = [{'role': 'system', 'content': system}]
        for item in history:
            role = item.get('role', 'user')
            if role not in ('user', 'assistant'):
                role = 'user'
            messages.append({'role': role, 'content': item.get('content', '')})
        messages.append({'role': 'user', 'content': user_message})
        return messages

    def generate_chat_response(
        self,
        system_prompt: str,
        history: List[Dict[str, str]],
        user_message: str,
        learned_facts: List[str],
    ) -> str:
        messages = self._messages(system_prompt, history, user_message, learned_facts)
        if self.llm is not None:
            response = self.llm.create_chat_completion(
                messages=messages,
                max_tokens=int(self.config.get('max_tokens', 1024)),
                temperature=float(self.config.get('temperature', 0.7)),
                top_p=float(self.config.get('top_p', 0.95)),
            )
            return response['choices'][0]['message']['content'].strip()

        if self.process is None or self.process.poll() is not None or self.port is None:
            raise RuntimeError('llama-server no está activo; revisa logs/llama-server.log.')
        payload = json.dumps({
            'messages': messages,
            'max_tokens': int(self.config.get('max_tokens', 1024)),
            'temperature': float(self.config.get('temperature', 0.7)),
            'top_p': float(self.config.get('top_p', 0.95)),
            'stream': False,
        }).encode('utf-8')
        request = urllib.request.Request(
            f'http://127.0.0.1:{self.port}/v1/chat/completions',
            data=payload,
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=int(self.config.get('request_timeout', 600))) as response:
                result = json.loads(response.read().decode('utf-8'))
            return result['choices'][0]['message']['content'].strip()
        except Exception as exc:
            if self.process.poll() is not None:
                raise RuntimeError('llama-server se cerró; revisa logs/llama-server.log.') from exc
            raise RuntimeError(f'Falló la solicitud al motor local: {exc}') from exc
