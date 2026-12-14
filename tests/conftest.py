import pytest
from sqlmodel import Session, SQLModel

import app.models  # noqa: F401  registra las tablas
from app.db import crear_motor


@pytest.fixture
def sesion():
    motor = crear_motor("sqlite://")
    SQLModel.metadata.create_all(motor)
    with Session(motor) as s:
        yield s
