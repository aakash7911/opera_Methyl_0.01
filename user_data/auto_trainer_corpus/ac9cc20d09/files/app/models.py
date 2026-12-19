from sqlalchemy import Boolean, Column, Integer, String, Text
from app.database import Base

class Tarea(Base):
    __tablename__ = "tareas"

    id = Column(Integer, primary_key=True, index=True)
    titulo = Column(String(120), nullable=False, index=True)
    descripcion = Column(Text, nullable=True)
    completada = Column(Boolean, default=False, nullable=False)
