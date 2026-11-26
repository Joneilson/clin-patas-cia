-- =====================================================================
-- Patas & Cia ERP — Schema PostgreSQL (Supabase)
-- Clínica veterinária + pet shop · UFAPE · Sistemas de Informação 2026.2
--
-- Convenções
--   * Nada é apagado: cadastros são inativados (ativo = false) e
--     operações são canceladas ou estornadas.
--   * Livros-razão (mov_estoque, baixa, movimento_caixa,
--     atendimento_status_hist) são imutáveis: só aceitam INSERT.
--   * Saldos e custo médio são mantidos por trigger a partir das
--     movimentações; a aplicação nunca os altera diretamente.
--   * A aplicação identifica o usuário em cada transação com
--       select set_config('app.usuario_id', '<id>', true);
--     e os campos criado_por / usuario_id usam esse valor por padrão.
--   * set_config('app.agora', '<timestamp>', true) é opcional e
--     substitui o relógio (usado pelo gerador de histórico).
-- =====================================================================

create schema if not exists extensions;
create extension if not exists btree_gist with schema extensions;

-- ---------------------------------------------------------------------
-- Funções de contexto (usuário e relógio da transação)
-- ---------------------------------------------------------------------
create or replace function fn_usuario_atual() returns bigint
language sql stable as $$
  select nullif(current_setting('app.usuario_id', true), '')::bigint
$$;

create or replace function fn_agora() returns timestamptz
language sql stable as $$
  select coalesce(nullif(current_setting('app.agora', true), '')::timestamptz, now())
$$;

-- Impede UPDATE/DELETE em tabelas de histórico
create or replace function fn_bloquear_alteracao() returns trigger
language plpgsql as $$
begin
  if tg_op = 'DELETE' then
    raise exception 'Registros de "%" não podem ser excluídos. Use cancelamento ou estorno.', tg_table_name;
  end if;
  raise exception 'Registros de "%" são imutáveis. Use um lançamento de estorno.', tg_table_name;
end $$;

-- =====================================================================
-- ACESSO
-- =====================================================================
create table usuario (
  id             bigint generated always as identity primary key,
  email          text not null unique check (email = lower(email)),
  nome           text not null,
  perfil         text not null check (perfil in ('admin','atendente','veterinario','financeiro','avaliador')),
  ativo          boolean not null default true,
  criado_em      timestamptz not null default fn_agora(),
  ultimo_acesso  timestamptz
);
comment on table usuario is 'Usuários autorizados. O login Google só é aceito para e-mails ativos desta tabela.';

-- =====================================================================
-- CADASTROS
-- =====================================================================
create table tutor (
  id          bigint generated always as identity primary key,
  nome        text not null,
  cpf         char(11) unique check (cpf ~ '^[0-9]{11}$'),
  telefone    text,
  email       text,
  endereco    text,
  ativo       boolean not null default true,
  criado_em   timestamptz not null default fn_agora(),
  criado_por  bigint not null default fn_usuario_atual() references usuario(id)
);

create table pet (
  id               bigint generated always as identity primary key,
  tutor_id         bigint not null references tutor(id),
  nome             text not null,
  especie          text not null check (especie in ('cao','gato','outro')),
  raca             text,
  porte            text not null check (porte in ('pequeno','medio','grande')),
  sexo             char(1) check (sexo in ('M','F')),
  data_nascimento  date,
  ativo            boolean not null default true,
  criado_em        timestamptz not null default fn_agora(),
  criado_por       bigint not null default fn_usuario_atual() references usuario(id)
);

create table fornecedor (
  id            bigint generated always as identity primary key,
  razao_social  text not null,
  cnpj          char(14) unique check (cnpj ~ '^[0-9]{14}$'),
  telefone      text,
  email         text,
  ativo         boolean not null default true,
  criado_em     timestamptz not null default fn_agora(),
  criado_por    bigint not null default fn_usuario_atual() references usuario(id)
);

create table profissional (
  id          bigint generated always as identity primary key,
  nome        text not null,
  tipo        text not null check (tipo in ('veterinario','tosador')),
  crmv        text,
  usuario_id  bigint unique references usuario(id),
  ativo       boolean not null default true,
  criado_em   timestamptz not null default fn_agora(),
  check (tipo <> 'veterinario' or crmv is not null)
);

create table categoria_produto (
  id    bigint generated always as identity primary key,
  nome  text not null unique
);

