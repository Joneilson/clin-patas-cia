"""Administração: volume de dados e gerador de histórico de operações (base do BI)."""
from datetime import date, timedelta

import streamlit as st

from core import auth, ui
from core.db import ErroNegocio
from repositories import consultas as q
from scripts import gerar_operacoes as gerador

usuario = auth.exigir_pagina("administracao")
st.title("Administração")

st.subheader("Dados no sistema")
c = q.contagens()
cols = st.columns(4)
for col, (rotulo, chave) in zip(cols * 2, [("Tutores", "tutores"), ("Pets", "pets"), ("Atendimentos", "atendimentos"),
                                           ("Vendas", "vendas"), ("Compras", "compras"),
                                           ("Movimentações de estoque", "movimentacoes"), ("Baixas", "baixas"),
                                           ("Movimentos de caixa", "movimentos_caixa")]):
    col.metric(rotulo, f"{c[chave]:,}".replace(",", "."))
if c["primeira_venda"]:
    st.caption(f"Vendas de {ui.data_br(c['primeira_venda'])} a {ui.data_br(c['ultima_venda'])}.")

st.subheader("Gerar histórico de operações")
st.markdown(
    "Simula o dia a dia da clínica num período passado — clientes novos, compras de reposição, atendimentos, "
    "vendas de balcão, despesas do mês, pagamentos, perdas — **usando as mesmas regras de negócio das telas**. "
    "Nada é inserido direto nas tabelas: estoque, custo médio, contas e caixa são consequência das operações. "
    "As operações ficam registradas em nome de uma equipe simulada (usuários inativos, sem acesso ao sistema)."
)
ultima = gerador.ultima_data_simulada()
inicio_padrao = (ultima + timedelta(days=1)) if ultima else date(2026, 6, 1)
ontem = ui.hoje() - timedelta(days=1)

if ultima and ultima >= ontem:
    st.success(f"O histórico já está gerado até {ui.data_br(ultima)}.")
else:
    with st.form("gerar"):
        c1, c2, c3 = st.columns(3)
        ini = c1.date_input("De", inicio_padrao, min_value=inicio_padrao, max_value=ontem, format="DD/MM/YYYY")
        fim = c2.date_input("Até", ontem, min_value=inicio_padrao, max_value=ontem, format="DD/MM/YYYY")
        futura = c3.checkbox("Agendar também os próximos 7 dias", True)
        st.caption("Leva alguns minutos (um dia simulado por transação). Mantenha esta aba aberta até terminar. "
                   "Se for interrompido, rode de novo: ele continua do último dia gerado.")
        if st.form_submit_button("Gerar histórico", type="primary", icon=":material/play_arrow:"):
            barra = st.progress(0.0, "Preparando...")
            try:
                res = gerador.gerar(usuario, ini, fim, progresso=lambda p, m: barra.progress(p, m), agenda_futura=futura)
            except ErroNegocio as e:
                st.error(str(e))
            else:
                barra.progress(1.0, "Concluído")
                st.success("Histórico gerado.")
                st.markdown("**Operações registradas**")
                st.dataframe([{"Operação": k, "Quantidade": v} for k, v in sorted(res["operacoes"].items())],
                             hide_index=True)
                if res["recusadas_pelas_regras"]:
                    st.markdown("**Tentativas recusadas pelas regras de negócio** (ex.: falta de saldo)")
                    st.dataframe([{"Motivo": k, "Quantidade": v} for k, v in res["recusadas_pelas_regras"].items()],
                                 hide_index=True)
