-- =====================================================================
-- Testes dos fluxos integrados — rodar num banco de TESTE com as
-- migrations + seed. Tudo roda numa transação e é desfeito no final.
-- Uso: psql -v ON_ERROR_STOP=1 -f db/tests/test_fluxos.sql
-- =====================================================================
begin;
insert into usuario (email, nome, perfil) values ('teste@patas.local', 'Teste', 'admin');
select set_config('app.usuario_id', (select id::text from usuario where email = 'teste@patas.local'), true);

create or replace function pg_temp.deve_falhar(cmd text, esperado text) returns void
language plpgsql as $$
begin
  begin
    execute cmd;
  exception when others then
    if sqlerrm not ilike '%' || esperado || '%' then
      raise exception 'Falhou com mensagem inesperada: % (esperado: %)', sqlerrm, esperado;
    end if;
    raise notice 'OK (bloqueado): %', sqlerrm;
    return;
  end;
  raise exception 'Deveria ter falhado: %', cmd;
end $$;

create or replace function pg_temp.confere(cond boolean, msg text) returns void
language plpgsql as $$
begin
  if not coalesce(cond, false) then raise exception 'FALHOU: %', msg; end if;
  raise notice 'OK: %', msg;
end $$;

create or replace function pg_temp.pid(p_sku text) returns bigint
language sql as $$ select id from produto where sku = p_sku $$;

insert into tutor (nome, cpf, telefone) values ('Maria Silva', '12345678901', '87999990000');
insert into pet (tutor_id, nome, especie, raca, porte, sexo)
  select id, 'Thor', 'cao', 'SRD', 'medio', 'M' from tutor where cpf = '12345678901';

-- =====================================================================
-- FLUXO 1 — COMPRA → ESTOQUE → CONTAS A PAGAR
-- =====================================================================
select op_criar_compra((select min(id) from fornecedor), 2, jsonb_build_array(
  jsonb_build_object('produto_id', pg_temp.pid('RAC-AD-15'),   'quantidade', 10,   'custo_unitario', 120),
  jsonb_build_object('produto_id', pg_temp.pid('VAC-V10'),     'quantidade', 20,   'custo_unitario', 35,
                     'lote_codigo', 'V10-2611', 'validade', '2027-06-30'),
  jsonb_build_object('produto_id', pg_temp.pid('INS-SER'),     'quantidade', 100,  'custo_unitario', 0.5),
  jsonb_build_object('produto_id', pg_temp.pid('INS-LUVA'),    'quantidade', 100,  'custo_unitario', 0.8),
  jsonb_build_object('produto_id', pg_temp.pid('INS-SHA-PRO'), 'quantidade', 5000, 'custo_unitario', 0.04),
  jsonb_build_object('produto_id', pg_temp.pid('INS-COND'),    'quantidade', 3000, 'custo_unitario', 0.05)));
select pg_temp.confere((select total from compra order by id desc limit 1) = 2380.00, 'total da compra recalculado pelos itens');

select op_receber_compra((select max(id) from compra), '4521', current_date + 30);
select pg_temp.confere((select saldo_atual from produto where sku = 'RAC-AD-15') = 10, 'estoque de ração subiu para 10');
select pg_temp.confere((select custo_medio from produto where sku = 'RAC-AD-15') = 120, 'custo médio = 120');
select pg_temp.confere((select saldo from lote where codigo = 'V10-2611') = 20, 'lote de vacina criado com 20 doses');
select pg_temp.confere((select count(*) from parcela p join titulo t on t.id = p.titulo_id where t.compra_id = (select max(id) from compra)) = 2, 'compra gerou 2 parcelas a pagar');
select pg_temp.confere((select sum(valor) from parcela p join titulo t on t.id = p.titulo_id where t.tipo = 'pagar') = 2380.00, 'contas a pagar = total da compra');

select op_receber_compra(op_criar_compra((select min(id) from fornecedor), 1,
  jsonb_build_array(jsonb_build_object('produto_id', pg_temp.pid('RAC-AD-15'), 'quantidade', 10, 'custo_unitario', 130))),
  null, current_date + 30);
select pg_temp.confere((select custo_medio from produto where sku = 'RAC-AD-15') = 125, 'custo médio ponderado = (10×120 + 10×130) / 20 = 125');

-- Pagamento de uma parcela da compra
select op_baixar_parcela((select min(p.id) from parcela p join titulo t on t.id = p.titulo_id where t.tipo = 'pagar'),
                         1190.00, (select id from conta where tipo = 'banco'), 'boleto');
select pg_temp.confere((select saldo from vw_saldo_contas where tipo = 'banco') = -1190.00, 'pagamento saiu da conta bancária');

-- =====================================================================
-- FLUXO 2 — VENDA DE BALCÃO → ESTOQUE → CONTAS A RECEBER → CAIXA
-- =====================================================================
select op_criar_venda((select id from tutor), jsonb_build_array(
  jsonb_build_object('produto_id', pg_temp.pid('RAC-AD-15'), 'quantidade', 2)));