create table produto (
  id              bigint generated always as identity primary key,
  sku             text not null unique,
  nome            text not null,
  categoria_id    bigint not null references categoria_produto(id),
  tipo            text not null check (tipo in ('revenda','insumo','medicamento')),
  unidade         text not null check (unidade in ('un','kg','g','ml','l','dose')),
  controla_lote   boolean not null default false,
  preco_venda     numeric(12,2) check (preco_venda >= 0),
  custo_medio     numeric(14,4) not null default 0 check (custo_medio >= 0),
  saldo_atual     numeric(14,3) not null default 0 check (saldo_atual >= 0),
  estoque_minimo  numeric(14,3) not null default 0 check (estoque_minimo >= 0),
  ativo           boolean not null default true,
  criado_em       timestamptz not null default fn_agora(),
  criado_por      bigint not null default fn_usuario_atual() references usuario(id),
  check (tipo = 'insumo' or preco_venda is not null),
  check (tipo <> 'medicamento' or controla_lote)
);
comment on column produto.saldo_atual is 'Mantido por trigger a partir de mov_estoque.';
comment on column produto.custo_medio is 'Custo médio ponderado, recalculado a cada entrada de compra.';

create table lote (
  id          bigint generated always as identity primary key,
  produto_id  bigint not null references produto(id),
  codigo      text not null,
  validade    date not null,
  saldo       numeric(14,3) not null default 0 check (saldo >= 0),
  criado_em   timestamptz not null default fn_agora(),
  unique (produto_id, codigo)
);

create table servico (
  id                 bigint generated always as identity primary key,
  nome               text not null unique,
  tipo               text not null check (tipo in ('consulta','vacina','banho','tosa')),
  duracao_min        integer not null check (duracao_min between 5 and 480),
  exige_veterinario  boolean not null default false,
  ativo              boolean not null default true,
  criado_em          timestamptz not null default fn_agora()
);

create table servico_preco (
  servico_id  bigint not null references servico(id),
  porte       text not null check (porte in ('pequeno','medio','grande')),
  preco       numeric(12,2) not null check (preco >= 0),
  primary key (servico_id, porte)
);
comment on table servico_preco is 'Preço de cada serviço por porte do pet.';

create table servico_insumo (
  servico_id  bigint not null references servico(id),
  produto_id  bigint not null references produto(id),
  quantidade  numeric(14,3) not null check (quantidade > 0),
  primary key (servico_id, produto_id)
);
comment on table servico_insumo is 'Ficha técnica: insumos consumidos do estoque quando o atendimento é concluído.';

-- =====================================================================
-- OPERACIONAL
-- =====================================================================
create table atendimento (
  id               bigint generated always as identity primary key,
  pet_id           bigint not null references pet(id),
  servico_id       bigint not null references servico(id),
  profissional_id  bigint not null references profissional(id),
  inicio_previsto  timestamptz not null,
  fim_previsto     timestamptz not null,
  status           text not null default 'agendado'
                   check (status in ('agendado','em_atendimento','concluido','cancelado','faltou')),
  valor            numeric(12,2) check (valor >= 0),
  peso_kg          numeric(6,2) check (peso_kg > 0),
  observacoes      text,
  iniciado_em      timestamptz,
  concluido_em     timestamptz,
  criado_em        timestamptz not null default fn_agora(),
  criado_por       bigint not null default fn_usuario_atual() references usuario(id),
  check (fim_previsto > inicio_previsto),
  check (status <> 'concluido' or (concluido_em is not null and valor is not null)),
  -- Um profissional não pode ter dois atendimentos ativos no mesmo horário
  constraint atendimento_sem_conflito exclude using gist (
    profissional_id with =,
    tstzrange(inicio_previsto, fim_previsto) with &&
  ) where (status in ('agendado','em_atendimento'))
);

create table atendimento_status_hist (
  id               bigint generated always as identity primary key,
  atendimento_id   bigint not null references atendimento(id),
  status_anterior  text,
  status_novo      text not null,
  usuario_id       bigint references usuario(id),
  registrado_em    timestamptz not null default fn_agora()
);

create table vacinacao (
  id              bigint generated always as identity primary key,
  atendimento_id  bigint not null unique references atendimento(id),
  produto_id      bigint not null references produto(id),
  lote_id         bigint not null references lote(id),
  aplicada_em     timestamptz not null default fn_agora(),
  proxima_dose    date,
  check (proxima_dose is null or proxima_dose > aplicada_em::date)
);

