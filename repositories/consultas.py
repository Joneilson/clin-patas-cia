"""Repositório de leitura dos módulos operacionais (consultas e relatórios)."""
from __future__ import annotations

from datetime import date

from core import db


# ---------------------------------------------------------------------------
# Atendimentos
# ---------------------------------------------------------------------------
def agenda(dia: date, profissional_id: int | None = None):
    return db.consultar_df(
        """select a.id, a.inicio_previsto, a.fim_previsto, a.status, s.nome as servico, s.tipo as tipo_servico,
                  pe.nome as pet, pe.porte, t.nome as tutor, t.telefone, pr.nome as profissional,
                  a.valor, a.peso_kg, a.observacoes,
                  (select v.status from venda_item vi join venda v on v.id = vi.venda_id
                    where vi.atendimento_id = a.id) as status_cobranca
             from atendimento a
             join servico s on s.id = a.servico_id
             join pet pe on pe.id = a.pet_id
             join tutor t on t.id = pe.tutor_id
             join profissional pr on pr.id = a.profissional_id
            where (a.inicio_previsto at time zone 'America/Recife')::date = %s
              and (%s::bigint is null or a.profissional_id = %s)
            order by a.inicio_previsto, pr.nome""",
        (dia, profissional_id, profissional_id),
    )


def historico_pet(pet_id: int):
    return db.consultar_df(
        """select a.id, a.inicio_previsto, s.nome as servico, pr.nome as profissional, a.status, a.valor,
                  a.peso_kg, a.observacoes, v.proxima_dose, l.codigo as lote_vacina
             from atendimento a
             join servico s on s.id = a.servico_id
             join profissional pr on pr.id = a.profissional_id
             left join vacinacao v on v.atendimento_id = a.id
             left join lote l on l.id = v.lote_id
            where a.pet_id = %s order by a.inicio_previsto desc""",
        (pet_id,),
    )


def status_atendimento(atendimento_id: int):
    return db.consultar_df(
        """select h.registrado_em, h.status_anterior, h.status_novo, u.nome as usuario
             from atendimento_status_hist h left join usuario u on u.id = h.usuario_id
            where h.atendimento_id = %s order by h.id""",
        (atendimento_id,),
    )


def pets_para_selecao():
    return db.consultar(
        """select p.id, p.nome, p.porte, p.especie, t.nome as tutor
             from pet p join tutor t on t.id = p.tutor_id
            where p.ativo and t.ativo order by p.nome, t.nome"""
    )


# ---------------------------------------------------------------------------
# Vendas
# ---------------------------------------------------------------------------
def vendas(inicio: date, fim: date, status: list[str] | None = None, origem: str | None = None):
    return db.consultar_df(
        """select v.id, coalesce(v.concluida_em, v.criado_em) as data, v.status, v.origem,
                  coalesce(t.nome, 'Consumidor final') as cliente, v.subtotal, v.desconto, v.total,
                  v.forma_pagamento, v.parcelas, u.nome as vendedor
             from venda v
             left join tutor t on t.id = v.tutor_id
             join usuario u on u.id = v.criado_por
            where (coalesce(v.concluida_em, v.criado_em) at time zone 'America/Recife')::date between %s and %s
              and (%s::text[] is null or v.status = any(%s))
              and (%s::text is null or v.origem = %s)
            order by v.id desc limit 1000""",
        (inicio, fim, status, status, origem, origem),
    )


def vendas_pendentes():
    return db.consultar_df(
        """select v.id, v.criado_em, v.origem, coalesce(t.nome, 'Consumidor final') as cliente, v.subtotal,
                  (select string_agg(coalesce(p.nome, s.nome || ' — ' || pe.nome), ', ')
                     from venda_item vi
                     left join produto p on p.id = vi.produto_id
                     left join atendimento a on a.id = vi.atendimento_id
                     left join servico s on s.id = a.servico_id
                     left join pet pe on pe.id = a.pet_id
                    where vi.venda_id = v.id) as itens
             from venda v left join tutor t on t.id = v.tutor_id
            where v.status = 'orcamento' order by v.id"""
    )


def venda(venda_id: int) -> dict | None:
    return db.consultar_um(
        """select v.*, coalesce(t.nome, 'Consumidor final') as cliente, t.cpf, u.nome as vendedor
             from venda v left join tutor t on t.id = v.tutor_id join usuario u on u.id = v.criado_por
            where v.id = %s""",
        (venda_id,),
    )


