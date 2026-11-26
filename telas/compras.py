"""Compras: pedido ao fornecedor, recebimento (entrada no estoque + contas a pagar) e cancelamento."""
from datetime import timedelta

import streamlit as st

from core import auth, ui
from repositories import cadastros as repo_cad
from repositories import consultas as q
from services import compras as svc

usuario = auth.exigir_pagina("compras")
ui.mostrar_aviso()
st.title("Compras")

pode = auth.permitido("comprar")
st.session_state.setdefault("pedido", [])
STATUS = {"aberta": "Aberta", "recebida": "Recebida", "cancelada": "Cancelada"}

aba_nova, aba_receber, aba_hist = st.tabs(["Novo pedido", "Receber", "Histórico"])

# ---------------------------------------------------------------------------
# NOVO PEDIDO
# ---------------------------------------------------------------------------
with aba_nova:
    if not pode:
        st.info("Seu perfil só consulta compras.")
    else:
        forn = repo_cad.fornecedores()
        mapa_f = dict(zip(forn["id"], forn["razao_social"]))
        fornecedor = st.selectbox("Fornecedor", list(mapa_f), format_func=mapa_f.get, index=None,
                                  placeholder="Escolha o fornecedor")
        prods = repo_cad.produtos()
        mapa_p = {int(r.id): r for r in prods.itertuples()}
        with st.form("add_item_compra", clear_on_submit=True):
            c1, c2, c3 = st.columns([4, 1, 1])
            pid = c1.selectbox("Produto", list(mapa_p), index=None, placeholder="Digite para buscar",
                               format_func=lambda i: f"{mapa_p[i].nome} · saldo {ui.qtd(mapa_p[i].saldo_atual)} {mapa_p[i].unidade}"
                                                     f" · custo médio {ui.brl(mapa_p[i].custo_medio)}")
            quant = c2.number_input("Quantidade", 0.001, value=1.0, step=1.0, format="%g")
            custo = c3.number_input("Custo unitário", 0.0, step=0.5, format="%.4f")
            c1, c2 = st.columns(2)
            lote = c1.text_input("Lote (medicamentos e vacinas)")
            validade = c2.date_input("Validade", None, format="DD/MM/YYYY", min_value=ui.hoje())
            if st.form_submit_button("Adicionar item", icon=":material/add:"):
                if pid is None:
                    st.error("Escolha o produto.")
                elif mapa_p[pid].controla_lote and not (lote and validade):
                    st.error(f"{mapa_p[pid].nome} exige lote e validade.")
                else:
                    st.session_state.pedido.append({
                        "produto_id": pid, "produto": mapa_p[pid].nome, "quantidade": quant, "custo_unitario": custo,
                        "lote_codigo": lote.strip() or None, "validade": validade.isoformat() if validade else None})
                    st.rerun()

        if st.session_state.pedido:
            ui.tabela(st.session_state.pedido, moeda4=['custo_unitario'], hide_index=True, width="stretch",
                         column_config={"produto_id": None, "produto": "Produto", "quantidade": "Qtd",
                                        "custo_unitario": "Custo",
                                        "lote_codigo": "Lote", "validade": "Validade"})
            total = sum(i["quantidade"] * i["custo_unitario"] for i in st.session_state.pedido)
            c1, c2, c3, c4 = st.columns([2, 1, 1, 1], vertical_alignment="bottom")
            c1.markdown(f"**Total do pedido: {ui.brl(total)}**")
            parcelas = c2.number_input("Parcelas", 1, 12, 1)
            if c3.button("Registrar pedido", type="primary"):
                itens = [{k: v for k, v in i.items() if k != "produto"} for i in st.session_state.pedido]
                with ui.operacao("Pedido registrado. Receba a mercadoria na aba Receber."):
                    svc.criar(usuario, fornecedor, itens, int(parcelas))
                st.session_state.pedido = []
                st.rerun()
            if c4.button("Limpar"):
                st.session_state.pedido = []
                st.rerun()