-- =====================================================================
-- VENDAS
-- =====================================================================
create table venda (
  id                   bigint generated always as identity primary key,
  tutor_id             bigint references tutor(id),            -- null = consumidor final
  origem               text not null default 'balcao' check (origem in ('balcao','atendimento')),
  status               text not null default 'orcamento' check (status in ('orcamento','concluida','cancelada')),
  subtotal             numeric(12,2) not null default 0 check (subtotal >= 0),
  desconto             numeric(12,2) not null default 0 check (desconto >= 0),
  total                numeric(12,2) generated always as (subtotal - desconto) stored,
  forma_pagamento      text check (forma_pagamento in ('dinheiro','pix','debito','credito')),
  parcelas             smallint not null default 1 check (parcelas between 1 and 12),
  criado_em            timestamptz not null default fn_agora(),
  criado_por           bigint not null default fn_usuario_atual() references usuario(id),
  concluida_em         timestamptz,
  cancelada_em         timestamptz,
  motivo_cancelamento  text,
  check (desconto <= subtotal),
  check (parcelas = 1 or forma_pagamento = 'credito'),
  check (status <> 'concluida' or (forma_pagamento is not null and concluida_em is not null)),
  check (status <> 'cancelada' or (cancelada_em is not null and motivo_cancelamento is not null)),
  check (origem <> 'atendimento' or tutor_id is not null)
);

create table venda_item (
  id              bigint generated always as identity primary key,
  venda_id        bigint not null references venda(id),
  produto_id      bigint references produto(id),
  lote_id         bigint references lote(id),
  atendimento_id  bigint unique references atendimento(id),   -- um atendimento é cobrado uma única vez
  quantidade      numeric(14,3) not null check (quantidade > 0),
  preco_unitario  numeric(12,2) not null check (preco_unitario >= 0),
  custo_unitario  numeric(14,4),                               -- custo médio no momento da venda (margem no BI)
  total           numeric(12,2) generated always as (round(quantidade * preco_unitario, 2)) stored,
  check (num_nonnulls(produto_id, atendimento_id) = 1),
  check (atendimento_id is null or quantidade = 1),
  check (lote_id is null or produto_id is not null)
);

-- =====================================================================
-- COMPRAS
-- =====================================================================
create table compra (
  id                   bigint generated always as identity primary key,
  fornecedor_id        bigint not null references fornecedor(id),
  status               text not null default 'aberta' check (status in ('aberta','recebida','cancelada')),
  numero_nf            text,
  total                numeric(12,2) not null default 0 check (total >= 0),
  parcelas             smallint not null default 1 check (parcelas between 1 and 12),
  primeiro_vencimento  date,
  criado_em            timestamptz not null default fn_agora(),
  criado_por           bigint not null default fn_usuario_atual() references usuario(id),
  recebida_em          timestamptz,
  cancelada_em         timestamptz,
  motivo_cancelamento  text,
  check (status <> 'recebida' or (recebida_em is not null and primeiro_vencimento is not null)),
  check (status <> 'cancelada' or (cancelada_em is not null and motivo_cancelamento is not null))
);

create table compra_item (
  id              bigint generated always as identity primary key,
  compra_id       bigint not null references compra(id),
  produto_id      bigint not null references produto(id),
  quantidade      numeric(14,3) not null check (quantidade > 0),
  custo_unitario  numeric(14,4) not null check (custo_unitario >= 0),
  lote_codigo     text,
  validade        date,
  total           numeric(12,2) generated always as (round(quantidade * custo_unitario, 2)) stored,
  check ((lote_codigo is null) = (validade is null))
);

-- =====================================================================
-- ESTOQUE
-- =====================================================================
create table mov_estoque (
  id              bigint generated always as identity primary key,
  produto_id      bigint not null references produto(id),
  lote_id         bigint references lote(id),
  tipo            text not null check (tipo in (
                    'entrada_compra','devolucao_compra',
                    'saida_venda','estorno_venda',
                    'consumo_atendimento',
                    'ajuste_entrada','ajuste_saida','perda')),
  sinal           smallint generated always as (
                    case when tipo in ('entrada_compra','estorno_venda','ajuste_entrada') then 1 else -1 end
                  ) stored,
  quantidade      numeric(14,3) not null check (quantidade > 0),
  custo_unitario  numeric(14,4) not null default 0 check (custo_unitario >= 0),
  compra_item_id  bigint references compra_item(id),
  venda_item_id   bigint references venda_item(id),
  atendimento_id  bigint references atendimento(id),
  observacao      text,
  usuario_id      bigint not null default fn_usuario_atual() references usuario(id),
  ocorrido_em     timestamptz not null default fn_agora(),
  -- toda movimentação aponta para a operação que a originou
  check (tipo not in ('entrada_compra','devolucao_compra') or compra_item_id is not null),
  check (tipo not in ('saida_venda','estorno_venda')       or venda_item_id  is not null),
  check (tipo <> 'consumo_atendimento'                     or atendimento_id is not null),
  check (tipo not in ('ajuste_entrada','ajuste_saida','perda') or observacao is not null)
);
comment on table mov_estoque is 'Livro-razão do estoque. O saldo de produto e lote é a soma destas linhas.';

