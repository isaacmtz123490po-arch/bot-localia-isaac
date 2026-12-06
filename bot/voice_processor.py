import logging
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class VoiceProcessor:
    """Pipeline local de Voz a Texto (Whisper) y Texto a Voz (Coqui TTS / espeak-ng)."""

    def __init__(self, voice_config: Dict[str, Any]) -> None:
        self.config = voice_config
        self.temp_dir = Path(voice_config.get("temp_audio_dir", "./tmp_audio"))
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.language = voice_config.get("language", "es")
        self.whisper_model_name = voice_config.get("whisper_model", "base")
        self.tts_backend = voice_config.get("tts_backend", "coqui")
        self.coqui_model_name = voice_config.get(
            "coqui_model", "tts_models/es/css10/vits"
        )

        self._whisper_model = None
        self._coqui_tts = None

    def _get_whisper(self):
        if self._whisper_model is None:
            import whisper

            logger.info("Cargando modelo Whisper local (%s)...", self.whisper_model_name)
            self._whisper_model = whisper.load_model(self.whisper_model_name)
        return self._whisper_model

    def _get_coqui(self):
        if self._coqui_tts is None:
            from TTS.api import TTS

            logger.info("Cargando modelo Coqui TTS (%s)...", self.coqui_model_name)
            self._coqui_tts = TTS(model_name=self.coqui_model_name, progress_bar=False)
        return self._coqui_tts

    def transcribe_audio(self, input_audio_path: str) -> str:
        """Transcribe una nota de voz (.ogg/.wav/.mp3) usando Whisper local."""
        wav_path = self.temp_dir / f"{uuid.uuid4().hex}.wav"
        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    input_audio_path,
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    str(wav_path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            model = self._get_whisper()
            result = model.transcribe(str(wav_path), language=self.language)
            return result.get("text", "").strip()
        finally:
            if wav_path.exists():
                wav_path.unlink()

    def synthesize_speech(self, text: str) -> Optional[str]:
        """Convierte texto a nota de voz (.ogg Opus) localmente usando Coqui TTS o espeak-ng."""
        clean_text = text.strip()
        if not clean_text:
            return None

        wav_path = self.temp_dir / f"{uuid.uuid4().hex}.wav"
        ogg_path = self.temp_dir / f"{uuid.uuid4().hex}.ogg"

        try:
            synthesized = False
            if self.tts_backend == "coqui":
                try:
                    tts = self._get_coqui()
                    tts.tts_to_file(text=clean_text, file_path=str(wav_path))
                    synthesized = True
                except Exception as exc:
                    logger.warning(
                        "Coqui TTS no disponible (%s). Usando espeak-ng como respaldo.",
                        exc,
                    )

            if not synthesized:
                if shutil.which("espeak-ng"):
                    subprocess.run(
                        [
                            "espeak-ng",
                            "-v",
                            self.language,
                            "-w",
                            str(wav_path),
                            clean_text,
                        ],
                        check=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    synthesized = True
                else:
                    logger.error("No hay backend TTS disponible (ni Coqui ni espeak-ng).")
                    return None

            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(wav_path),
                    "-c:a",
                    "libopus",
                    "-b:a",
                    "48k",
                    str(ogg_path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return str(ogg_path)
        finally:
            if wav_path.exists():
                wav_path.unlink()
