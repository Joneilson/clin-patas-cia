"""Formatação e pequenos componentes de interface reutilizados pelas telas."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import streamlit as st

from core.config import FUSO
from core.db import ErroNegocio

TZ = ZoneInfo(FUSO)


def brl(v) -> str:
    if v is None:
        return "—"
    s = f"{float(v):,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def qtd(v) -> str:
    if v is None:
        return "—"
    f = float(v)
    return f"{f:,.0f}".replace(",", ".") if f == int(f) else f"{f:,.3f}".replace(",", "X").replace(".", ",").replace("X", ".")


def data_br(d) -> str:
    if d is None:
        return "—"
    if isinstance(d, datetime):
        return d.astimezone(TZ).strftime("%d/%m/%Y %H:%M")
    return d.strftime("%d/%m/%Y")


def hoje() -> date:
    return datetime.now(TZ).date()


def agora() -> datetime:
    return datetime.now(TZ)


# Formatos de coluna para st.dataframe
COL_DINHEIRO = st.column_config.NumberColumn(format="R$ %.2f")
COL_DATA = st.column_config.DateColumn(format="DD/MM/YYYY")
COL_DATAHORA = st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm", timezone=FUSO)


@contextmanager
def operacao(sucesso: str | None = None):
    """Executa uma operação mostrando o erro de negócio, se houver.

    Uso:
        with operacao("Venda concluída"):
            servico.concluir_venda(...)
    """
    try:
        yield
    except ErroNegocio as e:
        st.error(str(e), icon=":material/block:")
        st.stop()
    else:
        if sucesso:
            st.session_state["_aviso"] = sucesso


def mostrar_aviso() -> None:
    """Mostra a mensagem de sucesso da última operação (sobrevive ao rerun)."""
    msg = st.session_state.pop("_aviso", None)
    if msg:
        st.toast(msg, icon=":material/check_circle:")


def opcoes(linhas: list[dict], rotulo, chave: str = "id") -> dict:
    """Converte linhas em {id: rótulo} para st.selectbox(format_func=...)."""
    return {l[chave]: (rotulo(l) if callable(rotulo) else l[rotulo]) for l in linhas}


def decimal(v) -> Decimal:
    return Decimal(str(v))


def brl4(v) -> str:
    """Custos unitários pequenos (ex.: R$ 0,0350 por ml)."""
    if v is None:
        return "—"
    s = f"{float(v):,.4f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def data_col(rotulo: str):
    return st.column_config.DateColumn(rotulo, format="DD/MM/YYYY")


def datahora_col(rotulo: str):
    return st.column_config.DatetimeColumn(rotulo, format="DD/MM/YYYY HH:mm", timezone=FUSO)


def tabela(df, moeda=(), moeda4=(), **kwargs):
    """st.dataframe com valores em reais no padrão brasileiro (R$ 1.234,56).

    A formatação é só de exibição (pandas Styler): a ordenação continua numérica.
    """
    import pandas as pd

    if isinstance(df, list):
        df = pd.DataFrame(df)
    df = df.copy()
    for c in [*moeda, *moeda4]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in df.columns:  # textos vazios aparecem como "—" em vez de "None"
        col = df[c]
        if col.dtype == object and col.isna().any():
            amostra = col.dropna()
            if amostra.empty or isinstance(amostra.iloc[0], str):
                df[c] = col.where(col.notna(), "—")
    formatos = {c: brl for c in moeda if c in df.columns}
    formatos.update({c: brl4 for c in moeda4 if c in df.columns})
    if formatos and len(df):
        # demais colunas decimais (quantidades, peso): padrão brasileiro, sem zeros à toa
        for c in df.select_dtypes("float").columns:
            formatos.setdefault(c, qtd)
        dados = df.style.format(formatos, na_rep="—")
    else:
        dados = df
    return st.dataframe(dados, **kwargs)


def estilo_marca() -> None:
    """Detalhes da identidade visual que o tema do Streamlit não cobre:
    gradiente azul → verde-água nos botões principais e na aba ativa."""
    st.html("""<style>
    [data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {
        background: linear-gradient(90deg, #2148B8 0%, #00A59B 100%); border: none; }
    [data-testid="stBaseButton-primary"]:hover, [data-testid="stBaseButton-primaryFormSubmit"]:hover {
        background: linear-gradient(90deg, #1B3C9C 0%, #008C84 100%); border: none; }
    .stTabs [aria-selected="true"] { color: #2148B8; }
    .stTabs [data-baseweb="tab-highlight"] { background: linear-gradient(90deg, #2148B8, #00A59B); }
    [data-testid="stMetricValue"] { font-family: "Montserrat", sans-serif; font-weight: 700; color: #0F1C32; }
    </style>""")
