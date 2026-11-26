"""Operacional: agenda, execução dos atendimentos e histórico do pet."""
from datetime import datetime, time, timedelta

import streamlit as st

from core import auth, ui
from core.config import PORTES, STATUS_ATENDIMENTO
from repositories import cadastros as repo_cad
from repositories import consultas as q
from services import atendimentos as svc

usuario = auth.exigir_pagina("atendimentos")
ui.mostrar_aviso()
st.title("Atendimentos")

aba_agenda, aba_agendar, aba_hist = st.tabs(["Agenda do dia", "Agendar", "Histórico do pet"])

ICONE = {"agendado": "🕒", "em_atendimento": "🩺", "concluido": "✅", "cancelado": "✖️", "faltou": "🚫"}

# ---------------------------------------------------------------------------
# AGENDA
# ---------------------------------------------------------------------------
with aba_agenda:
    profs = repo_cad.profissionais()
    mapa_prof = dict(zip(profs["id"], profs["nome"])) if not profs.empty else {}
    c1, c2 = st.columns([1, 2])
    dia = c1.date_input("Dia", ui.hoje(), format="DD/MM/YYYY")
    prof = c2.selectbox("Profissional", [None, *mapa_prof], format_func=lambda i: "Todos" if i is None else mapa_prof[i])

    ag = q.agenda(dia, prof)
    if ag.empty:
        st.info("Nenhum atendimento neste dia.")
    else:
        ag["situacao"] = ag["status"].map(lambda s: f"{ICONE[s]} {STATUS_ATENDIMENTO[s]}")
        ag["cobranca"] = ag["status_cobranca"].map({"orcamento": "A receber", "concluida": "Paga",
                                                     "cancelada": "Cancelada"}).fillna("—")
        evento = ui.tabela(
            ag[["inicio_previsto", "pet", "porte", "tutor", "servico", "profissional", "situacao", "valor", "cobranca"]], moeda=['valor'],
            hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="agenda",
            column_config={"inicio_previsto": st.column_config.DatetimeColumn("Horário", format="HH:mm", timezone="America/Recife"),
                           "pet": "Pet", "porte": "Porte", "tutor": "Tutor", "servico": "Serviço",
                           "profissional": "Profissional", "situacao": "Status", "valor": "Valor",
                           "cobranca": "Cobrança"})
        if not evento.selection.rows:
            st.caption("Selecione um atendimento na lista para iniciar, concluir ou cancelar.")
        else:
            a = ag.iloc[evento.selection.rows[0]]
            aid = int(a["id"])
            st.markdown(f"#### {a['servico']} — {a['pet']} ({a['tutor']})")
            st.caption(f"{ui.data_br(a['inicio_previsto'])} com {a['profissional']} · tel. {a['telefone'] or '—'}")

            if a["status"] == "agendado":
                c1, c2, c3 = st.columns(3)
                if c1.button("Iniciar atendimento", type="primary", icon=":material/play_arrow:",
                             disabled=not auth.permitido("atender")):
                    with ui.operacao("Atendimento iniciado."):
                        svc.iniciar(usuario, aid)
                    st.rerun()
                if c2.button("Marcar falta", icon=":material/person_off:"):
                    with ui.operacao("Falta registrada (sem cobrança e sem consumo de estoque)."):
                        svc.cancelar(usuario, aid, falta=True)
                    st.rerun()
                with c3.popover("Cancelar", icon=":material/cancel:"):
                    motivo = st.text_input("Motivo", key=f"mot_{aid}")
                    if st.button("Confirmar cancelamento", key=f"canc_{aid}"):
                        with ui.operacao("Atendimento cancelado."):
                            svc.cancelar(usuario, aid, falta=False, motivo=motivo)
                        st.rerun()
                if not auth.permitido("atender"):
                    st.caption("Seu perfil não inicia nem conclui atendimentos.")

            elif a["status"] == "em_atendimento":
                with st.form(f"concluir_{aid}"):
                    st.markdown("**Concluir atendimento** — baixa os insumos do estoque e gera a cobrança")
                    c1, c2 = st.columns([1, 3])
                    peso = c1.number_input("Peso (kg)", 0.0, 150.0, step=0.1, format="%.1f")
                    obs = c2.text_input("Observações", a["observacoes"] or "")
                    prox = None
                    if a["tipo_servico"] == "vacina":
                        prox = st.date_input("Próxima dose", ui.hoje() + timedelta(days=365), format="DD/MM/YYYY")
                    if st.form_submit_button("Concluir", type="primary", disabled=not auth.permitido("atender")):
                        with ui.operacao("Atendimento concluído. A cobrança está em Vendas → Pendentes."):
                            svc.concluir(usuario, aid, peso or None, obs, prox)
                        st.rerun()
                with st.popover("Cancelar atendimento em andamento"):
                    motivo = st.text_input("Motivo", key=f"mot2_{aid}")
                    if st.button("Confirmar", key=f"canc2_{aid}"):
                        with ui.operacao("Atendimento cancelado."):
                            svc.cancelar(usuario, aid, motivo=motivo)
                        st.rerun()

            elif a["status"] == "concluido" and a["status_cobranca"] == "orcamento":
                st.info("Atendimento concluído. Cobrança pendente: receba em **Vendas → Pendentes**.")
                if auth.pode_ver("vendas"):
                    st.page_link("telas/vendas.py", label="Ir para Vendas", icon=":material/point_of_sale:")

            with st.expander("Histórico de status"):
                st.dataframe(q.status_atendimento(aid), hide_index=True, width="stretch",
                             column_config={"registrado_em": ui.datahora_col("Data"), "status_anterior": "De",
                                            "status_novo": "Para", "usuario": "Usuário"})

