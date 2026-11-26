-- =====================================================================
-- Patas & Cia ERP — dados básicos (rodar uma vez, depois das migrations)
-- Só cadastros: nenhuma operação (compra, venda, atendimento) é criada
-- aqui. As operações nascem no próprio sistema.
--
-- Os administradores reais NÃO são criados aqui: os e-mails listados em
-- [app] admins, nos Secrets do Streamlit, viram administradores no
-- primeiro login.
-- =====================================================================
begin;

-- Usuário técnico, autor dos cadastros iniciais (não consegue fazer login)
insert into usuario (email, nome, perfil, ativo)
values ('sistema@patas.local', 'Carga inicial', 'admin', false);
select set_config('app.usuario_id', (select id::text from usuario where email = 'sistema@patas.local'), true);

insert into categoria_produto (nome) values
  ('Ração'), ('Petiscos'), ('Acessórios'), ('Higiene e beleza'),
  ('Medicamentos'), ('Vacinas'), ('Insumos clínicos'), ('Insumos de estética');

insert into categoria_financeira (nome, tipo) values
  ('Vendas e serviços',        'receita'),
  ('Outras receitas',          'receita'),
  ('Compra de mercadorias',    'despesa'),
  ('Aluguel',                  'despesa'),
  ('Salários e encargos',      'despesa'),
  ('Energia, água e internet', 'despesa'),
  ('Impostos e taxas',         'despesa'),
  ('Manutenção',               'despesa'),
  ('Outras despesas',          'despesa');

insert into conta (nome, tipo) values
  ('Caixa da loja', 'caixa'),
  ('Conta bancária', 'banco');

-- ---------------------------------------------------------------------
-- Serviços e preços por porte
-- ---------------------------------------------------------------------
insert into servico (nome, tipo, duracao_min, exige_veterinario) values
  ('Consulta clínica',   'consulta', 30, true),
  ('Vacina V10',         'vacina',   15, true),
  ('Vacina antirrábica', 'vacina',   15, true),
  ('Banho',              'banho',    60, false),
  ('Tosa higiênica',     'tosa',     45, false),
  ('Tosa completa',      'tosa',     90, false);

insert into servico_preco (servico_id, porte, preco)
select s.id, p.porte, p.preco
  from servico s
  join (values
    ('Consulta clínica',   'pequeno', 120.00), ('Consulta clínica',   'medio', 120.00), ('Consulta clínica',   'grande', 120.00),
    ('Vacina V10',         'pequeno',  90.00), ('Vacina V10',         'medio',  90.00), ('Vacina V10',         'grande',  90.00),
    ('Vacina antirrábica', 'pequeno',  70.00), ('Vacina antirrábica', 'medio',  70.00), ('Vacina antirrábica', 'grande',  70.00),
    ('Banho',              'pequeno',  50.00), ('Banho',              'medio',  65.00), ('Banho',              'grande',  85.00),
    ('Tosa higiênica',     'pequeno',  40.00), ('Tosa higiênica',     'medio',  50.00), ('Tosa higiênica',     'grande',  60.00),
    ('Tosa completa',      'pequeno',  70.00), ('Tosa completa',      'medio',  90.00), ('Tosa completa',      'grande', 120.00)
  ) as p(servico, porte, preco) on p.servico = s.nome;

