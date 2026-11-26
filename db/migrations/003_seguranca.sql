-- =====================================================================
-- Patas & Cia ERP — Segurança no Supabase
-- A aplicação conecta com o usuário dono das tabelas (postgres), que não
-- é afetado por RLS. Ativar RLS sem políticas bloqueia a API pública do
-- Supabase (papéis anon/authenticated), que este sistema não usa.
-- =====================================================================
do $$
declare t record;
begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('alter table public.%I enable row level security', t.tablename);
  end loop;
end $$;

-- Views respeitam as permissões de quem consulta
alter view vw_estoque            set (security_invoker = true);
alter view vw_lotes_a_vencer     set (security_invoker = true);
alter view vw_parcelas_em_aberto set (security_invoker = true);
alter view vw_fluxo_caixa_diario set (security_invoker = true);
alter view vw_saldo_contas       set (security_invoker = true);
alter view vw_vacinas_a_vencer   set (security_invoker = true);

-- Funções de operação não ficam expostas pela API pública
do $$
declare f record;
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    for f in select p.oid::regprocedure as sig from pg_proc p
               join pg_namespace n on n.oid = p.pronamespace
              where n.nspname = 'public' and (p.proname like 'op\_%' or p.proname like 'fn\_%') loop
      execute format('revoke execute on function %s from public, anon, authenticated', f.sig);
    end loop;
  end if;
end $$;
