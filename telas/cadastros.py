"""Cadastros: tutores, pets, produtos, serviços, fornecedores e equipe.

Cada aba: lista com busca → clique numa linha para editar, ou use o
formulário "Novo". Nada é excluído: desmarque "Ativo" para inativar.
"""
import pandas as pd
import streamlit as st

from core import auth, ui
from core.config import ESPECIES, PORTES
from repositories import cadastros as repo
from services import cadastros as svc

usuario = auth.exigir_pagina("cadastros")
ui.mostrar_aviso()
st.title("Cadastros")

pode_clientes = auth.permitido("cadastrar_clientes")
pode_catalogo = auth.permitido("cadastrar_catalogo")

TIPOS_PRODUTO = {"revenda": "Revenda", "medicamento": "Medicamento/vacina", "insumo": "Insumo interno"}
UNIDADES = ["un", "kg", "g", "ml", "l", "dose"]
TIPOS_SERVICO = {"consulta": "Consulta", "vacina": "Vacina", "banho": "Banho", "tosa": "Tosa"}
TIPOS_PROF = {"veterinario": "Veterinário", "tosador": "Tosador / banhista"}


def tabela_selecionavel(df: pd.DataFrame, chave: str, colunas: dict, moeda=(), moeda4=()) -> dict | None:
    """Mostra a lista e devolve a linha clicada (ou None)."""
    if df.empty:
        st.info("Nenhum registro encontrado.")
        return None
    visiveis = [c for c in colunas if c in df.columns]
    evento = ui.tabela(
        df[visiveis], moeda=moeda, moeda4=moeda4, hide_index=True, width="stretch", on_select="rerun",
        selection_mode="single-row", key=f"lista_{chave}", column_config=colunas,
    )
    linhas = evento.selection.rows
    if not linhas:
        return None
    # numpy → tipos Python; NaN → None
    return {k: (None if (not isinstance(v, (list, dict)) and pd.isna(v)) else (v.item() if hasattr(v, "item") else v))
            for k, v in df.iloc[linhas[0]].to_dict().items()}


def salvar(funcao, *args, sucesso: str, **kwargs):
    with ui.operacao(sucesso):
        funcao(usuario, *args, **kwargs)
    st.rerun()


def _idx(opcoes: list, valor, padrao=0) -> int:
    return opcoes.index(valor) if valor in opcoes else padrao


abas = []
if pode_clientes or usuario["perfil"] == "veterinario":
    abas += ["Tutores", "Pets"]
abas += ["Produtos", "Serviços"]
if pode_catalogo:
    abas += ["Fornecedores", "Equipe"]
tabs = dict(zip(abas, st.tabs(abas)))

# ---------------------------------------------------------------------------
# TUTORES
# ---------------------------------------------------------------------------
if "Tutores" in tabs:
    with tabs["Tutores"]:
        c1, c2 = st.columns([3, 1])
        busca = c1.text_input("Buscar por nome, CPF ou telefone", key="busca_tutor")
        inativos = c2.toggle("Mostrar inativos", key="inat_tutor")
        sel = tabela_selecionavel(repo.tutores(busca, inativos), "tutor", {
            "nome": "Nome", "cpf": "CPF", "telefone": "Telefone", "email": "E-mail", "pets": "Pets",
            "ativo": "Ativo"})
        if pode_clientes:
            titulo = f"Editar tutor: {sel['nome']}" if sel else "Novo tutor"
            with st.form(f"form_tutor_{sel['id'] if sel else 'novo'}", clear_on_submit=sel is None):
                st.markdown(f"**{titulo}**")
                c1, c2, c3 = st.columns(3)
                nome = c1.text_input("Nome *", sel["nome"] if sel else "")
                cpf = c2.text_input("CPF (só números)", sel["cpf"] or "" if sel else "", max_chars=14)
                tel = c3.text_input("Telefone", sel["telefone"] or "" if sel else "")
                c1, c2, c3 = st.columns([2, 3, 1])
                email = c1.text_input("E-mail", sel["email"] or "" if sel else "")
                end = c2.text_input("Endereço", sel["endereco"] or "" if sel else "")
                ativo = c3.checkbox("Ativo", sel["ativo"] if sel else True)
                if st.form_submit_button("Salvar", type="primary"):
                    salvar(svc.salvar_tutor, {"nome": nome, "cpf": cpf, "telefone": tel, "email": email,
                                              "endereco": end, "ativo": ativo},
                           sel["id"] if sel else None, sucesso="Tutor salvo.")
            if sel:
                st.caption("Clique de novo na linha selecionada para voltar ao cadastro de novo tutor.")