-- ---------------------------------------------------------------------
-- Produtos (saldo sempre começa em zero: o estoque nasce das compras)
-- ---------------------------------------------------------------------
insert into produto (sku, nome, categoria_id, tipo, unidade, controla_lote, preco_venda, estoque_minimo)
select x.sku, x.nome, c.id, x.tipo, x.unidade, x.lote, x.preco, x.minimo
  from (values
    ('RAC-AD-15',   'Ração cães adultos 15 kg',        'Ração',               'revenda',     'un',   false, 189.90,   5),
    ('RAC-FIL-3',   'Ração gatos filhotes 3 kg',       'Ração',               'revenda',     'un',   false,  79.90,   5),
    ('RAC-GAT-10',  'Ração gatos adultos 10 kg',       'Ração',               'revenda',     'un',   false, 159.90,   4),
    ('PET-BIF',     'Petisco bifinho 65 g',            'Petiscos',            'revenda',     'un',   false,  12.90,  10),
    ('PET-OSSO',    'Osso mastigável',                 'Petiscos',            'revenda',     'un',   false,  18.90,  10),
    ('ACE-COL-M',   'Coleira ajustável M',             'Acessórios',          'revenda',     'un',   false,  34.90,   3),
    ('ACE-BRIN',    'Brinquedo bola com corda',        'Acessórios',          'revenda',     'un',   false,  24.90,   3),
    ('HIG-SHA-500', 'Shampoo neutro 500 ml',           'Higiene e beleza',    'revenda',     'un',   false,  29.90,   4),
    ('HIG-AREIA',   'Areia higiênica 4 kg',            'Higiene e beleza',    'revenda',     'un',   false,  27.90,   6),
    ('MED-VERM',    'Vermífugo comprimido',            'Medicamentos',        'medicamento', 'un',   true,   24.90,  10),
    ('MED-ANTIP',   'Antipulgas pipeta',               'Medicamentos',        'medicamento', 'un',   true,   49.90,   8),
    ('VAC-V10',     'Vacina V10 (dose)',               'Vacinas',             'medicamento', 'dose', true,   90.00,  10),
    ('VAC-RAIVA',   'Vacina antirrábica (dose)',       'Vacinas',             'medicamento', 'dose', true,   70.00,  10),
    ('INS-SER',     'Seringa descartável 3 ml',        'Insumos clínicos',    'insumo',      'un',   false,   null,  50),
    ('INS-LUVA',    'Luva de procedimento (par)',      'Insumos clínicos',    'insumo',      'un',   false,   null,  50),
    ('INS-SHA-PRO', 'Shampoo profissional (ml)',       'Insumos de estética', 'insumo',      'ml',   false,   null, 2000),
    ('INS-COND',    'Condicionador profissional (ml)', 'Insumos de estética', 'insumo',      'ml',   false,   null, 1000)
  ) as x(sku, nome, categoria, tipo, unidade, lote, preco, minimo)
  join categoria_produto c on c.nome = x.categoria;

-- Ficha técnica: o que cada serviço consome do estoque
insert into servico_insumo (servico_id, produto_id, quantidade)
select s.id, p.id, x.qtd
  from (values
    ('Consulta clínica',   'INS-LUVA',    1),
    ('Vacina V10',         'VAC-V10',     1),
    ('Vacina V10',         'INS-SER',     1),
    ('Vacina V10',         'INS-LUVA',    1),
    ('Vacina antirrábica', 'VAC-RAIVA',   1),
    ('Vacina antirrábica', 'INS-SER',     1),
    ('Vacina antirrábica', 'INS-LUVA',    1),
    ('Banho',              'INS-SHA-PRO', 60),
    ('Banho',              'INS-COND',    30),
    ('Tosa higiênica',     'INS-SHA-PRO', 20),
    ('Tosa completa',      'INS-SHA-PRO', 40),
    ('Tosa completa',      'INS-COND',    20)
  ) as x(servico, sku, qtd)
  join servico s on s.nome = x.servico
  join produto p on p.sku = x.sku;

-- ---------------------------------------------------------------------
-- Equipe e fornecedores (fictícios)
-- ---------------------------------------------------------------------
insert into profissional (nome, tipo, crmv) values
  ('Dra. Ana Lima',     'veterinario', 'CRMV-PE 04512'),
  ('Dr. Rafael Torres', 'veterinario', 'CRMV-PE 05873'),
  ('Bruna Alves',       'tosador',     null),
  ('Diego Santos',      'tosador',     null);

insert into fornecedor (razao_social, cnpj, telefone, email) values
  ('Distribuidora Pet Nordeste Ltda', '11222333000144', '(81) 3333-1000', 'vendas@petnordeste.exemplo'),
  ('VetFarma Agreste Ltda',           '22333444000155', '(87) 3761-2000', 'pedidos@vetfarma.exemplo'),
  ('Higiene Animal Suprimentos ME',   '33444555000166', '(81) 3222-3000', 'contato@higieneanimal.exemplo');

commit;
