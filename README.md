# Patas & Cia — ERP de clínica veterinária e pet shop

Projeto da disciplina **Sistemas de Informação e Tecnologias** (UFAPE, 2026.2).
ERP em escala reduzida com módulos integrados — atendimentos, vendas, compras, estoque e financeiro — cujos dados alimentam o dashboard de BI da 2ª VA.

**Stack:** Python + Streamlit · PostgreSQL no Supabase · login Google (OIDC) · Streamlit Community Cloud.

## Como os módulos se integram

| Operação | Efeitos gravados na mesma transação |
| --- | --- |
| Receber compra | estoque (entrada + custo médio + lotes) → conta a pagar parcelada |
| Concluir venda de balcão | estoque (saída) → conta a receber → caixa/banco, se à vista |
| Concluir atendimento | consumo dos insumos da ficha técnica → vacina registrada → cobrança em Vendas |
| Baixar parcela | parcela e título atualizados → movimento no fluxo de caixa |
| Cancelar venda | estorno do estoque → estorno dos recebimentos → título cancelado |

Nada é apagado: cadastros são inativados e operações são canceladas ou estornadas. Estoque e caixa são livros-razão imutáveis.

## Estrutura

```
app.py                  login, perfil e menu por perfil (st.navigation)
telas/                  INTERFACE: uma tela por módulo
services/               REGRAS DE NEGÓCIO: validação, perfil e chamada das operações
repositories/           DADOS: consultas e gravações SQL
core/                   conexão/transação (db.py), login (auth.py), config e formatação
db/migrations/          001 schema · 002 operações integradas · 003 segurança
db/seed/                dados básicos (categorias, contas, catálogo, equipe, fornecedores)
db/tests/               testes dos fluxos direto no banco (48 verificações)
scripts/gerar_operacoes.py   gerador de histórico (usa as mesmas regras das telas)
tests/                  testes das telas (pytest + streamlit AppTest)
```

## Publicação — passo a passo

### 1. Banco no Supabase
1. Crie um projeto em [supabase.com](https://supabase.com). Região sugerida: **East US (North Virginia)**, perto dos servidores do Streamlit Cloud (as telas ficam mais rápidas).
2. Em **SQL Editor**, rode, nesta ordem, o conteúdo de:
   `db/migrations/001_schema.sql` → `002_operacoes.sql` → `003_seguranca.sql` → `db/seed/001_dados_basicos.sql`.
3. Em **Connect → Session pooler**, copie a URI (porta 5432) e troque `[YOUR-PASSWORD]` pela senha do banco.

> O plano grátis pausa o projeto após ~7 dias sem acesso. Abra o sistema a cada poucos dias até sair a nota.

### 2. Login Google
1. Em [console.cloud.google.com](https://console.cloud.google.com), crie um projeto.
2. **APIs e serviços → Tela de consentimento OAuth**: tipo *Externo*, preencha nome e e-mail. Depois clique em **Publicar app** (em modo *Teste*, só os e-mails listados como testadores conseguem entrar — o professor ficaria de fora).
3. **Credenciais → Criar credenciais → ID do cliente OAuth → Aplicativo da Web**. Em *URIs de redirecionamento autorizados*, adicione:
   - `https://SEU-APP.streamlit.app/oauth2callback`
   - `http://localhost:8501/oauth2callback` (para rodar local)
4. Copie o *ID do cliente* e a *chave secreta*.

### 3. Streamlit Community Cloud
1. Em [share.streamlit.io](https://share.streamlit.io): **Create app → Deploy a public app from GitHub**.
2. Repositório `Joneilson/clin-patas-cia`, branch `main`, arquivo `app.py`. Em *App URL*, escolha o endereço (ex.: `patas-cia`).
3. Em **Advanced settings → Secrets**, cole o conteúdo de `.streamlit/secrets.toml.example` preenchido (URI do banco, seu e-mail em `admins`, dados do Google, `redirect_uri` com o endereço escolhido e um `cookie_secret` aleatório).
4. **Deploy**.

### 4. Primeiro acesso
1. Entre com a conta Google listada em `admins`: ela vira administradora.
2. Em **Administração → Gerar histórico**, gere as operações desde 01/06/2026 (alimenta o BI da 2ª VA). Leva alguns minutos; mantenha a aba aberta.
3. Com `auto_cadastro = true`, qualquer conta Google nova (como a do professor) entra com perfil **Avaliador**, que opera todos os módulos. Em **Usuários** você troca o perfil ou desativa o acesso.

## Rodar localmente

```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # preencha
streamlit run app.py
```
Para testar sem Google, descomente a seção `[dev]` do `secrets.toml` (nunca no Cloud).

Testes (banco local de teste com as migrations, o seed e o histórico gerado):
```bash
DB_URL=postgresql://postgres@localhost:5432/erp ./db/rodar_local.sh   # regras do banco
python -m pytest tests/ -q                                            # telas
```

Todos os dados são fictícios.
