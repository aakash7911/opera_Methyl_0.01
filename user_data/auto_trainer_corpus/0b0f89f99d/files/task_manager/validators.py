class ValidationError(ValueError):
    """Raised when CLI input fails validation."""

def validate_title(title: str) -> str:
    cleaned = " ".join(title.strip().split())
    if not cleaned:
        raise ValidationError("Task title cannot be empty.")
    if len(cleaned) > 120:
        raise ValidationError("Task title must be 120 characters or fewer.")
    return cleaned

def validate_task_id(raw_id: str) -> int:
    try:
        task_id = int(raw_id)
    except ValueError as exc:
        raise ValidationError("Task ID must be a valid integer.") from exc
    if task_id <= 0:
        raise ValidationError("Task ID must be a positive number.")
    return task_id