# ---------------------------------------------------------------------------
# PETS
# ---------------------------------------------------------------------------
if "Pets" in tabs:
    with tabs["Pets"]:
        c1, c2 = st.columns([3, 1])
        busca = c1.text_input("Buscar por nome do pet ou do tutor", key="busca_pet")
        inativos = c2.toggle("Mostrar inativos", key="inat_pet")
        df = repo.pets(busca, inativos)
        if not df.empty:
            df["especie_txt"] = df["especie"].map(ESPECIES)
            df["porte_txt"] = df["porte"].map(PORTES)
        sel = tabela_selecionavel(df, "pet", {
            "nome": "Pet", "especie_txt": "Espécie", "raca": "Raça", "porte_txt": "Porte", "sexo": "Sexo",
            "data_nascimento": ui.data_col("Nascimento"), "tutor": "Tutor", "ativo": "Ativo"})
        if pode_clientes:
            tutores = repo.tutores()
            mapa_tutores = dict(zip(tutores["id"], tutores["nome"])) if not tutores.empty else {}
            with st.form(f"form_pet_{sel['id'] if sel else 'novo'}", clear_on_submit=sel is None):
                st.markdown(f"**{'Editar pet: ' + sel['nome'] if sel else 'Novo pet'}**")
                c1, c2, c3 = st.columns(3)
                ids_t = list(mapa_tutores)
                tutor_id = c1.selectbox("Tutor *", ids_t, format_func=mapa_tutores.get,
                                        index=_idx(ids_t, sel["tutor_id"]) if sel else None,
                                        placeholder="Escolha o tutor")
                nome = c2.text_input("Nome *", sel["nome"] if sel else "")
                raca = c3.text_input("Raça", sel["raca"] or "" if sel else "")
                c1, c2, c3, c4, c5 = st.columns(5)
                esp_ops, porte_ops = list(ESPECIES), list(PORTES)
                especie = c1.selectbox("Espécie", esp_ops, format_func=ESPECIES.get,
                                       index=_idx(esp_ops, sel["especie"]) if sel else 0)
                porte = c2.selectbox("Porte", porte_ops, format_func=PORTES.get,
                                     index=_idx(porte_ops, sel["porte"]) if sel else 0,
                                     help="Define o preço de banho e tosa.")
                sexo = c3.selectbox("Sexo", ["M", "F"], index=_idx(["M", "F"], sel["sexo"]) if sel else 0)
                nasc = c4.date_input("Nascimento", sel["data_nascimento"] if sel and pd.notna(sel["data_nascimento"]) else None,
                                     format="DD/MM/YYYY", max_value=ui.hoje())
                ativo = c5.checkbox("Ativo", sel["ativo"] if sel else True)
                if st.form_submit_button("Salvar", type="primary"):
                    salvar(svc.salvar_pet, {"tutor_id": tutor_id, "nome": nome, "raca": raca, "especie": especie,
                                            "porte": porte, "sexo": sexo, "data_nascimento": nasc, "ativo": ativo},
                           sel["id"] if sel else None, sucesso="Pet salvo.")

# ---------------------------------------------------------------------------
# PRODUTOS
# ---------------------------------------------------------------------------
with tabs["Produtos"]:
    inativos = st.toggle("Mostrar inativos", key="inat_prod")
    df = repo.produtos(inativos)
    if not df.empty:
        df["tipo_txt"] = df["tipo"].map(TIPOS_PRODUTO)
    sel = tabela_selecionavel(df, "produto", {
        "sku": "SKU", "nome": "Produto", "categoria": "Categoria", "tipo_txt": "Tipo", "unidade": "Un.",
        "preco_venda": "Preço de venda", "custo_medio": "Custo médio",
        "saldo_atual": "Saldo", "estoque_minimo": "Mínimo", "controla_lote": "Lote", "ativo": "Ativo"},
        moeda=["preco_venda"], moeda4=["custo_medio"])
    st.caption("Saldo e custo médio não são editáveis: mudam só por compras, vendas, atendimentos e ajustes.")
    if pode_catalogo:
        cats = repo.categorias_produto()
        mapa_cat = {c["id"]: c["nome"] for c in cats}
        with st.form(f"form_prod_{sel['id'] if sel else 'novo'}", clear_on_submit=sel is None):
            st.markdown(f"**{'Editar produto: ' + sel['nome'] if sel else 'Novo produto'}**")
            c1, c2, c3 = st.columns([1, 3, 2])
            sku = c1.text_input("SKU *", sel["sku"] if sel else "")
            nome = c2.text_input("Nome *", sel["nome"] if sel else "")
            ids_c = list(mapa_cat)
            cat = c3.selectbox("Categoria", ids_c, format_func=mapa_cat.get,
                               index=_idx(ids_c, sel["categoria_id"]) if sel else 0)
            c1, c2, c3, c4, c5, c6 = st.columns(6)
            tipo_ops = list(TIPOS_PRODUTO)
            tipo = c1.selectbox("Tipo", tipo_ops, format_func=TIPOS_PRODUTO.get,
                                index=_idx(tipo_ops, sel["tipo"]) if sel else 0)
            un = c2.selectbox("Unidade", UNIDADES, index=_idx(UNIDADES, sel["unidade"]) if sel else 0)
            preco = c3.number_input("Preço de venda", 0.0, step=1.0, format="%.2f",
                                    value=float(sel["preco_venda"]) if sel and pd.notna(sel["preco_venda"]) else 0.0)
            minimo = c4.number_input("Estoque mínimo", 0.0, step=1.0,
                                     value=float(sel["estoque_minimo"]) if sel else 0.0)
            lote = c5.checkbox("Controla lote", sel["controla_lote"] if sel else False,
                               help="Obrigatório para medicamentos e vacinas.")
            ativo = c6.checkbox("Ativo", sel["ativo"] if sel else True)
            if st.form_submit_button("Salvar", type="primary"):
                salvar(svc.salvar_produto, {"sku": sku, "nome": nome, "categoria_id": cat, "tipo": tipo,
                                            "unidade": un, "preco_venda": preco or None, "estoque_minimo": minimo,
                                            "controla_lote": lote, "ativo": ativo},
                       sel["id"] if sel else None, sucesso="Produto salvo.")

