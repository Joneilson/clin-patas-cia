import streamlit as st

from core import auth, ui
from core.config import STATUS_ATENDIMENTO
from repositories import consultas as q

usuario = auth.exigir_pagina("inicio")
ui.mostrar_aviso()

hoje = ui.hoje()
st.title("Início")
st.caption(f"Resumo de {ui.data_br(hoje)}")

ind = q.indicadores_do_dia(hoje)
c1, c2, c3, c4 = st.columns(4)
c1.metric(f"Vendido hoje ({ind['vendas_hoje']} vendas)", ui.brl(ind["vendido_hoje"]))
c2.metric("Atendimentos concluídos hoje", f"{ind['atendimentos_concluidos']} de {ind['atendimentos_hoje']}")
if auth.pode_ver("financeiro"):
    c3.metric("A receber (em aberto)", ui.brl(ind["a_receber"]))
    c4.metric("Saldo em caixa e banco", ui.brl(ind["saldo_contas"]))
    if ind["pagar_vencido"]:
        st.warning(f"Há {ui.brl(ind['pagar_vencido'])} em contas a pagar vencidas.", icon=":material/warning:")

st.subheader("Agenda de hoje")
agenda = q.agenda(hoje)
if agenda.empty:
    st.info("Nenhum atendimento agendado para hoje.")
else:
    agenda["status"] = agenda["status"].map(STATUS_ATENDIMENTO)
    st.dataframe(
        agenda[["inicio_previsto", "pet", "tutor", "servico", "profissional", "status"]],
        hide_index=True, width="stretch",
        column_config={"inicio_previsto": st.column_config.DatetimeColumn("Horário", format="HH:mm", timezone="America/Recife"),
                       "pet": "Pet", "tutor": "Tutor", "servico": "Serviço", "profissional": "Profissional",
                       "status": "Status"},
    )

st.subheader("Alertas")
a1, a2, a3 = st.columns(3)
with a1:
    baixo = q.estoque_baixo()
    st.markdown(f"**Estoque abaixo do mínimo** ({len(baixo)})")
    if baixo.empty:
        st.success("Nenhum produto abaixo do mínimo.")
    else:
        st.dataframe(baixo, hide_index=True, width="stretch",
                     column_config={"nome": "Produto", "saldo_atual": "Saldo", "estoque_minimo": "Mínimo",
                                    "unidade": "Un."})
with a2:
    lotes = q.lotes_a_vencer()
    st.markdown(f"**Lotes vencidos ou a vencer em 30 dias** ({len(lotes)})")
    if lotes.empty:
        st.success("Nenhum lote perto do vencimento.")
    else:
        st.dataframe(lotes, hide_index=True, width="stretch",
                     column_config={"produto": "Produto", "codigo": "Lote", "validade": ui.data_col("Validade"),
                                    "saldo": "Saldo", "dias_para_vencer": "Dias"})
with a3:
    vac = q.vacinas_a_vencer()
    st.markdown(f"**Reforços de vacina nos próximos 30 dias** ({len(vac)})")
    if vac.empty:
        st.success("Nenhum reforço previsto.")
    else:
        st.dataframe(vac, hide_index=True, width="stretch",
                     column_config={"pet": "Pet", "tutor": "Tutor", "telefone": "Telefone", "vacina": "Vacina",
                                    "proxima_dose": st.column_config.DateColumn("Data", format="DD/MM/YYYY")})