select pg_temp.confere((select subtotal from venda order by id desc limit 1) = 379.80, 'subtotal = 2 × 189,90 (preço do cadastro)');
select op_concluir_venda((select max(id) from venda), 'pix', 1, 9.80);
select pg_temp.confere((select saldo_atual from produto where sku = 'RAC-AD-15') = 18, 'venda baixou o estoque para 18');
select pg_temp.confere((select custo_unitario from venda_item order by id desc limit 1) = 125, 'custo médio congelado no item');
select pg_temp.confere((select status from titulo order by id desc limit 1) = 'quitado', 'venda no PIX já entra quitada');
select pg_temp.confere((select saldo from vw_saldo_contas where tipo = 'banco') = -820.00, 'R$ 370 entraram na conta bancária');

select op_cancelar_venda((select max(id) from venda), 'Cliente desistiu');
select pg_temp.confere((select saldo_atual from produto where sku = 'RAC-AD-15') = 20, 'cancelamento devolveu o estoque');
select pg_temp.confere((select saldo from vw_saldo_contas where tipo = 'banco') = -1190.00, 'cancelamento estornou o recebimento');
select pg_temp.confere((select status from titulo order by id desc limit 1) = 'cancelado', 'título da venda cancelado');

-- Venda parcelada no crédito
select op_concluir_venda(op_criar_venda(null, jsonb_build_array(
  jsonb_build_object('produto_id', pg_temp.pid('RAC-AD-15'), 'quantidade', 1))), 'credito', 3);
select pg_temp.confere((select string_agg(valor::text, ',' order by numero) from parcela where titulo_id = (select max(id) from titulo)) = '63.30,63.30,63.30', '189,90 em 3× de 63,30');

-- =====================================================================
-- FLUXO 3 — ATENDIMENTO → CONSUMO DE INSUMOS → COBRANÇA → FINANCEIRO
-- =====================================================================
select op_agendar_atendimento((select id from pet), (select id from servico where nome = 'Vacina V10'),
                              (select id from profissional where nome = 'Dra. Ana Lima'), '2026-11-10 09:00-03');
select pg_temp.deve_falhar($q$ select op_agendar_atendimento((select id from pet), (select id from servico where nome = 'Consulta clínica'),
  (select id from profissional where nome = 'Dra. Ana Lima'), '2026-11-10 09:10-03') $q$, 'já tem atendimento nesse horário');
select pg_temp.deve_falhar($q$ select op_agendar_atendimento((select id from pet), (select id from servico where nome = 'Consulta clínica'),
  (select id from profissional where nome = 'Bruna Alves'), '2026-11-11 09:00-03') $q$, 'só pode ser feito por veterinário');
select pg_temp.deve_falhar($q$ select op_concluir_atendimento((select max(id) from atendimento)) $q$, 'atendimento em andamento');

select op_iniciar_atendimento((select max(id) from atendimento));
select op_concluir_atendimento((select max(id) from atendimento), 18.4, 'Animal saudável');
select pg_temp.confere((select valor from atendimento order by id desc limit 1) = 90, 'valor vindo da tabela de preços');
select pg_temp.confere((select saldo from lote where codigo = 'V10-2611') = 19, 'vacina consumiu 1 dose do lote');
select pg_temp.confere((select saldo_atual from produto where sku = 'INS-SER') = 99, 'vacina consumiu 1 seringa');
select pg_temp.confere((select count(*) from vacinacao) = 1, 'vacinação registrada com o lote');
select pg_temp.confere((select count(*) from atendimento_status_hist where atendimento_id = (select max(id) from atendimento)) = 3, 'histórico: agendado → em atendimento → concluído');
select pg_temp.confere((select status from venda order by id desc limit 1) = 'orcamento', 'cobrança gerada como venda em aberto');

select op_concluir_venda((select max(id) from venda), 'dinheiro');
select pg_temp.confere((select saldo from vw_saldo_contas where tipo = 'caixa') = 90, 'R$ 90 entraram no caixa da loja');
select pg_temp.confere((select custo_unitario from venda_item order by id desc limit 1) = 36.30, 'custo do serviço = insumos consumidos (35 + 0,50 + 0,80)');

-- Banho: grande consumo de insumos
select op_agendar_atendimento((select id from pet), (select id from servico where nome = 'Banho'),
                              (select id from profissional where nome = 'Bruna Alves'), '2026-11-10 10:00-03');
select op_iniciar_atendimento((select max(id) from atendimento));
select op_concluir_atendimento((select max(id) from atendimento));
select pg_temp.confere((select valor from atendimento order by id desc limit 1) = 65, 'banho porte médio = R$ 65');
select pg_temp.confere((select saldo_atual from produto where sku = 'INS-SHA-PRO') = 4940, 'banho consumiu 60 ml de shampoo');

