from typing import Optional
from pydantic import BaseModel, Field

class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120, description="Task title")
    description: Optional[str] = Field(default=None, max_length=500, description="Optional task details")
    completed: bool = Field(default=False, description="Completion status")

class TaskUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    completed: Optional[bool] = Field(default=None)

class TaskResponse(BaseModel):
    id: int
    title: str
    description: Optional[str]
    completed: bool