-- =====================================================================
-- FINANCEIRO
-- =====================================================================
create table categoria_financeira (
  id    bigint generated always as identity primary key,
  nome  text not null unique,
  tipo  text not null check (tipo in ('receita','despesa'))
);

create table conta (
  id     bigint generated always as identity primary key,
  nome   text not null unique,
  tipo   text not null check (tipo in ('caixa','banco')),
  ativo  boolean not null default true
);

create table titulo (
  id                   bigint generated always as identity primary key,
  tipo                 text not null check (tipo in ('receber','pagar')),
  categoria_id         bigint not null references categoria_financeira(id),
  descricao            text not null,
  tutor_id             bigint references tutor(id),
  fornecedor_id        bigint references fornecedor(id),
  venda_id             bigint unique references venda(id),
  compra_id            bigint unique references compra(id),
  valor_total          numeric(12,2) not null check (valor_total > 0),
  status               text not null default 'aberto' check (status in ('aberto','quitado','cancelado')),
  emitido_em           timestamptz not null default fn_agora(),
  criado_por           bigint not null default fn_usuario_atual() references usuario(id),
  cancelado_em         timestamptz,
  motivo_cancelamento  text,
  check ((tipo = 'receber' and fornecedor_id is null and compra_id is null)
      or (tipo = 'pagar'   and tutor_id     is null and venda_id  is null))
);
comment on table titulo is 'Conta a pagar ou a receber. Vendas e compras geram títulos automaticamente; despesas avulsas são lançadas direto.';

create table parcela (
  id          bigint generated always as identity primary key,
  titulo_id   bigint not null references titulo(id),
  numero      smallint not null check (numero >= 1),
  valor       numeric(12,2) not null check (valor > 0),
  vencimento  date not null,
  valor_pago  numeric(12,2) not null default 0 check (valor_pago >= 0),
  status      text not null default 'aberta' check (status in ('aberta','paga','cancelada')),
  unique (titulo_id, numero),
  check (valor_pago <= valor)
);
comment on column parcela.valor_pago is 'Mantido por trigger a partir de baixa.';

create table baixa (
  id               bigint generated always as identity primary key,
  parcela_id       bigint not null references parcela(id),
  tipo             text not null default 'baixa' check (tipo in ('baixa','estorno')),
  estorno_de       bigint unique references baixa(id),
  valor            numeric(12,2) not null check (valor > 0),
  juros            numeric(12,2) not null default 0 check (juros >= 0),
  desconto         numeric(12,2) not null default 0 check (desconto >= 0),
  conta_id         bigint not null references conta(id),
  forma_pagamento  text not null check (forma_pagamento in ('dinheiro','pix','debito','credito','boleto','transferencia')),
  pago_em          timestamptz not null default fn_agora(),
  usuario_id       bigint not null default fn_usuario_atual() references usuario(id),
  check ((tipo = 'estorno') = (estorno_de is not null)),
  check (desconto <= valor + juros)
);
comment on table baixa is 'Pagamento ou recebimento de uma parcela. Gera o movimento de caixa correspondente.';

create table movimento_caixa (
  id            bigint generated always as identity primary key,
  conta_id      bigint not null references conta(id),
  tipo          text not null check (tipo in ('entrada','saida')),
  valor         numeric(12,2) not null check (valor > 0),
  categoria_id  bigint not null references categoria_financeira(id),
  baixa_id      bigint unique references baixa(id),
  descricao     text,
  ocorrido_em   timestamptz not null default fn_agora(),
  usuario_id    bigint not null default fn_usuario_atual() references usuario(id)
);
comment on table movimento_caixa is 'Fluxo de caixa realizado, por conta.';

-- =====================================================================
-- TRIGGERS — ESTOQUE
-- =====================================================================

