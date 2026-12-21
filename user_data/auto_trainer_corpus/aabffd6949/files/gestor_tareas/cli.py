import argparse
import sys
from typing import List, Optional

from gestor_tareas.servicio import ServicioTareas

def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gestor_tareas",
        description="Gestor sencillo de tareas desde la línea de comandos.",
    )
    parser.add_argument(
        "--archivo",
        default="tareas.json",
        help="Ruta del archivo JSON donde se guardan las tareas.",
    )
    subparsers = parser.add_subparsers(dest="comando", required=True)

    parser_agregar = subparsers.add_parser("agregar", help="Agrega una nueva tarea.")
    parser_agregar.add_argument("titulo", help="Título de la tarea.")
    parser_agregar.add_argument(
        "--prioridad",
        default="media",
        choices=("baja", "media", "alta"),
        help="Prioridad de la tarea.",
    )

    parser_listar = subparsers.add_parser("listar", help="Lista las tareas guardadas.")
    parser_listar.add_argument(
        "--pendientes",
        action="store_true",
        help="Muestra únicamente las tareas pendientes.",
    )

    parser_completar = subparsers.add_parser("completar", help="Marca una tarea como completada.")
    parser_completar.add_argument("id", type=int, help="Identificador numérico de la tarea.")

    parser_eliminar = subparsers.add_parser("eliminar", help="Elimina una tarea por su id.")
    parser_eliminar.add_argument("id", type=int, help="Identificador numérico de la tarea.")

    return parser

def ejecutar(argv: Optional[List[str]] = None) -> int:
    parser = construir_parser()
    args = parser.parse_args(argv)
    servicio = ServicioTareas()
    servicio.almacen.ruta = servicio.almacen.ruta.__class__(args.archivo)

    try:
        if args.comando == "agregar":
            tarea = servicio.agregar_tarea(args.titulo, args.prioridad)
            print(f"Tarea creada con id {tarea['id']}: {tarea['titulo']} ({tarea['prioridad']})")
            return 0

        if args.comando == "listar":
            tareas = servicio.listar_tareas(solo_pendientes=args.pendientes)
            if not tareas:
                print("No hay tareas para mostrar.")
                return 0
            for t in tareas:
                estado = "HECHA" if t.get("completada") else "PENDIENTE"
                print(f"#{t['id']} [{estado}] ({t['prioridad']}) {t['titulo']}")
            return 0

        if args.comando == "completar":
            tarea = servicio.completar_tarea(args.id)
            print(f"Tarea #{tarea['id']} marcada como completada.")
            return 0

        if args.comando == "eliminar":
            eliminada = servicio.eliminar_tarea(args.id)
            if eliminada:
                print(f"Tarea #{args.id} eliminada.")
                return 0
            print(f"No existe una tarea con id {args.id}.", file=sys.stderr)
            return 1

    except (ValueError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 1

if __name__ == "__main__":
    raise SystemExit(ejecutar())