-- Falta não consome nada
select op_agendar_atendimento((select id from pet), (select id from servico where nome = 'Banho'),
                              (select id from profissional where nome = 'Bruna Alves'), '2026-11-12 10:00-03');
select op_cancelar_atendimento((select max(id) from atendimento), true, 'Não compareceu');
select pg_temp.confere((select saldo_atual from produto where sku = 'INS-SHA-PRO') = 4940, 'falta não consumiu insumos');

-- =====================================================================
-- FINANCEIRO — despesa, estorno
-- =====================================================================
select op_lancar_despesa((select id from categoria_financeira where nome = 'Aluguel'), 'Aluguel novembro', 2500, current_date, 1);
select op_baixar_parcela((select max(id) from parcela), 2500, (select id from conta where tipo = 'banco'), 'transferencia');
select pg_temp.confere((select status from titulo order by id desc limit 1) = 'quitado', 'aluguel pago');
select op_estornar_baixa((select max(id) from baixa where tipo = 'baixa'));
select pg_temp.confere((select status from titulo order by id desc limit 1) = 'aberto', 'estorno reabriu o título');
select pg_temp.confere((select status from parcela order by id desc limit 1) = 'aberta', 'estorno reabriu a parcela');

-- =====================================================================
-- REGRAS QUE O BANCO DEVE BLOQUEAR
-- =====================================================================
select pg_temp.deve_falhar($q$ select op_concluir_venda(op_criar_venda(null, jsonb_build_array(
  jsonb_build_object('produto_id', pg_temp.pid('RAC-GAT-10'), 'quantidade', 1))), 'pix') $q$, 'Saldo insuficiente');
select pg_temp.deve_falhar($q$ select op_criar_venda(null, jsonb_build_array(
  jsonb_build_object('produto_id', pg_temp.pid('INS-SER'), 'quantidade', 1))) $q$, 'Insumos internos');
select pg_temp.deve_falhar($q$ select op_concluir_venda(op_criar_venda(null, jsonb_build_array(
  jsonb_build_object('produto_id', pg_temp.pid('RAC-AD-15'), 'quantidade', 1))), 'pix', 3) $q$, 'só no cartão de crédito');
select pg_temp.deve_falhar($q$ update produto set saldo_atual = 500 where sku = 'RAC-AD-15' $q$, 'só mudam por movimentações');
select pg_temp.deve_falhar($q$ update mov_estoque set quantidade = 1 $q$, 'imutáveis');
select pg_temp.deve_falhar($q$ delete from movimento_caixa $q$, 'não podem ser excluídos');
select pg_temp.deve_falhar($q$ delete from venda $q$, 'não podem ser excluídos');
select pg_temp.deve_falhar($q$ update atendimento set status = 'agendado' where id = (select max(id) from atendimento) $q$, 'Transição de status inválida');
select pg_temp.deve_falhar($q$ insert into venda_item (venda_id, produto_id, quantidade, preco_unitario)
  select (select min(id) from venda where status = 'concluida'), pg_temp.pid('PET-BIF'), 1, 10 $q$, 'não podem ser alterados');
select pg_temp.deve_falhar($q$ select op_ajustar_estoque(pg_temp.pid('VAC-V10'), 'perda', 1, 'quebra') $q$, 'exige informar o lote');
select pg_temp.deve_falhar($q$ update parcela set status = 'paga' where id = (select max(id) from parcela) $q$, 'Use uma baixa');
select pg_temp.deve_falhar($q$ select op_baixar_parcela((select max(id) from parcela), 9999, 1, 'pix') $q$, 'maior que o saldo');
select pg_temp.deve_falhar($q$ select op_cancelar_venda((select max(id) from venda where status = 'concluida'), '') $q$, 'Informe o motivo');

-- Lote vencido não pode ser aplicado
insert into lote (produto_id, codigo, validade) values (pg_temp.pid('VAC-RAIVA'), 'VENCIDO', current_date - 1);
select op_ajustar_estoque(pg_temp.pid('VAC-RAIVA'), 'ajuste_entrada', 2, 'inventário', (select id from lote where codigo = 'VENCIDO'));
select op_agendar_atendimento((select id from pet), (select id from servico where nome = 'Vacina antirrábica'),
                              (select id from profissional where nome = 'Dr. Rafael Torres'), '2026-11-13 09:00-03');
select op_iniciar_atendimento((select max(id) from atendimento));
select pg_temp.deve_falhar($q$ select op_concluir_atendimento((select max(id) from atendimento)) $q$, 'Nenhum lote válido');
select pg_temp.confere((select count(*) from vw_lotes_a_vencer where codigo = 'VENCIDO') = 1, 'lote vencido aparece no alerta');

select 'TODOS OS TESTES PASSARAM' as resultado;
rollback;
