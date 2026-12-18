from pydantic import BaseModel


def reject_null_fields(payload: BaseModel, *fields: str) -> None:
    """Reject explicit nulls for columns that are required in the database."""
    nulls = [field for field in fields if field in payload.model_fields_set and getattr(payload, field) is None]
    if nulls:
        raise ValueError(f"These fields cannot be null: {', '.join(nulls)}")
