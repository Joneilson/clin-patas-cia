"""Login com Google (st.login / OIDC) e autorização por perfil.

Regras (RN18):
  * só entra quem tem e-mail ativo na tabela `usuario`;
  * e-mails listados em [app] admins (Secrets) viram administradores no
    primeiro login;
  * com [app] auto_cadastro = true, qualquer conta Google nova entra com
    perfil "avaliador" (usado para o professor avaliar o sistema).
"""
from __future__ import annotations

import streamlit as st

from core import db
from core.config import PAGINAS_POR_PERFIL, PERFIS, pode


def _segredo(secao: str, chave: str, padrao=None):
    try:
        return st.secrets.get(secao, {}).get(chave, padrao)
    except FileNotFoundError:
        return padrao


def _carregar_ou_cadastrar(email: str, nome: str) -> dict | None:
    email = email.strip().lower()
    admins = {e.strip().lower() for e in (_segredo("app", "admins", []) or [])}
    with db.transacao() as cur:
        cur.execute("select * from usuario where email = %s", (email,))
        u = cur.fetchone()
        if u is None:
            if email in admins:
                perfil = "admin"
            elif _segredo("app", "auto_cadastro", False):
                perfil = "avaliador"
            else:
                return None
            cur.execute(
                "insert into usuario (email, nome, perfil) values (%s, %s, %s) returning *",
                (email, nome or email, perfil),
            )
            u = cur.fetchone()
        if not u["ativo"]:
            return None
        cur.execute("update usuario set ultimo_acesso = now() where id = %s", (u["id"],))
    return u


def _ambiente_local() -> bool:
    """O modo [dev] só vale fora do Cloud: no navegador local ou nos testes (sem requisição)."""
    try:
        host = (st.context.headers.get("Host") or "").split(":")[0]
    except Exception:
        host = ""
    return host in ("", "localhost", "127.0.0.1")


def _recarregar(id_: int) -> dict | None:
    """Perfil e situação atuais: desativar ou trocar o perfil vale na hora, sem novo login."""
    u = db.consultar_um("select * from usuario where id = %s", (id_,))
    return u if u and u["ativo"] else None


def _tela_login() -> None:
    _, meio, _ = st.columns([1, 1.2, 1])
    with meio:
        st.write("")
        st.image("assets/logo.png", width="stretch")
        st.markdown(
            "<p style='text-align:center'>Atendimentos, vendas, compras, estoque e financeiro integrados.</p>",
            unsafe_allow_html=True)
        st.button("Entrar com Google", type="primary", icon=":material/login:", on_click=st.login,
                  args=("google",), width="stretch")
        st.caption("Acesso restrito a usuários cadastrados.")


def exigir_login() -> dict:
    """Garante um usuário autorizado na sessão e o devolve."""
    email_dev = _segredo("dev", "usuario_email") if _ambiente_local() else None
    if email_dev:  # somente para desenvolvimento local
        email, nome = email_dev, _segredo("dev", "usuario_nome", "Usuário de teste")
    else:
        if not st.user.is_logged_in:
            _tela_login()
            st.stop()
        if st.user.get("email_verified") is False:
            st.error("Esta conta Google não tem o e-mail verificado.")
            st.button("Sair", on_click=st.logout)
            st.stop()
        email, nome = st.user.email, st.user.get("name") or st.user.email

    u = st.session_state.get("usuario")
    if u is not None and u["email"] == email.lower():
        u = _recarregar(u["id"])
        if u is None:
            st.session_state.pop("usuario", None)
            st.error("Seu acesso foi desativado por um administrador.")
            if not email_dev:
                st.button("Sair", on_click=st.logout)
            st.stop()
        st.session_state["usuario"] = u
    else:
        u = _carregar_ou_cadastrar(email, nome)
        if u is None:
            st.error(f"O e-mail **{email}** não tem acesso ao sistema. Peça a um administrador para cadastrá-lo.")
            if not email_dev:
                st.button("Sair", on_click=st.logout)
            st.stop()
        st.session_state["usuario"] = u
    return u


def usuario() -> dict:
    if "usuario" not in st.session_state:   # acesso direto pela URL: passa pelo login
        return exigir_login()
    return st.session_state["usuario"]


def nome_perfil(perfil: str) -> str:
    return PERFIS.get(perfil, perfil)


def pode_ver(pagina: str) -> bool:
    return usuario()["perfil"] in PAGINAS_POR_PERFIL.get(pagina, set())


def exigir_pagina(pagina: str) -> dict:
    """Bloqueia o acesso direto pela URL a uma página fora do perfil."""
    u = usuario()
    if not pode_ver(pagina):
        st.error("Seu perfil não tem acesso a esta página.")
        st.stop()
    return u


def permitido(acao: str) -> bool:
    return pode(usuario()["perfil"], acao)
