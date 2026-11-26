"""Compras: pedido ao fornecedor, recebimento (estoque + contas a pagar) e cancelamento."""
from __future__ import annotations

import json
from datetime import date

from psycopg import Cursor

from core.db import ErroNegocio
from services._base import exigir, exigir_texto, usar_transacao


def criar(usuario: dict, fornecedor_id: int, itens: list[dict], parcelas: int = 1, cur: Cursor | None = None) -> int:
    """itens: [{"produto_id", "quantidade", "custo_unitario", "lote_codigo"?, "validade"?}]"""
    exigir(usuario, "comprar")
    if not fornecedor_id:
        raise ErroNegocio("Escolha o fornecedor.")
    if not itens:
        raise ErroNegocio("Adicione pelo menos um item.")
    for it in itens:
        if float(it.get("quantidade") or 0) <= 0 or float(it.get("custo_unitario") or -1) < 0:
            raise ErroNegocio("Quantidade e custo devem ser positivos.")
        if bool(it.get("lote_codigo")) != bool(it.get("validade")):
            raise ErroNegocio("Lote e validade devem ser informados juntos.")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_criar_compra(%s, %s::int, %s::jsonb) as id",
                  (fornecedor_id, parcelas, json.dumps(itens, default=str)))
        return c.fetchone()["id"]


def receber(usuario: dict, compra_id: int, numero_nf: str | None, primeiro_vencimento: date,
            cur: Cursor | None = None) -> None:
    exigir(usuario, "comprar")
    if primeiro_vencimento is None:
        raise ErroNegocio("Informe o vencimento da primeira parcela.")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_receber_compra(%s, %s::text, %s::date)", (compra_id, (numero_nf or "").strip() or None, primeiro_vencimento))


def cancelar(usuario: dict, compra_id: int, motivo: str, cur: Cursor | None = None) -> None:
    exigir(usuario, "comprar")
    motivo = exigir_texto(motivo, "motivo do cancelamento")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_cancelar_compra(%s, %s)", (compra_id, motivo))