def itens_venda(venda_id: int):
    return db.consultar_df(
        """select vi.id, coalesce(p.nome, s.nome || ' — ' || pe.nome) as descricao, l.codigo as lote,
                  vi.quantidade, vi.preco_unitario, vi.total, vi.custo_unitario
             from venda_item vi
             left join produto p on p.id = vi.produto_id
             left join lote l on l.id = vi.lote_id
             left join atendimento a on a.id = vi.atendimento_id
             left join servico s on s.id = a.servico_id
             left join pet pe on pe.id = a.pet_id
            where vi.venda_id = %s order by vi.id""",
        (venda_id,),
    )


def produtos_venda():
    return db.consultar(
        """select id, sku, nome, preco_venda, saldo_atual, unidade, controla_lote
             from produto where ativo and tipo <> 'insumo' order by nome"""
    )


# ---------------------------------------------------------------------------
# Compras
# ---------------------------------------------------------------------------
def compras(status: list[str] | None = None):
    return db.consultar_df(
        """select c.id, c.criado_em, f.razao_social as fornecedor, c.status, c.numero_nf, c.total, c.parcelas,
                  c.primeiro_vencimento, c.recebida_em, u.nome as comprador
             from compra c join fornecedor f on f.id = c.fornecedor_id join usuario u on u.id = c.criado_por
            where (%s::text[] is null or c.status = any(%s))
            order by c.id desc limit 1000""",
        (status, status),
    )


def itens_compra(compra_id: int):
    return db.consultar_df(
        """select p.nome as produto, ci.quantidade, ci.custo_unitario, ci.total, ci.lote_codigo, ci.validade
             from compra_item ci join produto p on p.id = ci.produto_id where ci.compra_id = %s order by ci.id""",
        (compra_id,),
    )


# ---------------------------------------------------------------------------
# Estoque
# ---------------------------------------------------------------------------
def posicao_estoque():
    return db.consultar_df("select * from vw_estoque order by abaixo_do_minimo desc, nome")


def lotes(somente_com_saldo: bool = True):
    return db.consultar_df(
        """select l.id, p.nome as produto, l.codigo, l.validade, l.saldo, l.validade - current_date as dias_para_vencer,
                  l.produto_id
             from lote l join produto p on p.id = l.produto_id
            where (not %s or l.saldo > 0) order by l.validade""",
        (somente_com_saldo,),
    )


def movimentacoes(inicio: date, fim: date, produto_id: int | None = None, tipos: list[str] | None = None):
    return db.consultar_df(
        """select m.ocorrido_em, p.nome as produto, l.codigo as lote, m.tipo, m.sinal * m.quantidade as quantidade,
                  m.custo_unitario, m.observacao, u.nome as usuario,
                  coalesce('Compra ' || ci.compra_id, 'Venda ' || vi.venda_id, 'Atendimento ' || m.atendimento_id) as origem
             from mov_estoque m
             join produto p on p.id = m.produto_id
             left join lote l on l.id = m.lote_id
             left join compra_item ci on ci.id = m.compra_item_id
             left join venda_item vi on vi.id = m.venda_item_id
             join usuario u on u.id = m.usuario_id
            where (m.ocorrido_em at time zone 'America/Recife')::date between %s and %s
              and (%s::bigint is null or m.produto_id = %s)
              and (%s::text[] is null or m.tipo = any(%s))
            order by m.id desc limit 2000""",
        (inicio, fim, produto_id, produto_id, tipos, tipos),
    )


# ---------------------------------------------------------------------------
# Financeiro
# ---------------------------------------------------------------------------
def parcelas_abertas(tipo: str):
    return db.consultar_df(
        """select par.id, t.id as titulo_id, t.descricao, coalesce(tu.nome, f.razao_social, '—') as contraparte,
                  par.numero || '/' || (select count(*) from parcela x where x.titulo_id = t.id) as parcela,
                  par.vencimento, par.valor, par.valor_pago, par.valor - par.valor_pago as saldo,
                  greatest(current_date - par.vencimento, 0) as dias_atraso, cf.nome as categoria
             from parcela par
             join titulo t on t.id = par.titulo_id
             join categoria_financeira cf on cf.id = t.categoria_id
             left join tutor tu on tu.id = t.tutor_id
             left join fornecedor f on f.id = t.fornecedor_id
            where par.status = 'aberta' and t.tipo = %s
            order by par.vencimento, par.id""",
        (tipo,),
    )


def baixas(inicio: date, fim: date):
    return db.consultar_df(
        """select b.id, b.pago_em, b.tipo, t.tipo as tipo_titulo, t.descricao, par.numero as parcela, b.valor, b.juros,
                  b.desconto, b.forma_pagamento, c.nome as conta, u.nome as usuario,
                  exists (select 1 from baixa e where e.estorno_de = b.id) as estornada
             from baixa b
             join parcela par on par.id = b.parcela_id
             join titulo t on t.id = par.titulo_id
             join conta c on c.id = b.conta_id
             join usuario u on u.id = b.usuario_id
            where (b.pago_em at time zone 'America/Recife')::date between %s and %s
            order by b.id desc limit 2000""",
        (inicio, fim),
    )


