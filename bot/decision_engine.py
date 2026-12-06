import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple


@dataclass
class GeneratedArtifact:
    filename: str
    filepath: str
    content: str
    size_bytes: int


@dataclass
class DecisionResult:
    reply_text: str
    learned_facts: List[str] = field(default_factory=list)
    artifacts: List[GeneratedArtifact] = field(default_factory=list)


class DecisionEngine:
    """Modelo de programación estructurado para enrutar acciones, aprendizaje y creación de archivos."""

    FILE_PATTERN = re.compile(
        r'<file\s+name=["\']([^"\']+)["\']>\s*(.*?)\s*</file>',
        re.DOTALL | re.IGNORECASE,
    )
    LEARN_PATTERN = re.compile(
        r"<learn>\s*(.*?)\s*</learn>",
        re.DOTALL | re.IGNORECASE,
    )

    def __init__(self, output_dir: str) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _sanitize_filename(name: str) -> str:
        clean = Path(name.strip()).name
        clean = re.sub(r"[^a-zA-Z0-9._-]", "_", clean)
        return clean or "archivo_generado.txt"

    def process_llm_output(self, raw_output: str, user_id: int) -> DecisionResult:
        """Extrae etiquetas <file> y <learn> de la salida del LLM y materializa archivos."""
        learned: List[str] = [
            m.strip() for m in self.LEARN_PATTERN.findall(raw_output) if m.strip()
        ]
        artifacts: List[GeneratedArtifact] = []

        for raw_name, file_body in self.FILE_PATTERN.findall(raw_output):
            safe_name = self._sanitize_filename(raw_name)
            user_dir = self.output_dir / str(user_id)
            user_dir.mkdir(parents=True, exist_ok=True)
            target = user_dir / safe_name
            target.write_text(file_body, encoding="utf-8")
            artifacts.append(
                GeneratedArtifact(
                    filename=safe_name,
                    filepath=str(target),
                    content=file_body,
                    size_bytes=target.stat().st_size,
                )
            )

        clean_text = self.FILE_PATTERN.sub("", raw_output)
        clean_text = self.LEARN_PATTERN.sub("", clean_text).strip()

        if not clean_text and artifacts:
            names = ", ".join(a.filename for a in artifacts)
            clean_text = f"Archivo(s) generado(s): {names}"

        return DecisionResult(
            reply_text=clean_text,
            learned_facts=learned,
            artifacts=artifacts,
        )

    def build_explicit_file_prompt(self, filename: str, instruction: str) -> str:
        """Construye un prompt estructurado cuando el usuario usa /file."""
        safe_name = self._sanitize_filename(filename)
        return (
            f"Genera el archivo completo '{safe_name}' siguiendo exactamente esta solicitud "
            f"sin omitir código ni usar marcadores de posición:\n{instruction}\n\n"
            f'Envuelve el contenido completo dentro de <file name="{safe_name}">...</file>.'
        )

    @staticmethod
    def extract_auto_learning_heuristic(user_text: str) -> Optional[Tuple[str, str]]:
        """Detecta frases explícitas donde el usuario enseña una preferencia o dato."""
        lowered = user_text.lower().strip()
        triggers = (
            "recuerda que ",
            "aprende esto:",
            "aprende que ",
            "mi nombre es ",
            "prefiero que ",
            "siempre usa ",
        )
        for trig in triggers:
            if trig in lowered:
                return ("user_preference", user_text.strip())
        return None
