from catalog.models import Book
from catalog.repository import BookCatalog

def main() -> None:
    catalog = BookCatalog()
    catalog.add_book(Book("978-8437604947", "Cien años de soledad", "Gabriel García Márquez", 1967, "Ficción"))
    catalog.add_book(Book("978-8420412146", "Don Quijote de la Mancha", "Miguel de Cervantes", 1605, "Clásico"))
    catalog.add_book(Book("978-8408172178", "La sombra del viento", "Carlos Ruiz Zafón", 2001, "Ficción"))

    print("Todos los libros en ficción:")
    for item in catalog.search(genre="Ficción"):
        print(f"- {item.title} ({item.author}, {item.year}) [ISBN: {item.isbn}]")

    print("\nBúsqueda por 'Quijote':")
    for item in catalog.search(query="Quijote"):
        print(f"- {item.title} de {item.author}")

if __name__ == "__main__":
    main()
