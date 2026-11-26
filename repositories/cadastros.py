"""Repositório dos cadastros: SQL de gravação e leitura das entidades base."""
from __future__ import annotations

from psycopg import Cursor, sql

from core import db

# Colunas que a aplicação pode gravar em cada tabela (saldos, custos e
# autoria ficam de fora: são mantidos pelo banco).
COLUNAS = {
    "tutor": ["nome", "cpf", "telefone", "email", "endereco", "ativo"],
    "pet": ["tutor_id", "nome", "especie", "raca", "porte", "sexo", "data_nascimento", "ativo"],
    "fornecedor": ["razao_social", "cnpj", "telefone", "email", "ativo"],
    "produto": ["sku", "nome", "categoria_id", "tipo", "unidade", "controla_lote", "preco_venda", "estoque_minimo", "ativo"],
    "servico": ["nome", "tipo", "duracao_min", "exige_veterinario", "ativo"],
    "profissional": ["nome", "tipo", "crmv", "usuario_id", "ativo"],
    "usuario": ["email", "nome", "perfil", "ativo"],
}


def _filtrar(tabela: str, dados: dict) -> dict:
    permitidas = COLUNAS[tabela]
    return {k: v for k, v in dados.items() if k in permitidas}


def inserir(cur: Cursor, tabela: str, dados: dict) -> int:
    dados = _filtrar(tabela, dados)
    q = sql.SQL("insert into {} ({}) values ({}) returning id").format(
        sql.Identifier(tabela),
        sql.SQL(", ").join(map(sql.Identifier, dados)),
        sql.SQL(", ").join(sql.Placeholder() * len(dados)),
    )
    cur.execute(q, list(dados.values()))
    return cur.fetchone()["id"]


def atualizar(cur: Cursor, tabela: str, id_: int, dados: dict) -> None:
    dados = _filtrar(tabela, dados)
    if not dados:
        return
    q = sql.SQL("update {} set {} where id = %s").format(
        sql.Identifier(tabela),
        sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in dados),
    )
    cur.execute(q, [*dados.values(), id_])


def obter(tabela: str, id_: int) -> dict | None:
    return db.consultar_um(sql.SQL("select * from {} where id = %s").format(sql.Identifier(tabela)), (id_,))


# ---------------------------------------------------------------------------
# Listagens
# ---------------------------------------------------------------------------
def tutores(busca: str = "", incluir_inativos: bool = False):
    return db.consultar_df(
        """select t.id, t.nome, t.cpf, t.telefone, t.email, t.endereco, t.ativo,
                  (select count(*) from pet p where p.tutor_id = t.id and p.ativo) as pets, t.criado_em
             from tutor t
            where (%(i)s or t.ativo)
              and (%(b)s = '' or t.nome ilike '%%' || %(b)s || '%%' or t.cpf like %(b)s || '%%' or t.telefone ilike '%%' || %(b)s || '%%')
            order by t.nome limit 500""",
        {"b": busca.strip(), "i": incluir_inativos},
    )


def pets(busca: str = "", incluir_inativos: bool = False):
    return db.consultar_df(
        """select p.id, p.nome, p.especie, p.raca, p.porte, p.sexo, p.data_nascimento, t.nome as tutor,
                  p.tutor_id, p.ativo
             from pet p join tutor t on t.id = p.tutor_id
            where (%(i)s or p.ativo)
              and (%(b)s = '' or p.nome ilike '%%' || %(b)s || '%%' or t.nome ilike '%%' || %(b)s || '%%')
            order by p.nome limit 500""",
        {"b": busca.strip(), "i": incluir_inativos},
    )


def fornecedores(incluir_inativos: bool = False):
    return db.consultar_df(
        "select id, razao_social, cnpj, telefone, email, ativo from fornecedor where (%s or ativo) order by razao_social",
        (incluir_inativos,),
    )


def produtos(incluir_inativos: bool = False, tipos: tuple = ("revenda", "insumo", "medicamento")):
    return db.consultar_df(
        """select p.id, p.sku, p.nome, c.nome as categoria, p.categoria_id, p.tipo, p.unidade, p.controla_lote,
                  p.preco_venda, p.custo_medio, p.saldo_atual, p.estoque_minimo, p.ativo
             from produto p join categoria_produto c on c.id = p.categoria_id
            where (%s or p.ativo) and p.tipo = any(%s)
            order by p.nome""",
        (incluir_inativos, list(tipos)),
    )


def categorias_produto():
    return db.consultar("select id, nome from categoria_produto order by nome")


def servicos(incluir_inativos: bool = False):
    return db.consultar_df(
        """select s.id, s.nome, s.tipo, s.duracao_min, s.exige_veterinario, s.ativo,
                  max(sp.preco) filter (where sp.porte = 'pequeno') as preco_pequeno,
                  max(sp.preco) filter (where sp.porte = 'medio')   as preco_medio,
                  max(sp.preco) filter (where sp.porte = 'grande')  as preco_grande
             from servico s left join servico_preco sp on sp.servico_id = s.id
            where (%s or s.ativo)
            group by s.id order by s.nome""",
        (incluir_inativos,),
    )


def precos_servico(servico_id: int) -> dict:
    return {r["porte"]: r["preco"] for r in db.consultar(
        "select porte, preco from servico_preco where servico_id = %s", (servico_id,))}


def insumos_servico(servico_id: int):
    return db.consultar_df(
        """select si.produto_id, p.nome as produto, p.unidade, si.quantidade
             from servico_insumo si join produto p on p.id = si.produto_id
            where si.servico_id = %s order by p.nome""",
        (servico_id,),
    )


def profissionais(incluir_inativos: bool = False):
    return db.consultar_df(
        """select p.id, p.nome, p.tipo, p.crmv, p.usuario_id, u.email as usuario, p.ativo
             from profissional p left join usuario u on u.id = p.usuario_id
            where (%s or p.ativo) order by p.nome""",
        (incluir_inativos,),
    )


def usuarios():
    return db.consultar_df(
        "select id, nome, email, perfil, ativo, ultimo_acesso, criado_em from usuario where email <> 'sistema@patas.local' order by nome"
    )


def gravar_precos_servico(cur: Cursor, servico_id: int, precos: dict) -> None:
    for porte, preco in precos.items():
        cur.execute(
            """insert into servico_preco (servico_id, porte, preco) values (%s, %s, %s)
               on conflict (servico_id, porte) do update set preco = excluded.preco""",
            (servico_id, porte, preco),
        )


def gravar_insumos_servico(cur: Cursor, servico_id: int, insumos: list[tuple[int, float]]) -> None:
    cur.execute("delete from servico_insumo where servico_id = %s", (servico_id,))
    for produto_id, quantidade in insumos:
        cur.execute(
            "insert into servico_insumo (servico_id, produto_id, quantidade) values (%s, %s, %s)",
            (servico_id, produto_id, quantidade),
        )
