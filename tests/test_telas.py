"""Smoke test: todas as telas renderizam sem exceção para cada perfil.
Uso (banco local com dados): python -m pytest tests/ -q"""
import pytest
from streamlit.testing.v1 import AppTest

from core import db
from core.config import PAGINAS_POR_PERFIL

PERFIS = ["admin", "atendente", "veterinario", "financeiro", "avaliador"]


def _usuario(perfil):
    email = f"teste.{perfil}@patas.local"
    u = db.consultar_um("select * from usuario where email = %s", (email,))
    if not u:
        with db.transacao() as cur:
            cur.execute("insert into usuario (email, nome, perfil) values (%s, %s, %s) returning *",
                        (email, f"Teste {perfil}", perfil))
            u = cur.fetchone()
    return u


@pytest.mark.parametrize("perfil", PERFIS)
@pytest.mark.parametrize("pagina", list(PAGINAS_POR_PERFIL))
def test_pagina(perfil, pagina):
    at = AppTest.from_file(f"telas/{pagina}.py", default_timeout=60)
    at.session_state["usuario"] = _usuario(perfil)
    at.run()
    assert not at.exception, at.exception
    if perfil not in PAGINAS_POR_PERFIL[pagina]:
        assert any("não tem acesso" in e.value for e in at.error)
    else:
        assert not at.error, [e.value for e in at.error]


def test_app_menu():
    at = AppTest.from_file("app.py", default_timeout=60)
    at.run()
    assert not at.exception, at.exception
