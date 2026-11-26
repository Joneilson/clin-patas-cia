-- =====================================================================
-- Patas & Cia ERP — Operações integradas
--
-- Cada função abaixo é UMA operação de negócio e roda inteira na
-- transação de quem a chamou: grava o fato e todos os seus efeitos nos
-- outros módulos (estoque, vendas, financeiro) ou não grava nada.
-- A camada services/ do Python valida perfil e entrada e chama estas
-- funções; as triggers do 001_schema.sql continuam garantindo as regras.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Utilitários
-- ---------------------------------------------------------------------
create or replace function fn_hoje() returns date
language sql stable as $$
  select (fn_agora() at time zone 'America/Recife')::date
$$;

-- Divide um valor em n parcelas; a última absorve os centavos.
create or replace function fn_dividir(p_total numeric, p_n int)
returns table (numero int, valor numeric)
language sql immutable as $$
  select i, case when i < p_n then trunc(p_total / p_n, 2)
                 else p_total - trunc(p_total / p_n, 2) * (p_n - 1) end
    from generate_series(1, p_n) i
$$;

create or replace function fn_categoria_fin(p_nome text) returns bigint
language plpgsql stable as $$
declare v bigint;
begin
  select id into v from categoria_financeira where nome = p_nome;
  if v is null then raise exception 'Categoria financeira "%" não cadastrada.', p_nome; end if;
  return v;
end $$;

create or replace function fn_conta_padrao(p_forma text) returns bigint
language sql stable as $$
  select id from conta
   where ativo and tipo = case when p_forma = 'dinheiro' then 'caixa' else 'banco' end
   order by id limit 1
$$;

-- Lote com saldo suficiente que vence primeiro (FEFO), sem lote vencido.
create or replace function fn_lote_fefo(p_produto bigint, p_qtd numeric) returns bigint
language plpgsql stable as $$
declare
  v bigint;
  nome text;
begin
  select l.id into v from lote l
   where l.produto_id = p_produto and l.saldo >= p_qtd and l.validade >= fn_hoje()
   order by l.validade, l.id limit 1;
  if v is null then
    select p.nome into nome from produto p where p.id = p_produto;
    raise exception 'Nenhum lote válido de "%" com saldo para % unidade(s).', nome, p_qtd;
  end if;
  return v;
end $$;

-- =====================================================================
-- COMPRAS
-- =====================================================================

-- p_itens: [{"produto_id":1,"quantidade":10,"custo_unitario":12.5,"lote_codigo":"A1","validade":"2027-01-31"}]
create or replace function op_criar_compra(p_fornecedor bigint, p_parcelas int, p_itens jsonb)
returns bigint language plpgsql as $$
declare v_id bigint;
begin
  if jsonb_array_length(coalesce(p_itens, '[]')) = 0 then
    raise exception 'A compra precisa de pelo menos um item.';
  end if;
  insert into compra (fornecedor_id, parcelas) values (p_fornecedor, p_parcelas) returning id into v_id;
  insert into compra_item (compra_id, produto_id, quantidade, custo_unitario, lote_codigo, validade)
  select v_id, (i->>'produto_id')::bigint, (i->>'quantidade')::numeric, (i->>'custo_unitario')::numeric,
         nullif(i->>'lote_codigo', ''), nullif(i->>'validade', '')::date
    from jsonb_array_elements(p_itens) i;
  return v_id;
end $$;

-- Recebimento: estoque (entrada + custo médio + lotes) e contas a pagar.
create or replace function op_receber_compra(p_compra bigint, p_numero_nf text, p_primeiro_vencimento date)
returns bigint language plpgsql as $$
declare
  c       compra%rowtype;
  it      record;
  v_lote  bigint;
  v_tit   bigint;
