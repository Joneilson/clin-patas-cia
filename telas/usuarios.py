"""Usuários: quem pode entrar no sistema e com qual perfil (somente administrador)."""
import streamlit as st

from core import auth, ui
from core.config import PAGINAS_POR_PERFIL, PERFIS
from repositories import cadastros as repo
from services import cadastros as svc

usuario = auth.exigir_pagina("usuarios")
ui.mostrar_aviso()
st.title("Usuários")
st.caption("O login é feito com a conta Google. Só entram e-mails cadastrados e ativos aqui.")

df = repo.usuarios()
df["perfil_txt"] = df["perfil"].map(PERFIS)
ev = st.dataframe(df[["nome", "email", "perfil_txt", "ativo", "ultimo_acesso"]], hide_index=True,
                  width="stretch", on_select="rerun", selection_mode="single-row", key="usuarios",
                  column_config={"nome": "Nome", "email": "E-mail Google", "perfil_txt": "Perfil", "ativo": "Ativo",
                                 "ultimo_acesso": ui.datahora_col("Último acesso")})
sel = df.iloc[ev.selection.rows[0]].to_dict() if ev.selection.rows else None

with st.form(f"usuario_{sel['id'] if sel else 'novo'}", clear_on_submit=sel is None):
    st.markdown(f"**{'Editar ' + sel['nome'] if sel else 'Novo usuário'}**")
    c1, c2, c3, c4 = st.columns([2, 3, 2, 1])
    nome = c1.text_input("Nome *", sel["nome"] if sel else "")
    email = c2.text_input("E-mail Google *", sel["email"] if sel else "")
    perfis = list(PERFIS)
    perfil = c3.selectbox("Perfil", perfis, format_func=PERFIS.get,
                          index=perfis.index(sel["perfil"]) if sel else perfis.index("atendente"))
    ativo = c4.checkbox("Ativo", bool(sel["ativo"]) if sel else True)
    if st.form_submit_button("Salvar", type="primary"):
        with ui.operacao("Usuário salvo."):
            svc.salvar_usuario(usuario, {"nome": nome, "email": email, "perfil": perfil, "ativo": ativo},
                               int(sel["id"]) if sel else None)
        st.rerun()

with st.expander("O que cada perfil acessa"):
    linhas = [{"Perfil": PERFIS[p], **{pag.capitalize(): ("✓" if p in perfis_pag else "") for pag, perfis_pag in PAGINAS_POR_PERFIL.items()}}
              for p in PERFIS]
    st.dataframe(linhas, hide_index=True, width="stretch")
    st.caption("Avaliador: opera todos os módulos para avaliar o sistema, sem gerenciar usuários. "
               "Desconto acima de 10% exige administrador.")
