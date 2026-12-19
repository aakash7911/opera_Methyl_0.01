from typing import List
from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy.orm import Session

from app.database import Base, engine, get_db
from app.models import Tarea
from app.schemas import TareaCreate, TareaResponse, TareaUpdate

Base.metadata.create_all(bind=engine)

app = FastAPI(title="API de Tareas", version="1.0.0")

@app.post("/tareas", response_model=TareaResponse, status_code=status.HTTP_201_CREATED)
def crear_tarea(tarea_in: TareaCreate, db: Session = Depends(get_db)):
    tarea = Tarea(**tarea_in.model_dump())
    db.add(tarea)
    db.commit()
    db.refresh(tarea)
    return tarea

@app.get("/tareas", response_model=List[TareaResponse])
def listar_tareas(skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    return db.query(Tarea).offset(skip).limit(limit).all()

@app.get("/tareas/{tarea_id}", response_model=TareaResponse)
def obtener_tarea(tarea_id: int, db: Session = Depends(get_db)):
    tarea = db.query(Tarea).filter(Tarea.id == tarea_id).first()
    if not tarea:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    return tarea

@app.patch("/tareas/{tarea_id}", response_model=TareaResponse)
def actualizar_tarea(
    tarea_id: int, tarea_in: TareaUpdate, db: Session = Depends(get_db)
):
    tarea = db.query(Tarea).filter(Tarea.id == tarea_id).first()
    if not tarea:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")

    datos = tarea_in.model_dump(exclude_unset=True)
    for campo, valor in datos.items():
        setattr(tarea, campo, valor)

    db.commit()
    db.refresh(tarea)
    return tarea

@app.delete("/tareas/{tarea_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_tarea(tarea_id: int, db: Session = Depends(get_db)):
    tarea = db.query(Tarea).filter(Tarea.id == tarea_id).first()
    if not tarea:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")

    db.delete(tarea)
    db.commit()
    return None
