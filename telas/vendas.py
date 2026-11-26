"""Vendas: venda de balcão, cobranças pendentes (atendimentos e orçamentos) e histórico."""
from datetime import timedelta

import streamlit as st

from core import auth, ui
from core.config import FORMAS_VENDA, LIMITE_DESCONTO
from repositories import cadastros as repo_cad
from repositories import consultas as q
from services import comprovante
from services import vendas as svc

usuario = auth.exigir_pagina("vendas")
ui.mostrar_aviso()
st.title("Vendas")

pode_vender = auth.permitido("vender")
st.session_state.setdefault("carrinho", [])


def mostrar_comprovante(venda_id: int, chave: str):
    html = comprovante.gerar_html(venda_id)
    st.download_button("Baixar comprovante", html, file_name=f"comprovante_{venda_id}.html", mime="text/html",
                       icon=":material/receipt_long:", key=f"dl_{chave}_{venda_id}")


def campos_pagamento(subtotal: float, chave: str):
    c1, c2, c3 = st.columns(3)
    formas = list(FORMAS_VENDA)
    forma = c1.selectbox("Forma de pagamento", formas, format_func=FORMAS_VENDA.get, key=f"forma_{chave}")
    parcelas = c2.number_input("Parcelas", 1, 12, 1, disabled=forma != "credito", key=f"parc_{chave}",
                               help="Parcelamento só no cartão de crédito.")
    desconto = c3.number_input("Desconto (R$)", 0.0, float(subtotal), 0.0, step=1.0, format="%.2f", key=f"desc_{chave}",
                               help=f"Acima de {LIMITE_DESCONTO:.0%} do subtotal só com perfil administrador.")
    total = subtotal - desconto
    st.markdown(f"**Total: {ui.brl(total)}**" + (f" · {int(parcelas)}x de {ui.brl(total / parcelas)}" if forma == "credito" and parcelas > 1 else ""))
    return forma, int(parcelas if forma == "credito" else 1), desconto


aba_nova, aba_pend, aba_hist = st.tabs(["Nova venda", "Pendentes", "Histórico"])