begin
  select * into c from compra where id = p_compra for update;
  if not found then raise exception 'Compra % não encontrada.', p_compra; end if;
  if c.status <> 'aberta' then raise exception 'A compra % já está "%".', p_compra, c.status; end if;
  if c.total <= 0 then raise exception 'A compra % não tem itens.', p_compra; end if;

  update compra set status = 'recebida', recebida_em = fn_agora(), numero_nf = p_numero_nf,
                    primeiro_vencimento = p_primeiro_vencimento
   where id = p_compra;

  for it in select ci.*, p.controla_lote, p.nome
              from compra_item ci join produto p on p.id = ci.produto_id
             where ci.compra_id = p_compra loop
    v_lote := null;
    if it.controla_lote then
      if it.lote_codigo is null then
        raise exception 'Informe lote e validade de "%".', it.nome;
      end if;
      insert into lote (produto_id, codigo, validade) values (it.produto_id, it.lote_codigo, it.validade)
      on conflict (produto_id, codigo) do nothing;
      select id into v_lote from lote where produto_id = it.produto_id and codigo = it.lote_codigo;
    end if;
    insert into mov_estoque (produto_id, lote_id, tipo, quantidade, custo_unitario, compra_item_id)
    values (it.produto_id, v_lote, 'entrada_compra', it.quantidade, it.custo_unitario, it.id);
  end loop;

  insert into titulo (tipo, categoria_id, descricao, fornecedor_id, compra_id, valor_total)
  values ('pagar', fn_categoria_fin('Compra de mercadorias'),
          'Compra ' || p_compra || coalesce(' — NF ' || p_numero_nf, ''), c.fornecedor_id, p_compra, c.total)
  returning id into v_tit;

  insert into parcela (titulo_id, numero, valor, vencimento)
  select v_tit, d.numero, d.valor, p_primeiro_vencimento + (d.numero - 1) * interval '1 month'
    from fn_dividir(c.total, c.parcelas) d;
  return v_tit;
end $$;

-- Cancelamento: aberta → só cancela; recebida → devolve ao fornecedor e cancela o que não foi pago.
create or replace function op_cancelar_compra(p_compra bigint, p_motivo text)
returns void language plpgsql as $$
declare
  c   compra%rowtype;
  t   titulo%rowtype;
begin
  select * into c from compra where id = p_compra for update;
  if not found then raise exception 'Compra % não encontrada.', p_compra; end if;
  if coalesce(trim(p_motivo), '') = '' then raise exception 'Informe o motivo do cancelamento.'; end if;

  if c.status = 'recebida' then
    select * into t from titulo where compra_id = p_compra for update;
    if exists (select 1 from parcela where titulo_id = t.id and status = 'aberta' and valor_pago > 0) then
      raise exception 'Há parcela parcialmente paga; estorne o pagamento antes de cancelar.';
    end if;

    insert into mov_estoque (produto_id, lote_id, tipo, quantidade, custo_unitario, compra_item_id, observacao)
    select ci.produto_id, l.id, 'devolucao_compra', ci.quantidade, ci.custo_unitario, ci.id, p_motivo
      from compra_item ci
      left join lote l on l.produto_id = ci.produto_id and l.codigo = ci.lote_codigo
     where ci.compra_id = p_compra;

    update parcela set status = 'cancelada' where titulo_id = t.id and status = 'aberta';
    if not exists (select 1 from parcela where titulo_id = t.id and status = 'paga') then
      update titulo set status = 'cancelado', cancelado_em = fn_agora(),
                        motivo_cancelamento = 'Compra cancelada: ' || p_motivo
       where id = t.id;
    end if;
  elsif c.status <> 'aberta' then
    raise exception 'A compra % já está "%".', p_compra, c.status;
  end if;

  update compra set status = 'cancelada', cancelada_em = fn_agora(), motivo_cancelamento = p_motivo
   where id = p_compra;
end $$;

-- =====================================================================
-- VENDAS
-- =====================================================================

-- p_itens: [{"produto_id":1,"quantidade":2,"preco_unitario":10.0}]  (preço opcional: usa o de cadastro)
create or replace function op_criar_venda(p_tutor bigint, p_itens jsonb)
returns bigint language plpgsql as $$
declare v_id bigint;
begin
  if jsonb_array_length(coalesce(p_itens, '[]')) = 0 then
    raise exception 'A venda precisa de pelo menos um item.';
  end if;
  if exists (select 1 from jsonb_array_elements(p_itens) i
               join produto p on p.id = (i->>'produto_id')::bigint
              where p.tipo = 'insumo' or not p.ativo) then
    raise exception 'Insumos internos e produtos inativos não podem ser vendidos.';
  end if;
  insert into venda (tutor_id) values (p_tutor) returning id into v_id;
  insert into venda_item (venda_id, produto_id, quantidade, preco_unitario)
  select v_id, p.id, (i->>'quantidade')::numeric, coalesce((i->>'preco_unitario')::numeric, p.preco_venda)
    from jsonb_array_elements(p_itens) i
    join produto p on p.id = (i->>'produto_id')::bigint;
  return v_id;
end $$;

-- Conclusão: estoque (saída), contas a receber e, se à vista, a entrada no caixa.
create or replace function op_concluir_venda(p_venda bigint, p_forma text, p_parcelas int default 1,
                                             p_desconto numeric default 0, p_conta bigint default null)
returns bigint language plpgsql as $$
declare
  v      venda%rowtype;
  it     record;
  v_tit  bigint;
  v_par  bigint;
  v_conta bigint;
  v_total numeric;
