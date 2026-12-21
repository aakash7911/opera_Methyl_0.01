import tempfile
import unittest
from pathlib import Path

from gestor_tareas.almacenamiento import AlmacenJSON
from gestor_tareas.servicio import ServicioTareas

class TestServicioTareas(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        ruta_temporal = Path(self.temp_dir.name) / "test_tareas.json"
        self.almacen = AlmacenJSON(str(ruta_temporal))
        self.servicio = ServicioTareas(self.almacen)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_flujo_completo_tareas(self) -> None:
        t1 = self.servicio.agregar_tarea("Escribir documentación", "alta")
        t2 = self.servicio.agregar_tarea("Revisar pull request", "baja")
        self.assertEqual(t1["id"], 1)
        self.assertEqual(t2["id"], 2)

        self.servicio.completar_tarea(1)
        pendientes = self.servicio.listar_tareas(solo_pendientes=True)
        self.assertEqual(len(pendientes), 1)
        self.assertEqual(pendientes[0]["id"], 2)

        eliminada = self.servicio.eliminar_tarea(2)
        self.assertTrue(eliminada)
        self.assertEqual(len(self.servicio.listar_tareas()), 1)

    def test_validaciones_entrada(self) -> None:
        with self.assertRaises(ValueError):
            self.servicio.agregar_tarea("   ", "media")
        with self.assertRaises(ValueError):
            self.servicio.agregar_tarea("Tarea válida", "urgente")
        with self.assertRaises(KeyError):
            self.servicio.completar_tarea(999)

if __name__ == "__main__":
    unittest.main()