# ---------------------------------------------------------------------------
# NOVA VENDA (balcão)
# ---------------------------------------------------------------------------
with aba_nova:
    if not pode_vender:
        st.info("Seu perfil só consulta vendas.")
    else:
        if st.session_state.get("ultima_venda"):
            vid = st.session_state["ultima_venda"]
            st.success(f"Venda nº {vid} concluída.")
            mostrar_comprovante(vid, "ultima")

        produtos = q.produtos_venda()
        mapa = {p["id"]: p for p in produtos}
        c1, c2, c3 = st.columns([4, 1, 1], vertical_alignment="bottom")
        pid = c1.selectbox("Produto", list(mapa), index=None, placeholder="Digite para buscar",
                           format_func=lambda i: f"{mapa[i]['nome']} — {ui.brl(mapa[i]['preco_venda'])} · saldo {ui.qtd(mapa[i]['saldo_atual'])}")
        quant = c2.number_input("Qtd", 1.0, step=1.0, format="%g", key="qtd_add")
        if c3.button("Adicionar", icon=":material/add_shopping_cart:", disabled=pid is None):
            p = mapa[pid]
            existente = next((i for i in st.session_state.carrinho if i["produto_id"] == pid), None)
            if existente:
                existente["quantidade"] += quant
            else:
                st.session_state.carrinho.append({"produto_id": pid, "produto": p["nome"], "quantidade": quant,
                                                  "preco_unitario": float(p["preco_venda"]),
                                                  "saldo": float(p["saldo_atual"])})
            st.session_state.pop("ultima_venda", None)
            st.session_state["carrinho_v"] = st.session_state.get("carrinho_v", 0) + 1
            st.rerun()

        if st.session_state.carrinho:
            v = st.session_state.get("carrinho_v", 0)

            def _mudar_qtd(i, chave):
                st.session_state.carrinho[i]["quantidade"] = st.session_state[chave]

            def _remover(i):
                st.session_state.carrinho.pop(i)
                st.session_state["carrinho_v"] = st.session_state.get("carrinho_v", 0) + 1

            cab = st.columns([4, 1, 1, 1, 1])
            for txt, col in zip(["Produto", "Qtd", "Preço", "Total", ""], cab):
                col.caption(txt)
            for i, item in enumerate(st.session_state.carrinho):
                c = st.columns([4, 1, 1, 1, 1], vertical_alignment="center")
                aviso = " ⚠️ sem saldo" if item["quantidade"] > item["saldo"] else ""
                c[0].write(f"{item['produto']}{aviso}")
                chave = f"cq_{v}_{i}"
                c[1].number_input("Qtd", 0.001, value=float(item["quantidade"]), step=1.0, format="%g", key=chave,
                                  label_visibility="collapsed", on_change=_mudar_qtd, args=(i, chave))
                c[2].write(ui.brl(item["preco_unitario"]))
                c[3].write(ui.brl(item["quantidade"] * item["preco_unitario"]))
                c[4].button("Remover", key=f"rm_{v}_{i}", on_click=_remover, args=(i,), icon=":material/close:")
            itens = st.session_state.carrinho
            subtotal = round(sum(i["quantidade"] * i["preco_unitario"] for i in itens), 2)
            st.markdown(f"Subtotal: **{ui.brl(subtotal)}**")

            tutores = repo_cad.tutores()
            mapa_t = dict(zip(tutores["id"], tutores["nome"])) if not tutores.empty else {}
            tutor = st.selectbox("Cliente (opcional)", list(mapa_t), format_func=mapa_t.get, index=None,
                                 placeholder="Consumidor final")
            forma, parcelas, desconto = campos_pagamento(subtotal, "nova")
            payload = [{"produto_id": int(i["produto_id"]), "quantidade": float(i["quantidade"]),
                        "preco_unitario": float(i["preco_unitario"])} for i in itens]
            c1, c2, c3 = st.columns(3)
            if c1.button("Concluir venda", type="primary", icon=":material/check:"):
                with ui.operacao("Venda concluída."):
                    vid = svc.vender(usuario, tutor, payload, forma, parcelas, desconto)
                st.session_state.carrinho = []
                st.session_state["carrinho_v"] = st.session_state.get("carrinho_v", 0) + 1
                st.session_state["ultima_venda"] = vid
                st.rerun()
            if c2.button("Salvar como orçamento", icon=":material/request_quote:"):
                with ui.operacao("Orçamento salvo em Pendentes."):
                    svc.criar_orcamento(usuario, tutor, payload)
                st.session_state.carrinho = []
                st.session_state["carrinho_v"] = st.session_state.get("carrinho_v", 0) + 1
                st.rerun()
            if c3.button("Limpar", icon=":material/delete:"):
                st.session_state.carrinho = []
                st.session_state["carrinho_v"] = st.session_state.get("carrinho_v", 0) + 1
                st.rerun()
        else:
            st.caption("Adicione produtos para montar a venda. Serviços são cobrados a partir do atendimento concluído.")

