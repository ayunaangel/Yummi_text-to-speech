"""Isola os testes da pasta de dados real do usuário."""

import pytest


@pytest.fixture(autouse=True)
def casa_temporaria(tmp_path, monkeypatch):
    monkeypatch.setenv("YUMMI_HOME", str(tmp_path / "yummi-home"))
    return tmp_path
