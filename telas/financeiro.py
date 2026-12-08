"""Financeiro: contas a receber e a pagar, baixas, despesas, fluxo de caixa e estornos."""
from datetime import timedelta

import streamlit as st

from core import auth, ui
from core.config import FORMAS_BAIXA
from repositories import cadastros as repo_cad
from repositories import consultas as q
from services import financeiro as svc

usuario = auth.exigir_pagina("financeiro")
ui.mostrar_aviso()
st.title("Financeiro")

saldos = q.saldos_contas()
cols = st.columns(len(saldos) + 1)
for col, s in zip(cols, saldos):
    col.metric(s["nome"], ui.brl(s["saldo"]))
cols[-1].metric("Total disponível", ui.brl(sum(s["saldo"] for s in saldos)))

aba_rec, aba_pag, aba_desp, aba_fluxo, aba_baixas = st.tabs(
    ["Contas a receber", "Contas a pagar", "Lançar despesa", "Fluxo de caixa", "Baixas e estornos"])

contas = q.contas()
mapa_contas = {c["id"]: c["nome"] for c in contas}


def tela_parcelas(tipo: str, chave: str):
    df = q.parcelas_abertas(tipo)
    if df.empty:
        st.success("Nenhuma parcela em aberto.")
        return
    vencido = df[df["dias_atraso"] > 0]["saldo"].sum()
    c1, c2, c3 = st.columns(3)
    c1.metric(f"Em aberto ({len(df)} parcelas)", ui.brl(df["saldo"].sum()))
    c2.metric("Vencido", ui.brl(vencido))
    c3.metric("Vence em 7 dias", ui.brl(df[(df["vencimento"] >= ui.hoje()) &
                                            (df["vencimento"] <= ui.hoje() + timedelta(days=7))]["saldo"].sum()))
    so_venc = st.toggle("Só vencidas", key=f"sv_{chave}")
    if so_venc:
        df = df[df["dias_atraso"] > 0]
    ev = ui.tabela(
        df[["vencimento", "descricao", "contraparte", "parcela", "valor", "valor_pago", "saldo", "dias_atraso", "categoria"]], moeda=['valor', 'valor_pago', 'saldo'],
        hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key=f"par_{chave}",
        column_config={"vencimento": ui.data_col("Vencimento"), "descricao": "Descrição", "contraparte": "Cliente/fornecedor",
                       "parcela": "Parcela", "valor": "Valor", "valor_pago": "Valor pago",
                       "saldo": "Saldo", "dias_atraso": "Dias de atraso", "categoria": "Categoria"})
    if not ev.selection.rows:
        st.caption("Selecione uma parcela para registrar o " + ("recebimento." if tipo == "receber" else "pagamento."))
        return
    if not auth.permitido("baixar_parcela"):
        return
    p = df.iloc[ev.selection.rows[0]]
    pid = int(p["id"])
    with st.form(f"baixa_{pid}"):
        st.markdown(f"**{'Receber' if tipo == 'receber' else 'Pagar'}: {p['descricao']} — parcela {p['parcela']}**")
        c1, c2, c3 = st.columns(3)
        valor = c1.number_input("Valor da parcela quitado", 0.01, float(p["saldo"]), float(p["saldo"]), format="%.2f")
        juros = c2.number_input("Juros/multa", 0.0, format="%.2f")
        desconto = c3.number_input("Desconto", 0.0, format="%.2f")
        c1, c2 = st.columns(2)
        ids_c = list(mapa_contas)
        conta = c1.selectbox("Conta", ids_c, format_func=mapa_contas.get, index=len(ids_c) - 1)
        formas = list(FORMAS_BAIXA)
        forma = c2.selectbox("Forma", formas, format_func=FORMAS_BAIXA.get,
                             index=formas.index("pix" if tipo == "receber" else "boleto"))
        st.caption(f"Movimento no caixa: {ui.brl(valor + juros - desconto)}")
        if st.form_submit_button("Confirmar", type="primary"):
            with ui.operacao("Baixa registrada e lançada no fluxo de caixa."):
                svc.baixar(usuario, pid, valor, conta, forma, juros, desconto)
            st.rerun()


with aba_rec:
    tela_parcelas("receber", "rec")

with aba_pag:
    tela_parcelas("pagar", "pag")

