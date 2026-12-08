"""Patas & Cia ERP — ponto de entrada: login, perfil e menu por perfil."""
import psycopg
import streamlit as st

from core import auth, ui
from core.config import NOME_EMPRESA

st.set_page_config(page_title=f"{NOME_EMPRESA} ERP", page_icon="assets/icone.png", layout="wide")
st.logo("assets/logo_horizontal.png", size="large", icon_image="assets/icone.png")
ui.estilo_marca()

try:
    usuario = auth.exigir_login()
except psycopg.OperationalError:
    st.error("Não foi possível conectar ao banco de dados. Confira a URI em [db] url nos Secrets e se o "
             "projeto do Supabase está ativo (o plano grátis pausa após 7 dias sem uso).", icon=":material/cloud_off:")
    st.stop()

PAGINAS = {
    "Operação": [
        ("inicio", "telas/inicio.py", "Início", ":material/home:"),
        ("atendimentos", "telas/atendimentos.py", "Atendimentos", ":material/pets:"),
        ("vendas", "telas/vendas.py", "Vendas", ":material/point_of_sale:"),
        ("compras", "telas/compras.py", "Compras", ":material/local_shipping:"),
        ("estoque", "telas/estoque.py", "Estoque", ":material/inventory_2:"),
        ("financeiro", "telas/financeiro.py", "Financeiro", ":material/account_balance_wallet:"),
    ],
    "Cadastros": [
        ("cadastros", "telas/cadastros.py", "Cadastros", ":material/folder_shared:"),
    ],
    "Sistema": [
        ("usuarios", "telas/usuarios.py", "Usuários", ":material/manage_accounts:"),
        ("administracao", "telas/administracao.py", "Administração", ":material/settings:"),
    ],
}

menu = {}
for grupo, paginas in PAGINAS.items():
    visiveis = [
        st.Page(arquivo, title=titulo, icon=icone, url_path=chave, default=(chave == "inicio"))
        for chave, arquivo, titulo, icone in paginas
        if auth.pode_ver(chave)
    ]
    if visiveis:
        menu[grupo] = visiveis

navegacao = st.navigation(menu)

with st.sidebar:
    st.caption(f"{usuario['nome']}  \n{usuario['email']}  \nPerfil: **{auth.nome_perfil(usuario['perfil'])}**")
    if st.button("Sair", icon=":material/logout:", width="stretch"):
        st.session_state.clear()
        st.logout()

navegacao.run()
