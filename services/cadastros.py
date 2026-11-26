"""Regras de negócio dos cadastros (validação + gravação).

Nada é excluído (RN13): `ativo = False` inativa o registro, que some das
listas de seleção mas continua no histórico.
"""
from __future__ import annotations

from psycopg import Cursor

from core.db import ErroNegocio
from repositories import cadastros as repo
from services._base import exigir, exigir_texto, so_digitos, usar_transacao


def _salvar(usuario: dict, tabela: str, dados: dict, id_: int | None, cur: Cursor | None) -> int:
    with usar_transacao(usuario["id"], cur) as c:
        if id_ is None:
            return repo.inserir(c, tabela, dados)
        repo.atualizar(c, tabela, id_, dados)
        return id_


def salvar_tutor(usuario: dict, dados: dict, id_: int | None = None, cur: Cursor | None = None) -> int:
    exigir(usuario, "cadastrar_clientes")
    dados = {**dados, "nome": exigir_texto(dados.get("nome"), "nome")}
    dados["cpf"] = so_digitos(dados.get("cpf"))
    if dados["cpf"] and len(dados["cpf"]) != 11:
        raise ErroNegocio("CPF deve ter 11 dígitos.")
    for campo in ("telefone", "email", "endereco"):
        dados[campo] = (dados.get(campo) or "").strip() or None
    return _salvar(usuario, "tutor", dados, id_, cur)


def salvar_pet(usuario: dict, dados: dict, id_: int | None = None, cur: Cursor | None = None) -> int:
    exigir(usuario, "cadastrar_clientes")
    dados = {**dados, "nome": exigir_texto(dados.get("nome"), "nome")}
    if not dados.get("tutor_id"):
        raise ErroNegocio("Escolha o tutor do pet.")
    dados["raca"] = (dados.get("raca") or "").strip() or None
    return _salvar(usuario, "pet", dados, id_, cur)


def salvar_fornecedor(usuario: dict, dados: dict, id_: int | None = None, cur: Cursor | None = None) -> int:
    exigir(usuario, "cadastrar_catalogo")
    dados = {**dados, "razao_social": exigir_texto(dados.get("razao_social"), "razão social")}
    dados["cnpj"] = so_digitos(dados.get("cnpj"))
    if dados["cnpj"] and len(dados["cnpj"]) != 14:
        raise ErroNegocio("CNPJ deve ter 14 dígitos.")
    return _salvar(usuario, "fornecedor", dados, id_, cur)


def salvar_produto(usuario: dict, dados: dict, id_: int | None = None, cur: Cursor | None = None) -> int:
    exigir(usuario, "cadastrar_catalogo")
    dados = {**dados, "nome": exigir_texto(dados.get("nome"), "nome"),
             "sku": exigir_texto(dados.get("sku"), "código (SKU)").upper()}
    if dados.get("tipo") == "insumo":
        dados["preco_venda"] = None            # insumo interno não tem preço de venda
    elif not dados.get("preco_venda"):
        raise ErroNegocio("Informe o preço de venda.")
    if dados.get("tipo") == "medicamento":
        dados["controla_lote"] = True          # RN04
    if id_ is not None:
        atual = repo.obter("produto", id_)
        if atual and atual["controla_lote"] != dados.get("controla_lote") and float(atual["saldo_atual"]) > 0:
            raise ErroNegocio("Não é possível mudar o controle de lote de um produto com saldo em estoque.")
    return _salvar(usuario, "produto", dados, id_, cur)


def salvar_servico(usuario: dict, dados: dict, precos: dict, insumos: list[tuple[int, float]],
                   id_: int | None = None) -> int:
    exigir(usuario, "cadastrar_catalogo")
    dados = {**dados, "nome": exigir_texto(dados.get("nome"), "nome")}
    if any(p is None or p < 0 for p in precos.values()) or len(precos) != 3:
        raise ErroNegocio("Informe o preço para os três portes.")
    if dados.get("tipo") in ("consulta", "vacina"):
        dados["exige_veterinario"] = True      # RN19
    with usar_transacao(usuario["id"]) as cur:
        id_ = _salvar(usuario, "servico", dados, id_, cur)
        repo.gravar_precos_servico(cur, id_, precos)
        repo.gravar_insumos_servico(cur, id_, [(p, q) for p, q in insumos if p and q and q > 0])
    return id_


def salvar_profissional(usuario: dict, dados: dict, id_: int | None = None) -> int:
    exigir(usuario, "cadastrar_catalogo")
    dados = {**dados, "nome": exigir_texto(dados.get("nome"), "nome")}
    dados["crmv"] = (dados.get("crmv") or "").strip() or None
    if dados.get("tipo") == "veterinario" and not dados["crmv"]:
        raise ErroNegocio("Veterinário precisa ter CRMV.")
    return _salvar(usuario, "profissional", dados, id_, None)


def salvar_usuario(usuario: dict, dados: dict, id_: int | None = None) -> int:
    if usuario["perfil"] != "admin":
        raise ErroNegocio("Somente administradores gerenciam usuários.")
    dados = {**dados, "email": exigir_texto(dados.get("email"), "e-mail").lower(),
             "nome": exigir_texto(dados.get("nome"), "nome")}
    if "@" not in dados["email"]:
        raise ErroNegocio("E-mail inválido.")
    if id_ == usuario["id"] and (not dados.get("ativo", True) or dados.get("perfil") != "admin"):
        raise ErroNegocio("Você não pode remover o seu próprio acesso de administrador.")
    return _salvar(usuario, "usuario", dados, id_, None)