-- Aplica cada movimentação ao saldo do produto/lote e ao custo médio.
create or replace function fn_mov_estoque_aplicar() returns trigger
language plpgsql as $$
declare
  p      produto%rowtype;
  l      lote%rowtype;
  delta  numeric;
begin
  select * into p from produto where id = new.produto_id for update;
  delta := new.sinal * new.quantidade;

  if p.controla_lote and new.lote_id is null then
    raise exception 'O produto "%" exige informar o lote.', p.nome;
  elsif not p.controla_lote and new.lote_id is not null then
    raise exception 'O produto "%" não controla lote.', p.nome;
  end if;

  if new.lote_id is not null then
    select * into l from lote where id = new.lote_id for update;
    if l.produto_id <> new.produto_id then
      raise exception 'O lote % não pertence ao produto "%".', l.codigo, p.nome;
    end if;
    if new.tipo in ('saida_venda','consumo_atendimento') and l.validade < new.ocorrido_em::date then
      raise exception 'Lote % de "%" venceu em %. Registre a perda em vez de usá-lo.',
        l.codigo, p.nome, to_char(l.validade, 'DD/MM/YYYY');
    end if;
    if l.saldo + delta < 0 then
      raise exception 'Saldo insuficiente no lote % de "%": disponível %, solicitado %.',
        l.codigo, p.nome, l.saldo, new.quantidade;
    end if;
    update lote set saldo = saldo + delta where id = l.id;
  end if;

  if p.saldo_atual + delta < 0 then
    raise exception 'Saldo insuficiente de "%": disponível %, solicitado %.',
      p.nome, p.saldo_atual, new.quantidade;
  end if;

  if new.tipo = 'entrada_compra' then
    update produto
       set custo_medio = round((p.saldo_atual * p.custo_medio + new.quantidade * new.custo_unitario)
                               / (p.saldo_atual + new.quantidade), 4),
           saldo_atual = saldo_atual + delta
     where id = p.id;
  else
    update produto set saldo_atual = saldo_atual + delta where id = p.id;
  end if;

  return null;
end $$;

create trigger trg_mov_estoque_aplicar
  after insert on mov_estoque
  for each row execute function fn_mov_estoque_aplicar();

-- Saldo e custo médio só mudam pelas movimentações.
create or replace function fn_proteger_saldo_produto() returns trigger
language plpgsql as $$
begin
  if pg_trigger_depth() = 1
     and (new.saldo_atual is distinct from old.saldo_atual
          or new.custo_medio is distinct from old.custo_medio) then
    raise exception 'Saldo e custo médio só mudam por movimentações de estoque.';
  end if;
  return new;
end $$;

create trigger trg_proteger_saldo_produto
  before update on produto
  for each row execute function fn_proteger_saldo_produto();

create or replace function fn_proteger_saldo_lote() returns trigger
language plpgsql as $$
begin
  if pg_trigger_depth() = 1 and new.saldo is distinct from old.saldo then
    raise exception 'O saldo do lote só muda por movimentações de estoque.';
  end if;
  return new;
end $$;

create trigger trg_proteger_saldo_lote
  before update on lote
  for each row execute function fn_proteger_saldo_lote();

-- Novos produtos e lotes sempre começam com saldo zero.
create or replace function fn_saldo_inicial_zero() returns trigger
language plpgsql as $$
begin
  if tg_table_name = 'produto' then
    new.saldo_atual := 0;
    new.custo_medio := 0;
  else
    new.saldo := 0;
  end if;
  return new;
end $$;

create trigger trg_produto_saldo_zero before insert on produto
  for each row execute function fn_saldo_inicial_zero();
create trigger trg_lote_saldo_zero before insert on lote
  for each row execute function fn_saldo_inicial_zero();

-- =====================================================================
-- TRIGGERS — OPERACIONAL
-- =====================================================================

-- Valida as transições de status e grava o histórico automaticamente.
create or replace function fn_atendimento_status() returns trigger
language plpgsql as $$
begin
  if tg_op = 'INSERT' then
    if new.status <> 'agendado' then
      raise exception 'Todo atendimento começa como "agendado".';
    end if;
    insert into atendimento_status_hist (atendimento_id, status_anterior, status_novo, usuario_id, registrado_em)
    values (new.id, null, new.status, new.criado_por, new.criado_em);
    return new;
  end if;

  if new.status is distinct from old.status then
    if not (   (old.status = 'agendado'       and new.status in ('em_atendimento','cancelado','faltou'))
            or (old.status = 'em_atendimento' and new.status in ('concluido','cancelado'))) then
      raise exception 'Transição de status inválida: % → %.', old.status, new.status;
    end if;
    insert into atendimento_status_hist (atendimento_id, status_anterior, status_novo, usuario_id, registrado_em)
    values (new.id, old.status, new.status, fn_usuario_atual(), fn_agora());
  elsif old.status in ('concluido','cancelado','faltou') then
    raise exception 'Atendimento encerrado (%) não pode ser alterado.', old.status;
  end if;
  return new;