# ---------------------------------------------------------------------------
# RECEBER
# ---------------------------------------------------------------------------
with aba_receber:
    abertas = q.compras(["aberta"])
    if abertas.empty:
        st.success("Nenhum pedido aguardando recebimento.")
    else:
        ev = ui.tabela(abertas[["id", "criado_em", "fornecedor", "total", "parcelas", "comprador"]], moeda=['total'],
                          hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                          key="abertas", column_config={"id": "Nº", "criado_em": ui.datahora_col("Data"),
                                                        "fornecedor": "Fornecedor", "total": "Total",
                                                        "parcelas": "Parcelas", "comprador": "Usuário"})
        if ev.selection.rows and pode:
            c = abertas.iloc[ev.selection.rows[0]]
            cid = int(c["id"])
            st.markdown(f"#### Pedido nº {cid} — {c['fornecedor']}")
            ui.tabela(q.itens_compra(cid), moeda=['total'], moeda4=['custo_unitario'], hide_index=True, width="stretch",
                         column_config={"produto": "Produto", "quantidade": "Qtd",
                                        "custo_unitario": "Custo",
                                        "total": "Total", "lote_codigo": "Lote", "validade": ui.data_col("Validade")})
            with st.form(f"receber_{cid}"):
                st.markdown("**Receber mercadoria** — dá entrada no estoque, recalcula o custo médio e gera as contas a pagar")
                c1, c2 = st.columns(2)
                nf = c1.text_input("Número da nota fiscal")
                venc = c2.date_input("Vencimento da 1ª parcela", ui.hoje() + timedelta(days=30), format="DD/MM/YYYY")
                if st.form_submit_button("Confirmar recebimento", type="primary"):
                    with ui.operacao(f"Compra nº {cid} recebida: estoque e contas a pagar atualizados."):
                        svc.receber(usuario, cid, nf, venc)
                    st.rerun()
            with st.popover("Cancelar pedido"):
                mot = st.text_input("Motivo", key=f"motc_{cid}")
                if st.button("Confirmar cancelamento", key=f"cancc_{cid}"):
                    with ui.operacao("Pedido cancelado."):
                        svc.cancelar(usuario, cid, mot)
                    st.rerun()

# ---------------------------------------------------------------------------
# HISTÓRICO
# ---------------------------------------------------------------------------
with aba_hist:
    hist = q.compras()
    if hist.empty:
        st.info("Nenhuma compra registrada.")
    else:
        hist["status_txt"] = hist["status"].map(STATUS)
        ev = ui.tabela(
            hist[["id", "criado_em", "fornecedor", "status_txt", "numero_nf", "total", "parcelas", "recebida_em", "comprador"]], moeda=['total'],
            hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="hist_c",
            column_config={"id": "Nº", "criado_em": ui.datahora_col("Data"), "fornecedor": "Fornecedor", "status_txt": "Status",
                           "numero_nf": "NF", "total": "Total", "parcelas": "Parc.",
                           "recebida_em": ui.datahora_col("Recebida em"), "comprador": "Usuário"})
        if ev.selection.rows:
            c = hist.iloc[ev.selection.rows[0]]
            cid = int(c["id"])
            ui.tabela(q.itens_compra(cid), moeda=['total'], moeda4=['custo_unitario'], hide_index=True, width="stretch",
                         column_config={"produto": "Produto", "quantidade": "Qtd",
                                        "custo_unitario": "Custo",
                                        "total": "Total", "lote_codigo": "Lote", "validade": ui.data_col("Validade")})
            if c["status"] == "recebida" and pode:
                with st.popover("Cancelar compra recebida (devolve ao fornecedor)", icon=":material/undo:"):
                    st.caption("Gera a saída de devolução no estoque e cancela as parcelas ainda não pagas.")
                    mot = st.text_input("Motivo *", key=f"motr_{cid}")
                    if st.button("Confirmar", key=f"cancr_{cid}", type="primary"):
                        with ui.operacao(f"Compra nº {cid} cancelada."):
                            svc.cancelar(usuario, cid, mot)
                        st.rerun()
