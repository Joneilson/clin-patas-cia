"""Vendas: orçamento, conclusão (estoque + financeiro) e cancelamento com estorno."""
from __future__ import annotations

import json
from decimal import Decimal

from psycopg import Cursor

from core.config import LIMITE_DESCONTO, pode
from core.db import ErroNegocio
from services._base import exigir, exigir_texto, usar_transacao


def _validar_itens(itens: list[dict]) -> list[dict]:
    if not itens:
        raise ErroNegocio("Adicione pelo menos um item.")
    for it in itens:
        if not it.get("quantidade") or float(it["quantidade"]) <= 0:
            raise ErroNegocio("Quantidade deve ser maior que zero.")
    return [{k: (float(v) if isinstance(v, Decimal) else v) for k, v in it.items()} for it in itens]


def validar_pagamento(usuario: dict, subtotal, desconto, forma: str, parcelas: int) -> None:
    subtotal, desconto = Decimal(str(subtotal)), Decimal(str(desconto or 0))
    if desconto < 0:
        raise ErroNegocio("Desconto não pode ser negativo.")
    if desconto > subtotal:
        raise ErroNegocio("Desconto maior que o subtotal.")
    # RN10 — desconto acima do limite só com administrador
    if subtotal > 0 and desconto / subtotal > Decimal(str(LIMITE_DESCONTO)) \
            and not pode(usuario["perfil"], "desconto_acima_limite"):
        raise ErroNegocio(f"Desconto acima de {LIMITE_DESCONTO:.0%} exige perfil administrador.")
    if forma != "credito" and parcelas > 1:
        raise ErroNegocio("Parcelamento só no cartão de crédito.")  # RN11
    if not 1 <= parcelas <= 12:
        raise ErroNegocio("Parcelas: de 1 a 12.")


def criar_orcamento(usuario: dict, tutor_id: int | None, itens: list[dict], cur: Cursor | None = None) -> int:
    """itens: [{"produto_id": 1, "quantidade": 2, "preco_unitario": 10.0}]"""
    exigir(usuario, "vender")
    itens = _validar_itens(itens)
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_criar_venda(%s::bigint, %s::jsonb) as id", (tutor_id, json.dumps(itens)))
        return c.fetchone()["id"]


def concluir(usuario: dict, venda_id: int, forma: str, parcelas: int = 1, desconto=0,
             conta_id: int | None = None, cur: Cursor | None = None) -> None:
    exigir(usuario, "vender")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select subtotal from venda where id = %s", (venda_id,))
        linha = c.fetchone()
        if linha is None:
            raise ErroNegocio("Venda não encontrada.")
        validar_pagamento(usuario, linha["subtotal"], desconto, forma, parcelas)
        c.execute("select op_concluir_venda(%s, %s, %s::int, %s::numeric, %s::bigint)", (venda_id, forma, parcelas, desconto or 0, conta_id))


def vender(usuario: dict, tutor_id: int | None, itens: list[dict], forma: str, parcelas: int = 1,
           desconto=0, cur: Cursor | None = None) -> int:
    """Venda de balcão completa numa única transação: orçamento + conclusão."""
    with usar_transacao(usuario["id"], cur) as c:
        venda_id = criar_orcamento(usuario, tutor_id, itens, cur=c)
        concluir(usuario, venda_id, forma, parcelas, desconto, cur=c)
    return venda_id


def cancelar(usuario: dict, venda_id: int, motivo: str, cur: Cursor | None = None) -> None:
    motivo = exigir_texto(motivo, "motivo do cancelamento")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select status from venda where id = %s", (venda_id,))
        linha = c.fetchone()
        if linha is None:
            raise ErroNegocio("Venda não encontrada.")
        # orçamento: quem vende pode desistir; venda concluída: só quem pode estornar
        exigir(usuario, "vender" if linha["status"] == "orcamento" else "cancelar_venda")
        c.execute("select op_cancelar_venda(%s, %s)", (venda_id, motivo))
