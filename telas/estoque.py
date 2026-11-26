"""Estoque: posição, lotes, movimentações (livro-razão) e ajustes."""
from datetime import timedelta

import streamlit as st

from core import auth, ui
from core.config import TIPOS_MOV
from repositories import cadastros as repo_cad
from repositories import consultas as q
from services import estoque as svc

usuario = auth.exigir_pagina("estoque")
ui.mostrar_aviso()
st.title("Estoque")

aba_pos, aba_lotes, aba_mov, aba_aj = st.tabs(["Posição", "Lotes e validade", "Movimentações", "Ajuste / perda"])

with aba_pos:
    pos = q.posicao_estoque()
    if not pos.empty:
        c1, c2, c3 = st.columns(3)
        c1.metric("Produtos ativos", len(pos))
        c2.metric("Abaixo do mínimo", int(pos["abaixo_do_minimo"].sum()))
        c3.metric("Valor em estoque (custo)", ui.brl(pos["valor_em_estoque"].sum()))
        so_baixo = st.toggle("Só abaixo do mínimo")
        if so_baixo:
            pos = pos[pos["abaixo_do_minimo"]]
        pos["alerta"] = pos["abaixo_do_minimo"].map({True: "⚠️ Repor", False: ""})
        ui.tabela(pos[["sku", "nome", "categoria", "tipo", "saldo_atual", "estoque_minimo", "unidade", "custo_medio",
                          "valor_em_estoque", "alerta"]], moeda=['valor_em_estoque'], moeda4=['custo_medio'],
                     hide_index=True, width="stretch",
                     column_config={"sku": "SKU", "nome": "Produto", "categoria": "Categoria", "tipo": "Tipo",
                                    "saldo_atual": "Saldo", "estoque_minimo": "Mínimo", "unidade": "Un.",
                                    "custo_medio": "Custo médio",
                                    "valor_em_estoque": "Valor em estoque", "alerta": "Alerta"})

with aba_lotes:
    lotes = q.lotes(somente_com_saldo=not st.toggle("Mostrar lotes zerados"))
    if lotes.empty:
        st.info("Nenhum lote em estoque.")
    else:
        lotes["situacao"] = lotes["dias_para_vencer"].map(
            lambda d: "⛔ Vencido" if d < 0 else ("⚠️ Vence em até 30 dias" if d <= 30 else "OK"))
        st.dataframe(lotes[["produto", "codigo", "validade", "saldo", "dias_para_vencer", "situacao"]],
                     hide_index=True, width="stretch",
                     column_config={"produto": "Produto", "codigo": "Lote", "validade": ui.data_col("Validade"), "saldo": "Saldo",
                                    "dias_para_vencer": "Dias p/ vencer", "situacao": "Situação"})
        st.caption("Lotes vencidos não podem ser vendidos nem aplicados (RN04): registre a perda na aba Ajuste / perda.")

with aba_mov:
    prods = repo_cad.produtos(incluir_inativos=True)
    mapa = dict(zip(prods["id"], prods["nome"]))
    c1, c2, c3, c4 = st.columns([1, 1, 2, 2])
    ini = c1.date_input("De", ui.hoje() - timedelta(days=30), format="DD/MM/YYYY", key="m_ini")
    fim = c2.date_input("Até", ui.hoje(), format="DD/MM/YYYY", key="m_fim")
    pid = c3.selectbox("Produto", [None, *mapa], format_func=lambda i: "Todos" if i is None else mapa[i])
    tipos = c4.multiselect("Tipo", list(TIPOS_MOV), format_func=TIPOS_MOV.get)
    mov = q.movimentacoes(ini, fim, pid, tipos or None)
    if mov.empty:
        st.info("Nenhuma movimentação no período.")
    else:
        mov["tipo"] = mov["tipo"].map(TIPOS_MOV)
        ui.tabela(mov, moeda4=['custo_unitario'], hide_index=True, width="stretch",
                     column_config={"ocorrido_em": ui.datahora_col("Data"), "produto": "Produto", "lote": "Lote", "tipo": "Tipo",
                                    "quantidade": "Qtd (+/−)",
                                    "custo_unitario": "Custo",
                                    "observacao": "Observação", "usuario": "Usuário", "origem": "Origem"})
        st.caption("Movimentações são imutáveis: erros são corrigidos com um novo lançamento de ajuste ou estorno.")

with aba_aj:
    if not auth.permitido("ajustar_estoque"):
        st.info("Somente administradores fazem ajustes de estoque.")
    else:
        prods = repo_cad.produtos()
        mapa_p = {int(r.id): r for r in prods.itertuples()}
        pid = st.selectbox("Produto", list(mapa_p), index=None, placeholder="Digite para buscar", key="aj_prod",
                           format_func=lambda i: f"{mapa_p[i].nome} · saldo {ui.qtd(mapa_p[i].saldo_atual)} {mapa_p[i].unidade}")
        lote_id = None
        if pid is not None and mapa_p[pid].controla_lote:
            lotes = q.lotes(somente_com_saldo=False)
            lotes = lotes[lotes["produto_id"] == pid]
            mapa_l = {int(r.id): f"{r.codigo} · val. {ui.data_br(r.validade)} · saldo {ui.qtd(r.saldo)}" for r in lotes.itertuples()}
            lote_id = st.selectbox("Lote", list(mapa_l), format_func=mapa_l.get, index=None)
        with st.form("ajuste", clear_on_submit=True):
            c1, c2 = st.columns(2)
            tipo = c1.selectbox("Tipo", ["perda", "ajuste_saida", "ajuste_entrada"], format_func=TIPOS_MOV.get)
            quant = c2.number_input("Quantidade", 0.001, value=1.0, step=1.0, format="%g")
            obs = st.text_input("Justificativa *", placeholder="Ex.: embalagem danificada, contagem de inventário")
            if st.form_submit_button("Registrar", type="primary"):
                with ui.operacao("Ajuste registrado."):
                    svc.ajustar(usuario, pid, tipo, quant, obs, lote_id)
                st.rerun()