def fluxo_caixa(inicio: date, fim: date):
    return db.consultar_df(
        """select dia, coalesce(sum(entradas), 0) as entradas, coalesce(sum(saidas), 0) as saidas,
                  sum(saldo_do_dia) as saldo
             from vw_fluxo_caixa_diario where dia between %s and %s group by dia order by dia""",
        (inicio, fim),
    )


def movimentos_caixa(inicio: date, fim: date):
    return db.consultar_df(
        """select m.ocorrido_em, c.nome as conta, m.tipo, m.valor, cf.nome as categoria, m.descricao, u.nome as usuario
             from movimento_caixa m
             join conta c on c.id = m.conta_id
             join categoria_financeira cf on cf.id = m.categoria_id
             join usuario u on u.id = m.usuario_id
            where (m.ocorrido_em at time zone 'America/Recife')::date between %s and %s
            order by m.id desc limit 2000""",
        (inicio, fim),
    )


def saldos_contas():
    return db.consultar("select * from vw_saldo_contas order by id")


def contas():
    return db.consultar("select id, nome, tipo from conta where ativo order by id")


def categorias_financeiras(tipo: str | None = None):
    return db.consultar(
        "select id, nome, tipo from categoria_financeira where (%s::text is null or tipo = %s) order by nome",
        (tipo, tipo),
    )


def resultado_por_categoria(inicio: date, fim: date):
    return db.consultar_df(
        """select cf.nome as categoria, cf.tipo,
                  sum(case m.tipo when 'entrada' then m.valor else -m.valor end) as valor
             from movimento_caixa m join categoria_financeira cf on cf.id = m.categoria_id
            where (m.ocorrido_em at time zone 'America/Recife')::date between %s and %s
            group by cf.nome, cf.tipo order by valor desc""",
        (inicio, fim),
    )


# ---------------------------------------------------------------------------
# Painel inicial
# ---------------------------------------------------------------------------
def indicadores_do_dia(dia: date) -> dict:
    return db.consultar_um(
        """select
             (select coalesce(sum(total), 0) from venda where status = 'concluida'
                and (concluida_em at time zone 'America/Recife')::date = %(d)s) as vendido_hoje,
             (select count(*) from venda where status = 'concluida'
                and (concluida_em at time zone 'America/Recife')::date = %(d)s) as vendas_hoje,
             (select count(*) from atendimento where (inicio_previsto at time zone 'America/Recife')::date = %(d)s
                and status not in ('cancelado')) as atendimentos_hoje,
             (select count(*) from atendimento where (inicio_previsto at time zone 'America/Recife')::date = %(d)s
                and status = 'concluido') as atendimentos_concluidos,
             (select coalesce(sum(valor - valor_pago), 0) from parcela par join titulo t on t.id = par.titulo_id
               where par.status = 'aberta' and t.tipo = 'receber') as a_receber,
             (select coalesce(sum(valor - valor_pago), 0) from parcela par join titulo t on t.id = par.titulo_id
               where par.status = 'aberta' and t.tipo = 'pagar') as a_pagar,
             (select coalesce(sum(valor - valor_pago), 0) from parcela par join titulo t on t.id = par.titulo_id
               where par.status = 'aberta' and t.tipo = 'pagar' and par.vencimento < %(d)s) as pagar_vencido,
             (select coalesce(sum(saldo), 0) from vw_saldo_contas) as saldo_contas""",
        {"d": dia},
    )


def estoque_baixo():
    return db.consultar_df(
        "select nome, saldo_atual, estoque_minimo, unidade from vw_estoque where abaixo_do_minimo order by nome"
    )


def lotes_a_vencer():
    return db.consultar_df("select produto, codigo, validade, saldo, dias_para_vencer from vw_lotes_a_vencer order by validade")


def vacinas_a_vencer():
    return db.consultar_df("select pet, tutor, telefone, vacina, proxima_dose from vw_vacinas_a_vencer order by proxima_dose")


def contagens() -> dict:
    return db.consultar_um(
        """select (select count(*) from tutor) as tutores, (select count(*) from pet) as pets,
                  (select count(*) from atendimento) as atendimentos, (select count(*) from venda) as vendas,
                  (select count(*) from compra) as compras, (select count(*) from mov_estoque) as movimentacoes,
                  (select count(*) from baixa) as baixas, (select count(*) from movimento_caixa) as movimentos_caixa,
                  (select min(criado_em) from venda) as primeira_venda, (select max(criado_em) from venda) as ultima_venda"""
    )
