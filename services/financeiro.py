"""Financeiro: baixas, estornos, despesas avulsas e cancelamento de títulos."""
from __future__ import annotations

from datetime import date

from psycopg import Cursor

from core.db import ErroNegocio
from services._base import exigir, exigir_texto, usar_transacao


def baixar(usuario: dict, parcela_id: int, valor, conta_id: int, forma: str, juros=0, desconto=0,
           cur: Cursor | None = None) -> int:
    exigir(usuario, "baixar_parcela")
    if not valor or float(valor) <= 0:
        raise ErroNegocio("Informe o valor pago.")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_baixar_parcela(%s, %s::numeric, %s, %s, %s::numeric, %s::numeric) as id",
                  (parcela_id, valor, conta_id, forma, juros or 0, desconto or 0))
        return c.fetchone()["id"]


def estornar(usuario: dict, baixa_id: int, cur: Cursor | None = None) -> int:
    exigir(usuario, "estornar_baixa")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_estornar_baixa(%s) as id", (baixa_id,))
        return c.fetchone()["id"]


def lancar_despesa(usuario: dict, categoria_id: int, descricao: str, valor, vencimento: date,
                   parcelas: int = 1, fornecedor_id: int | None = None, cur: Cursor | None = None) -> int:
    exigir(usuario, "lancar_despesa")
    descricao = exigir_texto(descricao, "descrição")
    if not valor or float(valor) <= 0:
        raise ErroNegocio("Informe o valor da despesa.")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_lancar_despesa(%s, %s, %s::numeric, %s::date, %s::int, %s::bigint) as id",
                  (categoria_id, descricao, valor, vencimento, parcelas, fornecedor_id))
        return c.fetchone()["id"]


def cancelar_titulo(usuario: dict, titulo_id: int, motivo: str) -> None:
    exigir(usuario, "lancar_despesa")
    motivo = exigir_texto(motivo, "motivo")
    with usar_transacao(usuario["id"]) as c:
        c.execute("select op_cancelar_titulo(%s, %s)", (titulo_id, motivo))