end $$;

create trigger trg_atendimento_status_ins
  after insert on atendimento
  for each row execute function fn_atendimento_status();
create trigger trg_atendimento_status_upd
  before update on atendimento
  for each row execute function fn_atendimento_status();

-- =====================================================================
-- TRIGGERS — VENDAS E COMPRAS
-- =====================================================================

-- Itens só podem mudar enquanto a venda é orçamento; subtotal é recalculado.
create or replace function fn_venda_item_sync() returns trigger
language plpgsql as $$
declare
  v_id     bigint := coalesce(new.venda_id, old.venda_id);
  v_status text;
begin
  select status into v_status from venda where id = v_id for update;
  -- Na conclusão, o serviço grava o custo_unitario de cada item: única alteração permitida.
  if v_status <> 'orcamento'
     and not (tg_op = 'UPDATE'
              and (new.venda_id, new.produto_id, new.lote_id, new.atendimento_id, new.quantidade, new.preco_unitario)
                  is not distinct from
                  (old.venda_id, old.produto_id, old.lote_id, old.atendimento_id, old.quantidade, old.preco_unitario)) then
    raise exception 'A venda % está "%"; seus itens não podem ser alterados.', v_id, v_status;
  end if;
  update venda
     set subtotal = (select coalesce(sum(total), 0) from venda_item where venda_id = v_id)
   where id = v_id;
  return null;
end $$;

create trigger trg_venda_item_sync
  after insert or update or delete on venda_item
  for each row execute function fn_venda_item_sync();

create or replace function fn_venda_status() returns trigger
language plpgsql as $$
begin
  if new.status is distinct from old.status
     and not (   (old.status = 'orcamento' and new.status in ('concluida','cancelada'))
              or (old.status = 'concluida' and new.status = 'cancelada')) then
    raise exception 'Transição de status de venda inválida: % → %.', old.status, new.status;
  end if;
  if old.status = 'concluida' and new.status = 'concluida'
     and (new.desconto, new.forma_pagamento, new.parcelas, new.tutor_id)
         is distinct from (old.desconto, old.forma_pagamento, old.parcelas, old.tutor_id) then
    raise exception 'Venda concluída não pode ser editada; cancele e registre outra.';
  end if;
  if old.status = 'cancelada' and new is distinct from old then
    raise exception 'Venda cancelada não pode ser alterada.';
  end if;
  return new;
end $$;

create trigger trg_venda_status
  before update on venda
  for each row execute function fn_venda_status();

create or replace function fn_compra_item_sync() returns trigger
language plpgsql as $$
declare
  c_id     bigint := coalesce(new.compra_id, old.compra_id);
  c_status text;
begin
  select status into c_status from compra where id = c_id for update;
  if c_status <> 'aberta' then
    raise exception 'A compra % está "%"; seus itens não podem ser alterados.', c_id, c_status;
  end if;
  update compra
     set total = (select coalesce(sum(total), 0) from compra_item where compra_id = c_id)
   where id = c_id;
  return null;
end $$;

create trigger trg_compra_item_sync
  after insert or update or delete on compra_item
  for each row execute function fn_compra_item_sync();

create or replace function fn_compra_status() returns trigger
language plpgsql as $$
begin
  if new.status is distinct from old.status
     and not (   (old.status = 'aberta'   and new.status in ('recebida','cancelada'))
              or (old.status = 'recebida' and new.status = 'cancelada')) then
    raise exception 'Transição de status de compra inválida: % → %.', old.status, new.status;
  end if;
  if old.status = 'cancelada' and new is distinct from old then
    raise exception 'Compra cancelada não pode ser alterada.';
  end if;
  return new;
end $$;

create trigger trg_compra_status
  before update on compra
  for each row execute function fn_compra_status();

-- =====================================================================
-- TRIGGERS — FINANCEIRO
-- =====================================================================

-- Cada baixa atualiza a parcela, o status do título e gera o movimento de caixa.
create or replace function fn_baixa_aplicar() returns trigger
language plpgsql as $$
declare
  par   parcela%rowtype;
  tit   titulo%rowtype;
  orig  baixa%rowtype;
  dir   text;
  sinal int := case when new.tipo = 'baixa' then 1 else -1 end;
