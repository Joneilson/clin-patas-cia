"""Acesso ao PostgreSQL (Supabase): pool de conexões e transações.

Toda gravação passa por `transacao()`, que:
  * abre UMA transação (tudo ou nada);
  * informa ao banco quem é o usuário (`app.usuario_id`), usado pelas
    colunas de autoria e pelos históricos;
  * opcionalmente fixa o relógio (`app.agora`), usado pelo gerador de
    histórico para registrar operações em datas passadas;
  * traduz erros do banco em `ErroNegocio`, com mensagem legível.
"""
from __future__ import annotations

import atexit
import os
import re
import threading
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

import pandas as pd
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


class ErroNegocio(Exception):
    """Erro de regra de negócio, com mensagem pronta para o usuário."""


_pool: ConnectionPool | None = None
_lock = threading.Lock()


def _url_banco() -> str:
    url = os.environ.get("DATABASE_URL")
    if url:
        return url
    import streamlit as st  # import tardio: o gerador também roda fora do Streamlit

    try:
        return st.secrets["db"]["url"]
    except (KeyError, FileNotFoundError) as e:
        raise RuntimeError(
            "Banco não configurado: defina [db] url no secrets.toml ou a variável DATABASE_URL."
        ) from e


def pool() -> ConnectionPool:
    global _pool
    with _lock:
        if _pool is None:
            _pool = ConnectionPool(
                _url_banco(),
                min_size=1,
                max_size=5,
                kwargs={
                    "autocommit": True,          # transações explícitas com conn.transaction()
                    "row_factory": dict_row,
                    "prepare_threshold": None,   # compatível com o pooler do Supabase
                },
                check=ConnectionPool.check_connection,  # descarta conexões derrubadas pelo pooler
                open=True,
            )
            atexit.register(lambda: _pool.close(timeout=1))
        return _pool


# ---------------------------------------------------------------------------
# Tradução de erros
# ---------------------------------------------------------------------------
_MENSAGENS_CONSTRAINT = {
    "tutor_cpf_key": "Já existe um tutor com esse CPF.",
    "tutor_cpf_check": "CPF deve ter 11 dígitos (só números).",
    "fornecedor_cnpj_key": "Já existe um fornecedor com esse CNPJ.",
    "fornecedor_cnpj_check": "CNPJ deve ter 14 dígitos (só números).",
    "produto_sku_key": "Já existe um produto com esse código (SKU).",
    "usuario_email_key": "Esse e-mail já está cadastrado.",
    "servico_nome_key": "Já existe um serviço com esse nome.",
    "profissional_check": "Veterinário precisa ter CRMV.",
    "profissional_usuario_id_key": "Esse usuário já está vinculado a outro profissional.",
    "venda_check": "O desconto não pode ser maior que o subtotal.",
    "atendimento_sem_conflito": "O profissional já tem atendimento nesse horário.",
    "venda_item_atendimento_id_key": "Esse atendimento já foi cobrado.",
    "lote_produto_id_codigo_key": "Esse lote já existe para o produto.",
    "categoria_produto_nome_key": "Já existe uma categoria com esse nome.",
}


def _traduzir(e: psycopg.Error) -> str:
    diag = e.diag
    if isinstance(e, psycopg.errors.RaiseException):
        return diag.message_primary or str(e)
    nome = diag.constraint_name or ""
    if nome in _MENSAGENS_CONSTRAINT:
        return _MENSAGENS_CONSTRAINT[nome]
    if isinstance(e, psycopg.errors.NotNullViolation):
        return f"Campo obrigatório não preenchido: {diag.column_name}."
    if isinstance(e, psycopg.errors.CheckViolation):
        return f"Valor inválido ({nome})."
    if isinstance(e, psycopg.errors.UniqueViolation):
        return "Registro duplicado."
    if isinstance(e, psycopg.errors.ForeignKeyViolation):
        return "Registro relacionado não encontrado."
    return re.sub(r"\s+", " ", diag.message_primary or str(e))


@contextmanager
def transacao(usuario_id: int | None = None, agora: datetime | None = None) -> Iterator[psycopg.Cursor]:
    """Abre uma transação e devolve um cursor (linhas como dict)."""
    try:
        with pool().connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    if usuario_id is not None:
                        cur.execute("select set_config('app.usuario_id', %s, true)", (str(usuario_id),))
                    if agora is not None:
                        cur.execute("select set_config('app.agora', %s, true)", (agora.isoformat(),))
                    yield cur
    except (psycopg.errors.RaiseException, psycopg.errors.IntegrityError) as e:
        raise ErroNegocio(_traduzir(e)) from e


def definir_agora(cur: psycopg.Cursor, agora: datetime) -> None:
    cur.execute("select set_config('app.agora', %s, true)", (agora.isoformat(),))


def consultar(sql: str, params: Any = None) -> list[dict]:
    with pool().connection() as conn:
        return conn.execute(sql, params).fetchall()


def consultar_um(sql: str, params: Any = None) -> dict | None:
    with pool().connection() as conn:
        return conn.execute(sql, params).fetchone()


def consultar_df(sql: str, params: Any = None) -> pd.DataFrame:
    with pool().connection() as conn:
        cur = conn.execute(sql, params)
        linhas = cur.fetchall()
        colunas = [c.name for c in cur.description]
    df = pd.DataFrame(linhas, columns=colunas)  # mantém as colunas mesmo sem linhas
    # Decimal → float para o Streamlit formatar e somar
    for col in df.columns:
        if len(df) and df[col].map(lambda v: v.__class__.__name__ == "Decimal").any():
            df[col] = df[col].astype(float)
    return df
