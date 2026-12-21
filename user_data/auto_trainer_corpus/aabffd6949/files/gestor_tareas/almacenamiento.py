import json
from pathlib import Path
from typing import Dict, List, Optional

class AlmacenJSON:
    def __init__(self, ruta_archivo: str = "tareas.json") -> None:
        self.ruta = Path(ruta_archivo)

    def cargar(self) -> List[Dict[str, object]]:
        if not self.ruta.exists():
            return []
        contenido = self.ruta.read_text(encoding="utf-8").strip()
        if not contenido:
            return []
        datos = json.loads(contenido)
        return datos if isinstance(datos, list) else []

    def guardar(self, tareas: List[Dict[str, object]]) -> None:
        self.ruta.write_text(
            json.dumps(tareas, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def limpiar(self) -> None:
        if self.ruta.exists():
            self.ruta.unlink()