# ---------------------------------------------------------------------------
# SERVIÇOS (preço por porte + ficha técnica de insumos)
# ---------------------------------------------------------------------------
with tabs["Serviços"]:
    df = repo.servicos(incluir_inativos=True)
    if not df.empty:
        df["tipo_txt"] = df["tipo"].map(TIPOS_SERVICO)
    sel = tabela_selecionavel(df, "servico", {
        "nome": "Serviço", "tipo_txt": "Tipo", "duracao_min": "Duração (min)",
        "preco_pequeno": "Pequeno", "preco_medio": "Médio", "preco_grande": "Grande",
        "exige_veterinario": "Exige veterinário", "ativo": "Ativo"},
        moeda=["preco_pequeno", "preco_medio", "preco_grande"])
    if sel:
        st.markdown("**Ficha técnica** — insumos baixados do estoque a cada atendimento concluído")
        st.dataframe(repo.insumos_servico(int(sel["id"])), hide_index=True,
                     column_config={"produto_id": None, "produto": "Produto", "unidade": "Un.", "quantidade": "Quantidade"})
    if pode_catalogo:
        produtos = repo.produtos(tipos=("insumo", "medicamento"))
        mapa_prod = dict(zip(produtos["id"], produtos["nome"]))
        with st.form(f"form_serv_{sel['id'] if sel else 'novo'}", clear_on_submit=sel is None):
            st.markdown(f"**{'Editar serviço: ' + sel['nome'] if sel else 'Novo serviço'}**")
            c1, c2, c3, c4 = st.columns([3, 2, 1, 1])
            nome = c1.text_input("Nome *", sel["nome"] if sel else "")
            t_ops = list(TIPOS_SERVICO)
            tipo = c2.selectbox("Tipo", t_ops, format_func=TIPOS_SERVICO.get,
                                index=_idx(t_ops, sel["tipo"]) if sel else 0)
            dur = c3.number_input("Duração (min)", 5, 480, int(sel["duracao_min"]) if sel else 30, step=5)
            ativo = c4.checkbox("Ativo", sel["ativo"] if sel else True)
            st.markdown("Preço por porte")
            c1, c2, c3 = st.columns(3)
            p_peq = c1.number_input("Pequeno", 0.0, format="%.2f", value=float(sel["preco_pequeno"] or 0) if sel else 0.0)
            p_med = c2.number_input("Médio", 0.0, format="%.2f", value=float(sel["preco_medio"] or 0) if sel else 0.0)
            p_gra = c3.number_input("Grande", 0.0, format="%.2f", value=float(sel["preco_grande"] or 0) if sel else 0.0)
            st.markdown("Insumos consumidos (ficha técnica)")
            atuais = repo.insumos_servico(int(sel["id"])) if sel else pd.DataFrame(columns=["produto_id", "quantidade"])
            base = pd.DataFrame({"produto_id": atuais["produto_id"].tolist(),
                                 "quantidade": [float(x) for x in atuais["quantidade"]]})
            editado = st.data_editor(
                base, num_rows="dynamic", width="stretch", key=f"ins_{sel['id'] if sel else 'novo'}",
                column_config={
                    "produto_id": st.column_config.SelectboxColumn("Insumo", options=list(mapa_prod),
                                                                   format_func=mapa_prod.get, required=True),
                    "quantidade": st.column_config.NumberColumn("Quantidade", min_value=0.001, required=True)})
            if st.form_submit_button("Salvar", type="primary"):
                insumos = [(int(r.produto_id), float(r.quantidade)) for r in editado.itertuples()
                           if pd.notna(r.produto_id) and pd.notna(r.quantidade)]
                salvar(svc.salvar_servico,
                       {"nome": nome, "tipo": tipo, "duracao_min": dur, "ativo": ativo,
                        "exige_veterinario": tipo in ("consulta", "vacina")},
                       {"pequeno": p_peq, "medio": p_med, "grande": p_gra}, insumos,
                       sel["id"] if sel else None, sucesso="Serviço salvo.")