# ---------------------------------------------------------------------------
# PENDENTES: cobranças de atendimento e orçamentos
# ---------------------------------------------------------------------------
with aba_pend:
    pend = q.vendas_pendentes()
    if pend.empty:
        st.success("Nenhuma cobrança ou orçamento pendente.")
    else:
        pend["origem_txt"] = pend["origem"].map({"atendimento": "Atendimento", "balcao": "Orçamento"})
        ev = ui.tabela(pend[["id", "criado_em", "origem_txt", "cliente", "itens", "subtotal"]], moeda=['subtotal'], hide_index=True,
                          width="stretch", on_select="rerun", selection_mode="single-row", key="pend",
                          column_config={"id": "Nº", "criado_em": ui.datahora_col("Data"), "origem_txt": "Origem",
                                         "cliente": "Cliente", "itens": "Itens", "subtotal": "Subtotal"})
        if ev.selection.rows and pode_vender:
            v = pend.iloc[ev.selection.rows[0]]
            vid = int(v["id"])
            st.markdown(f"#### Receber nº {vid} — {v['cliente']}")
            ui.tabela(q.itens_venda(vid), moeda=['preco_unitario', 'total'], hide_index=True, width="stretch",
                         column_config={"id": None, "custo_unitario": None, "descricao": "Item", "lote": "Lote",
                                        "quantidade": "Qtd", "preco_unitario": "Preço unitário", "total": "Total"})
            forma, parcelas, desconto = campos_pagamento(float(v["subtotal"]), f"p{vid}")
            c1, c2 = st.columns(2)
            if c1.button("Receber e concluir", type="primary", key=f"rec_{vid}"):
                with ui.operacao(f"Venda nº {vid} concluída."):
                    svc.concluir(usuario, vid, forma, parcelas, desconto)
                st.session_state["ultima_venda"] = vid
                st.rerun()
            if v["origem"] == "balcao":
                with c2.popover("Cancelar orçamento"):
                    mot = st.text_input("Motivo", key=f"motp_{vid}")
                    if st.button("Confirmar", key=f"cancp_{vid}"):
                        with ui.operacao("Orçamento cancelado."):
                            svc.cancelar(usuario, vid, mot)
                        st.rerun()

# ---------------------------------------------------------------------------
# HISTÓRICO
# ---------------------------------------------------------------------------
with aba_hist:
    c1, c2, c3 = st.columns([1, 1, 2])
    ini = c1.date_input("De", ui.hoje() - timedelta(days=30), format="DD/MM/YYYY", key="h_ini")
    fim = c2.date_input("Até", ui.hoje(), format="DD/MM/YYYY", key="h_fim")
    status = c3.multiselect("Status", ["concluida", "orcamento", "cancelada"], default=["concluida", "cancelada"],
                            format_func={"concluida": "Concluída", "orcamento": "Orçamento", "cancelada": "Cancelada"}.get)
    hist = q.vendas(ini, fim, status or None)
    if hist.empty:
        st.info("Nenhuma venda no período.")
    else:
        concl = hist[hist["status"] == "concluida"]
        m1, m2, m3 = st.columns(3)
        m1.metric("Vendas concluídas", len(concl))
        m2.metric("Faturamento", ui.brl(concl["total"].sum()))
        m3.metric("Ticket médio", ui.brl(concl["total"].mean() if len(concl) else 0))
        hist["forma"] = hist["forma_pagamento"].map(FORMAS_VENDA)
        ev = ui.tabela(
            hist[["id", "data", "cliente", "origem", "status", "subtotal", "desconto", "total", "forma", "parcelas", "vendedor"]], moeda=['subtotal', 'desconto', 'total'],
            hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="hist",
            column_config={"id": "Nº", "data": ui.datahora_col("Data"), "cliente": "Cliente", "origem": "Origem", "status": "Status",
                           "subtotal": "Subtotal", "desconto": "Desconto", "total": "Total",
                           "forma": "Pagamento", "parcelas": "Parc.", "vendedor": "Usuário"})
        if ev.selection.rows:
            v = hist.iloc[ev.selection.rows[0]]
            vid = int(v["id"])
            st.markdown(f"#### Venda nº {vid}")
            ui.tabela(q.itens_venda(vid), moeda=['preco_unitario', 'total', 'custo_unitario'], hide_index=True, width="stretch",
                         column_config={"id": None, "descricao": "Item", "lote": "Lote", "quantidade": "Qtd",
                                        "preco_unitario": "Preço unitário", "total": "Total",
                                        "custo_unitario": "Custo unit."})
            c1, c2 = st.columns(2)
            with c1:
                mostrar_comprovante(vid, "hist")
            if v["status"] == "concluida" and auth.permitido("cancelar_venda"):
                with c2.popover("Cancelar venda (estorna estoque e financeiro)", icon=":material/undo:"):
                    mot = st.text_input("Motivo *", key=f"moth_{vid}")
                    if st.button("Confirmar cancelamento", key=f"canch_{vid}", type="primary"):
                        with ui.operacao(f"Venda nº {vid} cancelada e estornada."):
                            svc.cancelar(usuario, vid, mot)
                        st.rerun()