begin
  select * into v from venda where id = p_venda for update;
  if not found then raise exception 'Venda % não encontrada.', p_venda; end if;
  if v.status <> 'orcamento' then raise exception 'A venda % já está "%".', p_venda, v.status; end if;
  if not exists (select 1 from venda_item where venda_id = p_venda) then
    raise exception 'A venda % não tem itens.', p_venda;
  end if;
  if p_forma <> 'credito' and p_parcelas > 1 then
    raise exception 'Parcelamento só no cartão de crédito.';
  end if;

  -- lote (FEFO) e custo de cada item, congelados antes de fechar a venda
  for it in select vi.id, vi.produto_id, vi.atendimento_id, vi.quantidade, p.controla_lote, p.custo_medio
              from venda_item vi left join produto p on p.id = vi.produto_id
             where vi.venda_id = p_venda loop
    if it.produto_id is not null then
      update venda_item
         set lote_id = case when it.controla_lote then fn_lote_fefo(it.produto_id, it.quantidade) end,
             custo_unitario = it.custo_medio
       where id = it.id;
    else
      update venda_item
         set custo_unitario = (select coalesce(sum(m.quantidade * m.custo_unitario), 0)
                                 from mov_estoque m
                                where m.atendimento_id = it.atendimento_id and m.tipo = 'consumo_atendimento')
       where id = it.id;
    end if;
  end loop;

  update venda set status = 'concluida', concluida_em = fn_agora(), forma_pagamento = p_forma,
                   parcelas = p_parcelas, desconto = coalesce(p_desconto, 0)
   where id = p_venda
   returning total into v_total;

  insert into mov_estoque (produto_id, lote_id, tipo, quantidade, custo_unitario, venda_item_id)
  select produto_id, lote_id, 'saida_venda', quantidade, custo_unitario, id
    from venda_item where venda_id = p_venda and produto_id is not null;

  if v_total = 0 then
    return null;   -- venda 100% bonificada: não há o que receber
  end if;

  insert into titulo (tipo, categoria_id, descricao, tutor_id, venda_id, valor_total)
  values ('receber', fn_categoria_fin('Vendas e serviços'), 'Venda ' || p_venda, v.tutor_id, p_venda, v_total)
  returning id into v_tit;

  insert into parcela (titulo_id, numero, valor, vencimento)
  select v_tit, d.numero, d.valor,
         case when p_forma = 'credito' then fn_hoje() + d.numero * interval '1 month' else fn_hoje() end
    from fn_dividir(v_total, p_parcelas) d;

  -- dinheiro, PIX e débito entram no caixa/banco na hora
  if p_forma in ('dinheiro', 'pix', 'debito') then
    v_conta := coalesce(p_conta, fn_conta_padrao(p_forma));
    select id into v_par from parcela where titulo_id = v_tit;
    insert into baixa (parcela_id, valor, conta_id, forma_pagamento)
    values (v_par, v_total, v_conta, p_forma);
  end if;
  return v_tit;
end $$;

-- Cancelamento: devolve o estoque, estorna os recebimentos e cancela o título.
create or replace function op_cancelar_venda(p_venda bigint, p_motivo text)
returns void language plpgsql as $$
declare
  v  venda%rowtype;
  b  baixa%rowtype;
  t  bigint;
begin
  select * into v from venda where id = p_venda for update;
  if not found then raise exception 'Venda % não encontrada.', p_venda; end if;
  if coalesce(trim(p_motivo), '') = '' then raise exception 'Informe o motivo do cancelamento.'; end if;
  if v.status = 'cancelada' then raise exception 'A venda % já está cancelada.', p_venda; end if;

  update venda set status = 'cancelada', cancelada_em = fn_agora(), motivo_cancelamento = p_motivo
   where id = p_venda;

  if v.status = 'concluida' then
    insert into mov_estoque (produto_id, lote_id, tipo, quantidade, custo_unitario, venda_item_id, observacao)
    select produto_id, lote_id, 'estorno_venda', quantidade, custo_unitario, id, p_motivo
      from venda_item where venda_id = p_venda and produto_id is not null;

    select id into t from titulo where venda_id = p_venda for update;
    if t is not null then
      for b in select bx.* from baixa bx join parcela par on par.id = bx.parcela_id
                where par.titulo_id = t and bx.tipo = 'baixa'
                  and not exists (select 1 from baixa e where e.estorno_de = bx.id) loop
        insert into baixa (parcela_id, tipo, estorno_de, valor, juros, desconto, conta_id, forma_pagamento)
        values (b.parcela_id, 'estorno', b.id, b.valor, b.juros, b.desconto, b.conta_id, b.forma_pagamento);
      end loop;
      update parcela set status = 'cancelada' where titulo_id = t and status <> 'cancelada';
      update titulo set status = 'cancelado', cancelado_em = fn_agora(),
                        motivo_cancelamento = 'Venda cancelada: ' || p_motivo
       where id = t;
    end if;
  end if;
