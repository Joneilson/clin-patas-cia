"""Estoque: ajustes de inventário e registro de perdas (sempre com justificativa)."""
from __future__ import annotations

from psycopg import Cursor

from core.db import ErroNegocio
from services._base import exigir, exigir_texto, usar_transacao


def ajustar(usuario: dict, produto_id: int, tipo: str, quantidade, observacao: str,
            lote_id: int | None = None, cur: Cursor | None = None) -> int:
    exigir(usuario, "ajustar_estoque")
    if not produto_id:
        raise ErroNegocio("Escolha o produto.")
    observacao = exigir_texto(observacao, "justificativa")
    if not quantidade or float(quantidade) <= 0:
        raise ErroNegocio("Quantidade deve ser maior que zero.")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_ajustar_estoque(%s, %s, %s::numeric, %s, %s::bigint) as id",
                  (produto_id, tipo, quantidade, observacao, lote_id))
        return c.fetchone()["id"]