begin
  select * into par from parcela where id = new.parcela_id for update;
  select * into tit from titulo  where id = par.titulo_id for update;

  if new.tipo = 'baixa' then
    if par.status <> 'aberta' then
      raise exception 'A parcela %/% está "%".', par.numero, tit.id, par.status;
    end if;
    if par.valor_pago + new.valor > par.valor then
      raise exception 'Valor (%) maior que o saldo da parcela (%).', new.valor, par.valor - par.valor_pago;
    end if;
  else
    select * into orig from baixa where id = new.estorno_de;
    if orig.tipo <> 'baixa' or orig.parcela_id <> new.parcela_id
       or (orig.valor, orig.juros, orig.desconto, orig.conta_id)
          is distinct from (new.valor, new.juros, new.desconto, new.conta_id) then
      raise exception 'O estorno deve repetir exatamente a baixa %.', new.estorno_de;
    end if;
  end if;

  update parcela
     set valor_pago = valor_pago + sinal * new.valor,
         status = case
                    when status = 'cancelada' then 'cancelada'
                    when valor_pago + sinal * new.valor >= valor then 'paga'
                    else 'aberta'
                  end
   where id = par.id;

  update titulo t
     set status = case
                    when t.status = 'cancelado' then 'cancelado'
                    when not exists (select 1 from parcela where titulo_id = t.id and status = 'aberta') then 'quitado'
                    else 'aberto'
                  end
   where t.id = tit.id;

  dir := case
           when (tit.tipo = 'receber') = (new.tipo = 'baixa') then 'entrada'
           else 'saida'
         end;

  insert into movimento_caixa (conta_id, tipo, valor, categoria_id, baixa_id, descricao, ocorrido_em, usuario_id)
  values (new.conta_id, dir, new.valor + new.juros - new.desconto, tit.categoria_id, new.id,
          case new.tipo when 'baixa' then '' else 'Estorno: ' end || tit.descricao || ' — parcela ' || par.numero,
          new.pago_em, new.usuario_id);
  return null;
end $$;

create trigger trg_baixa_aplicar
  after insert on baixa
  for each row execute function fn_baixa_aplicar();

-- Proteção do valor pago e da soma das parcelas
create or replace function fn_proteger_parcela() returns trigger
language plpgsql as $$
begin
  if pg_trigger_depth() = 1 and new.valor_pago is distinct from old.valor_pago then
    raise exception 'O valor pago só muda por baixas.';
  end if;
  if pg_trigger_depth() = 1 and new.status = 'paga' and old.status <> 'paga' then
    raise exception 'Use uma baixa para quitar a parcela.';
  end if;
  if old.status = 'cancelada' and new.status <> 'cancelada' then
    raise exception 'Parcela cancelada não pode ser reaberta.';
  end if;
  if new.status = 'cancelada' and old.status <> 'cancelada' and new.valor_pago > 0 then
    raise exception 'Estorne as baixas antes de cancelar a parcela.';
  end if;
  return new;
end $$;

create trigger trg_proteger_parcela
  before update on parcela
  for each row execute function fn_proteger_parcela();

create or replace function fn_proteger_titulo() returns trigger
language plpgsql as $$
begin
  if pg_trigger_depth() = 1 and new.status = 'quitado' and old.status <> 'quitado' then
    raise exception 'O título é quitado automaticamente quando todas as parcelas são pagas.';
  end if;
  if old.status = 'cancelado' and new.status <> 'cancelado' then
    raise exception 'Título cancelado não pode ser reaberto.';
  end if;
  if new.status = 'cancelado' and old.status <> 'cancelado'
     and (new.cancelado_em is null or new.motivo_cancelamento is null) then
    raise exception 'Informe data e motivo do cancelamento do título.';
  end if;
  return new;
end $$;

create trigger trg_proteger_titulo
  before update on titulo
  for each row execute function fn_proteger_titulo();

-- =====================================================================
-- HISTÓRICO IMUTÁVEL
-- =====================================================================
create trigger trg_imutavel before update or delete on mov_estoque
  for each row execute function fn_bloquear_alteracao();
create trigger trg_imutavel before update or delete on baixa
  for each row execute function fn_bloquear_alteracao();
create trigger trg_imutavel before update or delete on movimento_caixa
  for each row execute function fn_bloquear_alteracao();