end $$;

-- =====================================================================
-- OPERACIONAL — ATENDIMENTOS
-- =====================================================================
create or replace function op_agendar_atendimento(p_pet bigint, p_servico bigint, p_profissional bigint,
                                                  p_inicio timestamptz, p_observacoes text default null)
returns bigint language plpgsql as $$
declare
  s     servico%rowtype;
  prof  profissional%rowtype;
  v_id  bigint;
begin
  select * into s from servico where id = p_servico;
  select * into prof from profissional where id = p_profissional;
  if not s.ativo or not prof.ativo then raise exception 'Serviço ou profissional inativo.'; end if;
  if s.exige_veterinario and prof.tipo <> 'veterinario' then
    raise exception '"%" só pode ser feito por veterinário.', s.nome;
  end if;
  if not exists (select 1 from pet where id = p_pet and ativo) then raise exception 'Pet inativo.'; end if;
  begin
    insert into atendimento (pet_id, servico_id, profissional_id, inicio_previsto, fim_previsto, observacoes)
    values (p_pet, p_servico, p_profissional, p_inicio, p_inicio + s.duracao_min * interval '1 minute', p_observacoes)
    returning id into v_id;
  exception when exclusion_violation then
    raise exception '% já tem atendimento nesse horário.', prof.nome;
  end;
  return v_id;
end $$;

create or replace function op_iniciar_atendimento(p_atendimento bigint)
returns void language plpgsql as $$
begin
  update atendimento set status = 'em_atendimento', iniciado_em = fn_agora() where id = p_atendimento;
  if not found then raise exception 'Atendimento % não encontrado.', p_atendimento; end if;
end $$;

-- Conclusão: consome os insumos (FEFO), registra a vacina e gera a cobrança (venda em aberto).
create or replace function op_concluir_atendimento(p_atendimento bigint, p_peso numeric default null,
                                                   p_observacoes text default null,
                                                   p_proxima_dose date default null)
returns bigint language plpgsql as $$
declare
  a        atendimento%rowtype;
  s        servico%rowtype;
  pe       pet%rowtype;
  ins      record;
  v_valor  numeric;
  v_lote   bigint;
  v_venda  bigint;
begin
  select * into a from atendimento where id = p_atendimento for update;
  if not found then raise exception 'Atendimento % não encontrado.', p_atendimento; end if;
  if a.status <> 'em_atendimento' then
    raise exception 'Só é possível concluir um atendimento em andamento (status atual: %).', a.status;
  end if;
  select * into s from servico where id = a.servico_id;
  select * into pe from pet where id = a.pet_id;
  select preco into v_valor from servico_preco where servico_id = s.id and porte = pe.porte;
  if v_valor is null then raise exception 'Serviço "%" sem preço para porte %.', s.nome, pe.porte; end if;

  update atendimento
     set status = 'concluido', concluido_em = fn_agora(), valor = v_valor,
         peso_kg = coalesce(p_peso, peso_kg), observacoes = coalesce(p_observacoes, observacoes)
   where id = p_atendimento;

  for ins in select si.produto_id, si.quantidade, p.controla_lote, p.custo_medio, c.nome as categoria
               from servico_insumo si
               join produto p on p.id = si.produto_id
               join categoria_produto c on c.id = p.categoria_id
              where si.servico_id = s.id loop
    v_lote := case when ins.controla_lote then fn_lote_fefo(ins.produto_id, ins.quantidade) end;
    insert into mov_estoque (produto_id, lote_id, tipo, quantidade, custo_unitario, atendimento_id)
    values (ins.produto_id, v_lote, 'consumo_atendimento', ins.quantidade, ins.custo_medio, p_atendimento);

    if s.tipo = 'vacina' and ins.categoria = 'Vacinas' then
      insert into vacinacao (atendimento_id, produto_id, lote_id, aplicada_em, proxima_dose)
      values (p_atendimento, ins.produto_id, v_lote, fn_agora(),
              coalesce(p_proxima_dose, fn_hoje() + 365));
    end if;
  end loop;

  insert into venda (tutor_id, origem) values (pe.tutor_id, 'atendimento') returning id into v_venda;
  insert into venda_item (venda_id, atendimento_id, quantidade, preco_unitario)
  values (v_venda, p_atendimento, 1, v_valor);
  return v_venda;
