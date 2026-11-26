from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from psycopg import Cursor

from core import db
from core.config import pode
from core.db import ErroNegocio


@contextmanager
def usar_transacao(usuario_id: int, cur: Cursor | None = None) -> Iterator[Cursor]:
    """Usa o cursor recebido (transação de quem chamou) ou abre uma nova."""
    if cur is not None:
        yield cur
    else:
        with db.transacao(usuario_id) as c:
            yield c


def exigir(usuario: dict, acao: str) -> None:
    if not pode(usuario["perfil"], acao):
        raise ErroNegocio("Seu perfil não permite esta operação.")


def exigir_texto(valor: str | None, campo: str) -> str:
    valor = (valor or "").strip()
    if not valor:
        raise ErroNegocio(f"Preencha o campo {campo}.")
    return valor


def so_digitos(valor: str | None) -> str | None:
    if not valor:
        return None
    d = "".join(ch for ch in valor if ch.isdigit())
    return d or None
