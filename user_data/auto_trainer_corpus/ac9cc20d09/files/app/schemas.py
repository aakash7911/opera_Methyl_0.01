from typing import Optional
from pydantic import BaseModel, ConfigDict, Field

class TareaBase(BaseModel):
    titulo: str = Field(..., min_length=1, max_length=120)
    descripcion: Optional[str] = Field(default=None, max_length=1000)
    completada: bool = False

class TareaCreate(TareaBase):
    pass

class TareaUpdate(BaseModel):
    titulo: Optional[str] = Field(default=None, min_length=1, max_length=120)
    descripcion: Optional[str] = Field(default=None, max_length=1000)
    completada: Optional[bool] = None

class TareaResponse(TareaBase):
    id: int
    model_config = ConfigDict(from_attributes=True)
