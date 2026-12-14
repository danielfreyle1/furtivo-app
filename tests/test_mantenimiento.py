import sqlite3

import pytest

from app import mantenimiento as m


def test_respaldar_y_restaurar(tmp_path):
    base = tmp_path / "furtivo.db"
    url = f"sqlite:///{base.as_posix()}"
    carpeta = tmp_path / "respaldos"
    with sqlite3.connect(base) as c:
        c.execute("create table t (x int)")
        c.execute("insert into t values (1)")
    r1 = m.respaldar(url, carpeta)
    with sqlite3.connect(base) as c:
        c.execute("insert into t values (2)")
    seguridad = m.restaurar(r1, url, carpeta)
    with sqlite3.connect(base) as c:
        assert c.execute("select count(*) from t").fetchone()[0] == 1
    with sqlite3.connect(seguridad) as c:  # el estado previo quedó respaldado
        assert c.execute("select count(*) from t").fetchone()[0] == 2
    with pytest.raises(ValueError):
        m.restaurar(base, url, carpeta)  # solo se restaura desde la carpeta de respaldos