with aba_desp:
    if not auth.permitido("lancar_despesa"):
        st.info("Seu perfil não lança despesas.")
    else:
        cats = q.categorias_financeiras("despesa")
        mapa_cat = {c["id"]: c["nome"] for c in cats if c["nome"] != "Compra de mercadorias"}
        forn = repo_cad.fornecedores()
        mapa_f = dict(zip(forn["id"], forn["razao_social"]))
        with st.form("despesa", clear_on_submit=True):
            st.markdown("**Nova despesa** (aluguel, salários, energia...) — gera conta a pagar")
            c1, c2 = st.columns([2, 3])
            cat = c1.selectbox("Categoria", list(mapa_cat), format_func=mapa_cat.get)
            desc = c2.text_input("Descrição *", placeholder="Ex.: Aluguel de dezembro")
            c1, c2, c3, c4 = st.columns(4)
            valor = c1.number_input("Valor total", 0.0, step=10.0, format="%.2f")
            venc = c2.date_input("1º vencimento", ui.hoje(), format="DD/MM/YYYY")
            parc = c3.number_input("Parcelas", 1, 12, 1)
            fid = c4.selectbox("Fornecedor (opcional)", [None, *mapa_f], format_func=lambda i: "—" if i is None else mapa_f[i])
            if st.form_submit_button("Lançar", type="primary"):
                with ui.operacao("Despesa lançada em Contas a pagar."):
                    svc.lancar_despesa(usuario, cat, desc, valor, venc, int(parc), fid)
                st.rerun()

with aba_fluxo:
    c1, c2 = st.columns(2)
    ini = c1.date_input("De", ui.hoje().replace(day=1), format="DD/MM/YYYY", key="f_ini")
    fim = c2.date_input("Até", ui.hoje(), format="DD/MM/YYYY", key="f_fim")
    fluxo = q.fluxo_caixa(ini, fim)
    if fluxo.empty:
        st.info("Nenhum movimento de caixa no período.")
    else:
        m1, m2, m3 = st.columns(3)
        m1.metric("Entradas", ui.brl(fluxo["entradas"].sum()))
        m2.metric("Saídas", ui.brl(fluxo["saidas"].sum()))
        m3.metric("Resultado do período", ui.brl(fluxo["saldo"].sum()))
        graf = fluxo.assign(dia=fluxo["dia"].map(lambda d: d.strftime("%Y-%m-%d"))).set_index("dia")[["entradas", "saidas"]].rename(columns={"entradas": "Entradas", "saidas": "Saídas"})
        st.bar_chart(graf, color=["#00A59B", "#2148B8"], stack=False, y_label="R$", x_label="Dia")
        st.markdown("**Resultado por categoria**")
        ui.tabela(q.resultado_por_categoria(ini, fim), moeda=['valor'], hide_index=True, width="stretch",
                     column_config={"categoria": "Categoria", "tipo": "Tipo", "valor": "Valor"})
        with st.expander("Movimentos de caixa do período"):
            ui.tabela(q.movimentos_caixa(ini, fim), moeda=['valor'], hide_index=True, width="stretch",
                         column_config={"ocorrido_em": ui.datahora_col("Data"), "conta": "Conta", "tipo": "Tipo",
                                        "valor": "Valor", "categoria": "Categoria", "descricao": "Descrição",
                                        "usuario": "Usuário"})

with aba_baixas:
    c1, c2 = st.columns(2)
    ini = c1.date_input("De", ui.hoje() - timedelta(days=7), format="DD/MM/YYYY", key="b_ini")
    fim = c2.date_input("Até", ui.hoje(), format="DD/MM/YYYY", key="b_fim")
    bx = q.baixas(ini, fim)
    if bx.empty:
        st.info("Nenhuma baixa no período.")
    else:
        bx["forma"] = bx["forma_pagamento"].map(FORMAS_BAIXA)
        ev = ui.tabela(
            bx[["id", "pago_em", "tipo", "tipo_titulo", "descricao", "parcela", "valor", "juros", "desconto", "forma",
                "conta", "usuario", "estornada"]], moeda=['valor', 'juros', 'desconto'],
            hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="baixas",
            column_config={"id": "Nº", "pago_em": ui.datahora_col("Data"), "tipo": "Lançamento", "tipo_titulo": "Título",
                           "descricao": "Descrição", "parcela": "Parc.", "valor": "Valor",
                           "juros": "Juros", "desconto": "Desconto", "forma": "Forma",
                           "conta": "Conta", "usuario": "Usuário", "estornada": "Estornada"})
        if ev.selection.rows and auth.permitido("estornar_baixa"):
            b = bx.iloc[ev.selection.rows[0]]
            if b["tipo"] == "baixa" and not b["estornada"]:
                if st.button(f"Estornar baixa nº {int(b['id'])}", icon=":material/undo:"):
                    with ui.operacao("Baixa estornada: parcela reaberta e saída lançada no caixa."):
                        svc.estornar(usuario, int(b["id"]))
                    st.rerun()
            else:
                st.caption("Esta linha já é um estorno ou já foi estornada.")
