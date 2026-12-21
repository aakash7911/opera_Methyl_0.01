from typing import Dict, List, Optional

from gestor_tareas.almacenamiento import AlmacenJSON

class ServicioTareas:
    def __init__(self, almacen: Optional[AlmacenJSON] = None) -> None:
        self.almacen = almacen or AlmacenJSON()

    def agregar_tarea(self, titulo: str, prioridad: str = "media") -> Dict[str, object]:
        titulo_limpio = titulo.strip()
        if not titulo_limpio:
            raise ValueError("El título de la tarea no puede estar vacío.")

        prioridad_limpia = prioridad.strip().lower()
        if prioridad_limpia not in ("baja", "media", "alta"):
            raise ValueError("La prioridad debe ser baja, media o alta.")

        tareas = self.almacen.cargar()
        siguiente_id = max((int(t.get("id", 0)) for t in tareas), default=0) + 1
        nueva_tarea: Dict[str, object] = {
            "id": siguiente_id,
            "titulo": titulo_limpio,
            "prioridad": prioridad_limpia,
            "completada": False,
        }
        tareas.append(nueva_tarea)
        self.almacen.guardar(tareas)
        return nueva_tarea

    def listar_tareas(self, solo_pendientes: bool = False) -> List[Dict[str, object]]:
        tareas = self.almacen.cargar()
        if solo_pendientes:
            return [t for t in tareas if not bool(t.get("completada", False))]
        return tareas

    def completar_tarea(self, tarea_id: int) -> Dict[str, object]:
        tareas = self.almacen.cargar()
        for tarea in tareas:
            if int(tarea.get("id", -1)) == tarea_id:
                tarea["completada"] = True
                self.almacen.guardar(tareas)
                return tarea
        raise KeyError(f"No se encontró la tarea con id {tarea_id}.")

    def eliminar_tarea(self, tarea_id: int) -> bool:
        tareas = self.almacen.cargar()
        filtradas = [t for t in tareas if int(t.get("id", -1)) != tarea_id]
        if len(filtradas) == len(tareas):
            return False
        self.almacen.guardar(filtradas)
        return True