create trigger trg_imutavel before update or delete on atendimento_status_hist
  for each row execute function fn_bloquear_alteracao();

-- Operações e títulos nunca são apagados (cancelamento em vez de DELETE)
create trigger trg_sem_delete before delete on venda
  for each row execute function fn_bloquear_alteracao();
create trigger trg_sem_delete before delete on compra
  for each row execute function fn_bloquear_alteracao();
create trigger trg_sem_delete before delete on atendimento
  for each row execute function fn_bloquear_alteracao();
create trigger trg_sem_delete before delete on titulo
  for each row execute function fn_bloquear_alteracao();
create trigger trg_sem_delete before delete on parcela
  for each row execute function fn_bloquear_alteracao();

-- =====================================================================
-- ÍNDICES (consultas operacionais e do BI)
-- =====================================================================
create index on pet (tutor_id);
create index on atendimento (inicio_previsto);
create index on atendimento (pet_id);
create index on atendimento (status);
create index on atendimento_status_hist (atendimento_id);
create index on venda (concluida_em) where status = 'concluida';
create index on venda (tutor_id);
create index on venda_item (venda_id);
create index on venda_item (produto_id);
create index on compra (fornecedor_id);
create index on compra_item (compra_id);
create index on mov_estoque (produto_id, ocorrido_em);
create index on mov_estoque (ocorrido_em);
create index on lote (produto_id, validade);
create index on parcela (vencimento) where status = 'aberta';
create index on parcela (titulo_id);
create index on baixa (parcela_id);
create index on movimento_caixa (ocorrido_em);
create index on movimento_caixa (conta_id, ocorrido_em);

-- =====================================================================
-- VIEWS
-- =====================================================================
create or replace view vw_estoque as
select p.id, p.sku, p.nome, c.nome as categoria, p.tipo, p.unidade,
       p.saldo_atual, p.estoque_minimo,
       p.saldo_atual <= p.estoque_minimo as abaixo_do_minimo,
       p.custo_medio,
       round(p.saldo_atual * p.custo_medio, 2) as valor_em_estoque
  from produto p
  join categoria_produto c on c.id = p.categoria_id
 where p.ativo;

create or replace view vw_lotes_a_vencer as
select l.id, p.nome as produto, l.codigo, l.validade, l.saldo,
       l.validade - current_date as dias_para_vencer
  from lote l
  join produto p on p.id = l.produto_id
 where l.saldo > 0
   and l.validade <= current_date + 30;

create or replace view vw_parcelas_em_aberto as
select par.id, t.tipo, t.descricao, par.numero, par.vencimento,
       par.valor - par.valor_pago as saldo,
       greatest(current_date - par.vencimento, 0) as dias_em_atraso,
       coalesce(tu.nome, f.razao_social) as contraparte
  from parcela par
  join titulo t on t.id = par.titulo_id
  left join tutor tu on tu.id = t.tutor_id
  left join fornecedor f on f.id = t.fornecedor_id
 where par.status = 'aberta';

create or replace view vw_fluxo_caixa_diario as
select (m.ocorrido_em at time zone 'America/Recife')::date as dia,
       c.nome as conta,
       sum(m.valor) filter (where m.tipo = 'entrada') as entradas,
       sum(m.valor) filter (where m.tipo = 'saida')   as saidas,
       sum(case m.tipo when 'entrada' then m.valor else -m.valor end) as saldo_do_dia
  from movimento_caixa m
  join conta c on c.id = m.conta_id
 group by 1, 2;

create or replace view vw_saldo_contas as
select c.id, c.nome, c.tipo,
       coalesce(sum(case m.tipo when 'entrada' then m.valor else -m.valor end), 0) as saldo
  from conta c
  left join movimento_caixa m on m.conta_id = c.id
 group by c.id;

create or replace view vw_vacinas_a_vencer as
select v.id, pe.nome as pet, tu.nome as tutor, tu.telefone,
       pr.nome as vacina, v.proxima_dose
  from vacinacao v
  join atendimento a on a.id = v.atendimento_id
  join pet pe on pe.id = a.pet_id
  join tutor tu on tu.id = pe.tutor_id
  join produto pr on pr.id = v.produto_id
 where v.proxima_dose between current_date and current_date + 30
   and not exists (                     -- ignora se já houve dose posterior da mesma vacina
     select 1 from vacinacao v2
       join atendimento a2 on a2.id = v2.atendimento_id
      where a2.pet_id = a.pet_id and v2.produto_id = v.produto_id
        and v2.aplicada_em > v.aplicada_em);