end $$;

create or replace function op_cancelar_atendimento(p_atendimento bigint, p_falta boolean default false,
                                                   p_motivo text default null)
returns void language plpgsql as $$
begin
  update atendimento
     set status = case when p_falta then 'faltou' else 'cancelado' end,
         observacoes = concat_ws(' | ', observacoes, nullif(p_motivo, ''))
   where id = p_atendimento;
  if not found then raise exception 'Atendimento % não encontrado.', p_atendimento; end if;
end $$;

-- =====================================================================
-- FINANCEIRO
-- =====================================================================
create or replace function op_baixar_parcela(p_parcela bigint, p_valor numeric, p_conta bigint, p_forma text,
                                             p_juros numeric default 0, p_desconto numeric default 0)
returns bigint language plpgsql as $$
declare v_id bigint;
begin
  insert into baixa (parcela_id, valor, juros, desconto, conta_id, forma_pagamento)
  values (p_parcela, p_valor, coalesce(p_juros, 0), coalesce(p_desconto, 0), p_conta, p_forma)
  returning id into v_id;
  return v_id;
end $$;

create or replace function op_estornar_baixa(p_baixa bigint)
returns bigint language plpgsql as $$
declare
  b    baixa%rowtype;
  v_id bigint;
begin
  select * into b from baixa where id = p_baixa;
  if not found or b.tipo <> 'baixa' then raise exception 'Baixa % não encontrada.', p_baixa; end if;
  if exists (select 1 from baixa where estorno_de = p_baixa) then
    raise exception 'A baixa % já foi estornada.', p_baixa;
  end if;
  insert into baixa (parcela_id, tipo, estorno_de, valor, juros, desconto, conta_id, forma_pagamento)
  values (b.parcela_id, 'estorno', b.id, b.valor, b.juros, b.desconto, b.conta_id, b.forma_pagamento)
  returning id into v_id;   -- a trigger reabre a parcela e o título e lança a saída no caixa
  return v_id;
end $$;

-- Despesa avulsa (aluguel, energia, salários...): gera conta a pagar parcelada.
create or replace function op_lancar_despesa(p_categoria bigint, p_descricao text, p_valor numeric,
                                             p_vencimento date, p_parcelas int default 1,
                                             p_fornecedor bigint default null)
returns bigint language plpgsql as $$
declare v_tit bigint;
begin
  if (select tipo from categoria_financeira where id = p_categoria) <> 'despesa' then
    raise exception 'Escolha uma categoria de despesa.';
  end if;
  insert into titulo (tipo, categoria_id, descricao, fornecedor_id, valor_total)
  values ('pagar', p_categoria, p_descricao, p_fornecedor, p_valor) returning id into v_tit;
  insert into parcela (titulo_id, numero, valor, vencimento)
  select v_tit, d.numero, d.valor, p_vencimento + (d.numero - 1) * interval '1 month'
    from fn_dividir(p_valor, p_parcelas) d;
  return v_tit;
end $$;

create or replace function op_cancelar_titulo(p_titulo bigint, p_motivo text)
returns void language plpgsql as $$
declare t titulo%rowtype;
begin
  select * into t from titulo where id = p_titulo for update;
  if t.venda_id is not null or t.compra_id is not null then
    raise exception 'Este título veio de uma venda ou compra: cancele a operação de origem.';
  end if;
  if exists (select 1 from parcela where titulo_id = p_titulo and valor_pago > 0) then
    raise exception 'Estorne os pagamentos antes de cancelar o título.';
  end if;
  update parcela set status = 'cancelada' where titulo_id = p_titulo and status = 'aberta';
  update titulo set status = 'cancelado', cancelado_em = fn_agora(), motivo_cancelamento = p_motivo
   where id = p_titulo;
end $$;

-- =====================================================================
-- ESTOQUE
-- =====================================================================
create or replace function op_ajustar_estoque(p_produto bigint, p_tipo text, p_quantidade numeric,
                                              p_observacao text, p_lote bigint default null)
returns bigint language plpgsql as $$
declare v_id bigint;
begin
  if p_tipo not in ('ajuste_entrada', 'ajuste_saida', 'perda') then
    raise exception 'Tipo de ajuste inválido: %.', p_tipo;
  end if;
  if coalesce(trim(p_observacao), '') = '' then raise exception 'Justifique o ajuste.'; end if;
  insert into mov_estoque (produto_id, lote_id, tipo, quantidade, custo_unitario, observacao)
  select p_produto, p_lote, p_tipo, p_quantidade, custo_medio, p_observacao from produto where id = p_produto
  returning id into v_id;
  return v_id;
end $$;