# ---------------------------------------------------------------------------
# FORNECEDORES
# ---------------------------------------------------------------------------
if "Fornecedores" in tabs:
    with tabs["Fornecedores"]:
        inativos = st.toggle("Mostrar inativos", key="inat_forn")
        sel = tabela_selecionavel(repo.fornecedores(inativos), "fornecedor", {
            "razao_social": "Razão social", "cnpj": "CNPJ", "telefone": "Telefone", "email": "E-mail",
            "ativo": "Ativo"})
        with st.form(f"form_forn_{sel['id'] if sel else 'novo'}", clear_on_submit=sel is None):
            st.markdown(f"**{'Editar fornecedor' if sel else 'Novo fornecedor'}**")
            c1, c2 = st.columns([3, 2])
            razao = c1.text_input("Razão social *", sel["razao_social"] if sel else "")
            cnpj = c2.text_input("CNPJ (só números)", sel["cnpj"] or "" if sel else "", max_chars=18)
            c1, c2, c3 = st.columns([2, 2, 1])
            tel = c1.text_input("Telefone", sel["telefone"] or "" if sel else "")
            email = c2.text_input("E-mail", sel["email"] or "" if sel else "")
            ativo = c3.checkbox("Ativo", sel["ativo"] if sel else True)
            if st.form_submit_button("Salvar", type="primary"):
                salvar(svc.salvar_fornecedor, {"razao_social": razao, "cnpj": cnpj, "telefone": tel,
                                               "email": email, "ativo": ativo},
                       sel["id"] if sel else None, sucesso="Fornecedor salvo.")

# ---------------------------------------------------------------------------
# EQUIPE (profissionais)
# ---------------------------------------------------------------------------
if "Equipe" in tabs:
    with tabs["Equipe"]:
        df = repo.profissionais(incluir_inativos=True)
        if not df.empty:
            df["tipo_txt"] = df["tipo"].map(TIPOS_PROF)
        sel = tabela_selecionavel(df, "prof", {"nome": "Nome", "tipo_txt": "Função", "crmv": "CRMV",
                                               "usuario": "Usuário do sistema", "ativo": "Ativo"})
        usuarios = repo.usuarios()
        mapa_u = dict(zip(usuarios["id"], usuarios["nome"] + " (" + usuarios["email"] + ")")) if not usuarios.empty else {}
        with st.form(f"form_prof_{sel['id'] if sel else 'novo'}", clear_on_submit=sel is None):
            st.markdown(f"**{'Editar profissional' if sel else 'Novo profissional'}**")
            c1, c2, c3 = st.columns([3, 2, 2])
            nome = c1.text_input("Nome *", sel["nome"] if sel else "")
            t_ops = list(TIPOS_PROF)
            tipo = c2.selectbox("Função", t_ops, format_func=TIPOS_PROF.get, index=_idx(t_ops, sel["tipo"]) if sel else 0)
            crmv = c3.text_input("CRMV (veterinário)", sel["crmv"] or "" if sel else "")
            c1, c2 = st.columns([3, 1])
            ids_u = list(mapa_u)
            uid = c1.selectbox("Usuário do sistema (opcional)", ids_u, format_func=mapa_u.get,
                               index=_idx(ids_u, sel["usuario_id"]) if sel and pd.notna(sel["usuario_id"]) else None,
                               placeholder="Nenhum")
            ativo = c2.checkbox("Ativo", sel["ativo"] if sel else True)
            if st.form_submit_button("Salvar", type="primary"):
                salvar(svc.salvar_profissional, {"nome": nome, "tipo": tipo, "crmv": crmv,
                                                 "usuario_id": int(uid) if uid else None, "ativo": ativo},
                       sel["id"] if sel else None, sucesso="Profissional salvo.")