# ---------------------------------------------------------------------------
# AGENDAR
# ---------------------------------------------------------------------------
with aba_agendar:
    if not auth.permitido("agendar"):
        st.info("Seu perfil não agenda atendimentos.")
    else:
        pets = q.pets_para_selecao()
        mapa_pet = {p["id"]: f"{p['nome']} — {p['tutor']} ({PORTES[p['porte']]})" for p in pets}
        porte_pet = {p["id"]: p["porte"] for p in pets}
        servs = repo_cad.servicos()
        profs = repo_cad.profissionais()

        c1, c2 = st.columns(2)
        pet_id = c1.selectbox("Pet", list(mapa_pet), format_func=mapa_pet.get, index=None,
                              placeholder="Digite para buscar o pet ou o tutor")
        mapa_serv = dict(zip(servs["id"], servs["nome"]))
        serv_id = c2.selectbox("Serviço", list(mapa_serv), format_func=mapa_serv.get, index=None,
                               placeholder="Escolha o serviço")
        if serv_id is not None:
            s = servs[servs["id"] == serv_id].iloc[0]
            tipo_exigido = "veterinario" if s["exige_veterinario"] else None
            elegiveis = profs if tipo_exigido is None else profs[profs["tipo"] == tipo_exigido]
            if pet_id is not None:
                preco = s[f"preco_{porte_pet[pet_id]}"]
                st.caption(f"Duração: {s['duracao_min']} min · Preço para o porte do pet: **{ui.brl(preco)}**")
        else:
            elegiveis = profs
        mapa_el = dict(zip(elegiveis["id"], elegiveis["nome"]))
        c1, c2, c3 = st.columns(3)
        prof_id = c1.selectbox("Profissional", list(mapa_el), format_func=mapa_el.get, index=None,
                               placeholder="Escolha o profissional")
        dia_ag = c2.date_input("Data", ui.hoje(), format="DD/MM/YYYY", key="dia_ag")
        hora = c3.time_input("Horário", time(9, 0), step=timedelta(minutes=15))
        obs = st.text_input("Observações", key="obs_ag")

        if prof_id is not None:
            ocupado = q.agenda(dia_ag, prof_id)
            ocupado = ocupado[ocupado["status"].isin(["agendado", "em_atendimento"])]
            if not ocupado.empty:
                horarios = ", ".join(f"{ui.data_br(r.inicio_previsto)[-5:]}–{ui.data_br(r.fim_previsto)[-5:]}"
                                     for r in ocupado.itertuples())
                st.caption(f"Horários já ocupados de {mapa_el[prof_id]} neste dia: {horarios}")

        if st.button("Agendar", type="primary", icon=":material/event_available:"):
            inicio = datetime.combine(dia_ag, hora, tzinfo=ui.TZ)
            with ui.operacao("Atendimento agendado."):
                svc.agendar(usuario, pet_id, serv_id, prof_id, inicio, obs)
            st.rerun()

# ---------------------------------------------------------------------------
# HISTÓRICO DO PET
# ---------------------------------------------------------------------------
with aba_hist:
    pets = q.pets_para_selecao()
    mapa_pet = {p["id"]: f"{p['nome']} — {p['tutor']}" for p in pets}
    pet_h = st.selectbox("Pet", list(mapa_pet), format_func=mapa_pet.get, index=None,
                         placeholder="Digite para buscar", key="pet_hist")
    if pet_h is not None:
        h = q.historico_pet(pet_h)
        if h.empty:
            st.info("Nenhum atendimento para este pet.")
        else:
            h["status"] = h["status"].map(STATUS_ATENDIMENTO)
            ui.tabela(h, moeda=['valor'], hide_index=True, width="stretch", column_config={
                "id": None, "inicio_previsto": ui.datahora_col("Data"), "servico": "Serviço", "profissional": "Profissional",
                "status": "Status", "valor": "Valor", "peso_kg": "Peso (kg)", "observacoes": "Observações",
                "proxima_dose": st.column_config.DateColumn("Próxima dose", format="DD/MM/YYYY"),
                "lote_vacina": "Lote da vacina"})
