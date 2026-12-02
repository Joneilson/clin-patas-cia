"""Gerador de histórico de operações para o BI (2ª VA).

Simula o dia a dia da clínica num período passado chamando AS MESMAS
funções de negócio usadas pelas telas (services/ → funções op_* do banco),
com o relógio da transação ajustado para a data simulada (app.agora).
Assim todo dado nasce das regras do sistema: estoque, custo médio,
contas a pagar/receber e caixa são consequência das operações, e nada é
inserido direto nas tabelas.

Uso pela tela Administração, ou pela linha de comando:
    DATABASE_URL=postgresql://... python -m scripts.gerar_operacoes \
        --inicio 2026-06-01 --fim 2026-11-25 --admin seu-email@gmail.com
"""
from __future__ import annotations

import argparse
import random
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

import psycopg

from core import db
from core.db import ErroNegocio
from services import atendimentos, cadastros, compras, estoque, financeiro, vendas

TZ = ZoneInfo("America/Recife")
TRAVA_GERADOR = 7_202_612  # chave do advisory lock do Postgres

# ---------------------------------------------------------------------------
# Dados fictícios
# ---------------------------------------------------------------------------
NOMES = ["Ana", "Bruno", "Carla", "Daniel", "Eduarda", "Felipe", "Gabriela", "Henrique", "Isabela", "João",
         "Larissa", "Lucas", "Mariana", "Mateus", "Natália", "Otávio", "Paula", "Rafael", "Sabrina", "Thiago",
         "Vanessa", "Vinícius", "Amanda", "Caio", "Débora", "Fábio", "Helena", "Igor", "Juliana", "Leonardo",
         "Mirela", "Nicolas", "Patrícia", "Renato", "Sofia", "Túlio", "Bianca", "César", "Flávia", "Gustavo"]
SOBRENOMES = ["Silva", "Santos", "Oliveira", "Souza", "Lima", "Pereira", "Costa", "Rodrigues", "Almeida",
              "Nascimento", "Carvalho", "Araújo", "Ribeiro", "Barbosa", "Cavalcanti", "Albuquerque", "Moura",
              "Teixeira", "Freitas", "Monteiro", "Barros", "Lopes", "Correia", "Vasconcelos"]
BAIRROS = ["Heliópolis", "Boa Vista", "Santo Antônio", "Magano", "Severiano Moraes Filho", "Aloísio Pinto",
           "Francisco Figueira", "José Maria Dourado", "Novo Heliópolis", "Indiano"]
PETS_NOMES = ["Thor", "Luna", "Mel", "Bob", "Nina", "Max", "Belinha", "Toby", "Pipoca", "Fred", "Lola", "Simba",
              "Amora", "Bidu", "Frida", "Zeus", "Chico", "Mia", "Pandora", "Rex", "Paçoca", "Jade", "Theo", "Lili",
              "Bento", "Maya", "Pingo", "Cacau", "Pretinha", "Billy", "Tequila", "Juca", "Kiara", "Floquinho"]
RACAS = {"cao": ["SRD", "Shih Tzu", "Poodle", "Yorkshire", "Labrador", "Golden Retriever", "Pinscher",
                 "Lhasa Apso", "Spitz Alemão", "Pastor Alemão", "Bulldog Francês", "Border Collie"],
         "gato": ["SRD", "Siamês", "Persa", "Maine Coon", "Angorá"],
         "outro": ["Coelho", "Calopsita", "Hamster"]}
PORTE_POR_RACA = {"Shih Tzu": "pequeno", "Poodle": "pequeno", "Yorkshire": "pequeno", "Pinscher": "pequeno",
                  "Lhasa Apso": "pequeno", "Spitz Alemão": "pequeno", "Bulldog Francês": "medio",
                  "Border Collie": "medio", "Labrador": "grande", "Golden Retriever": "grande",
                  "Pastor Alemão": "grande"}

# Custo de reposição de cada produto (R$ por unidade de estoque)
CUSTO_BASE = {"RAC-AD-15": 118.0, "RAC-FIL-3": 46.0, "RAC-GAT-10": 98.0, "PET-BIF": 6.5, "PET-OSSO": 9.8,
              "ACE-COL-M": 15.0, "ACE-BRIN": 10.5, "HIG-SHA-500": 13.9, "HIG-AREIA": 14.2, "MED-VERM": 11.0,
              "MED-ANTIP": 26.0, "VAC-V10": 34.0, "VAC-RAIVA": 22.0, "INS-SER": 0.45, "INS-LUVA": 0.75,
              "INS-SHA-PRO": 0.035, "INS-COND": 0.045}
VALIDADE_DIAS = {"MED-VERM": 300, "MED-ANTIP": 150, "VAC-V10": 365, "VAC-RAIVA": 365}
FORNECEDOR_POR_CATEGORIA = {
    "Ração": 0, "Petiscos": 0, "Acessórios": 0,
    "Medicamentos": 1, "Vacinas": 1, "Insumos clínicos": 1,
    "Higiene e beleza": 2, "Insumos de estética": 2,
}
# Peso de venda de cada produto no balcão
POPULARIDADE = {"RAC-AD-15": 9, "RAC-FIL-3": 5, "RAC-GAT-10": 6, "PET-BIF": 10, "PET-OSSO": 6, "ACE-COL-M": 3,
                "ACE-BRIN": 4, "HIG-SHA-500": 4, "HIG-AREIA": 7, "MED-VERM": 5, "MED-ANTIP": 5}
SERVICOS_PESO = {"Banho": 34, "Consulta clínica": 24, "Tosa higiênica": 11, "Tosa completa": 10,
                 "Vacina V10": 11, "Vacina antirrábica": 10}
FORMAS_PESO = {"pix": 40, "credito": 25, "debito": 21, "dinheiro": 14}

EQUIPE_SIMULADA = [
    ("carla.souza@patas.exemplo", "Carla Souza", "atendente", None),
    ("joao.melo@patas.exemplo", "João Melo", "atendente", None),
    ("marcos.pereira@patas.exemplo", "Marcos Pereira", "financeiro", None),
    ("ana.lima@patas.exemplo", "Dra. Ana Lima", "veterinario", "Dra. Ana Lima"),
    ("rafael.torres@patas.exemplo", "Dr. Rafael Torres", "veterinario", "Dr. Rafael Torres"),
]


def _escolher(pesos: dict, rnd: random.Random):
    chaves = list(pesos)
    return rnd.choices(chaves, weights=[pesos[k] for k in chaves])[0]


class Simulador:
    def __init__(self, admin: dict, semente: int = 2026):
        self.admin = admin
        self.rnd = random.Random(semente)
        self.contagem: Counter = Counter()
        self.recusas: Counter = Counter()
        self.cur: psycopg.Cursor | None = None

    # ------------------------------------------------------------------
    # Infraestrutura
    # ------------------------------------------------------------------
    def _contexto(self, usuario: dict, quando: datetime) -> None:
        self.cur.execute("select set_config('app.usuario_id', %s, true), set_config('app.agora', %s, true)",
                         (str(usuario["id"]), quando.isoformat()))

    def op(self, usuario: dict, quando: datetime, fn: Callable, *args, **kwargs):
        self._contexto(usuario, quando)
        return fn(usuario, *args, cur=self.cur, **kwargs)

    @contextmanager
    def bloco(self, nome: str):
        """Savepoint: se a operação for recusada pelas regras, só ela é desfeita."""
        try:
            with self.cur.connection.transaction():
                yield
            self.contagem[nome] += 1
        except (psycopg.errors.RaiseException, psycopg.errors.IntegrityError, ErroNegocio) as e:
            motivo = getattr(getattr(e, "diag", None), "message_primary", None) or str(e)
            self.recusas[f"{nome}: {motivo.split(':')[0][:60]}"] += 1

    def q(self, sql: str, params=None) -> list[dict]:
        self.cur.execute(sql, params)
        return self.cur.fetchall()

    @staticmethod
    def em(d: date, h: int, m: int = 0) -> datetime:
        return datetime.combine(d, time(h, m), tzinfo=TZ)

    # ------------------------------------------------------------------
    # Preparação
    # ------------------------------------------------------------------
    def preparar(self, inicio: date) -> None:
        quando = self.em(inicio - timedelta(days=1), 8)
        for email, nome, perfil, prof in EQUIPE_SIMULADA:
            if not self.q("select 1 from usuario where email = %s", (email,)):
                self._contexto(self.admin, quando)
                self.cur.execute("insert into usuario (email, nome, perfil, ativo, criado_em) values (%s, %s, %s, false, %s)",
                                 (email, nome, perfil, quando))
            if prof:
                self.cur.execute("""update profissional set usuario_id = (select id from usuario where email = %s)
                                     where nome = %s and usuario_id is null""", (email, prof))
        us = {u["email"]: u for u in self.q("select id, email, perfil from usuario where email like '%%@patas.exemplo'")}
        self.atendentes = [us["carla.souza@patas.exemplo"], us["joao.melo@patas.exemplo"]]
        self.financeiro = us["marcos.pereira@patas.exemplo"]
        self.vets_user = {"Dra. Ana Lima": us["ana.lima@patas.exemplo"], "Dr. Rafael Torres": us["rafael.torres@patas.exemplo"]}

        self.produtos = {p["sku"]: p for p in self.q(
            """select p.id, p.sku, p.nome, p.tipo, p.controla_lote, p.preco_venda, p.estoque_minimo, c.nome as categoria
                 from produto p join categoria_produto c on c.id = p.categoria_id where p.ativo""")}
        self.fornecedores = [f["id"] for f in self.q("select id from fornecedor where ativo order by id")]
        self.servicos = {s["nome"]: s for s in self.q("select id, nome, tipo, duracao_min, exige_veterinario from servico where ativo")}
        profs = self.q("select id, nome, tipo from profissional where ativo order by id")
        self.vets = [p for p in profs if p["tipo"] == "veterinario"]
        self.tosadores = [p for p in profs if p["tipo"] == "tosador"]
        self.cat_fin = {c["nome"]: c["id"] for c in self.q("select id, nome from categoria_financeira")}
        self.conta_banco = self.q("select id from conta where tipo = 'banco' order by id limit 1")[0]["id"]
        self.pets = [p["id"] for p in self.q("select id from pet where ativo")]
        self.tutores = [t["id"] for t in self.q("select id from tutor where ativo")]
        self.cpfs = {t["cpf"] for t in self.q("select cpf from tutor where cpf is not null")}

    # ------------------------------------------------------------------
    # Cadastros de clientes
    # ------------------------------------------------------------------
    def novo_cliente(self, d: date) -> None:
        r = self.rnd
        quando = self.em(d, r.randint(8, 17), r.choice([0, 15, 30, 45]))
        cpf = None
        while cpf is None or cpf in self.cpfs:
            cpf = "".join(str(r.randint(0, 9)) for _ in range(11))
        nome = " ".join([r.choice(NOMES), *r.sample(SOBRENOMES, 2)])
        with self.bloco("tutores"):
            tid = self.op(r.choice(self.atendentes), quando, cadastros.salvar_tutor, {
                "nome": nome, "cpf": cpf, "telefone": f"(87) 9{r.randint(8000, 9999)}-{r.randint(1000, 9999)}",
                "email": f"{nome.split()[0].lower()}.{r.randint(10, 999)}@exemplo.com",
                "endereco": f"Rua {r.choice(SOBRENOMES)}, {r.randint(10, 999)} — {r.choice(BAIRROS)}, Garanhuns-PE",
                "ativo": True})
            self.cpfs.add(cpf)
            self.tutores.append(tid)
            for _ in range(1 if r.random() < 0.7 else 2):
                especie = _escolher({"cao": 65, "gato": 30, "outro": 5}, r)
                raca = r.choice(RACAS[especie])
                porte = PORTE_POR_RACA.get(raca) or ("pequeno" if especie != "cao" else _escolher(
                    {"pequeno": 40, "medio": 40, "grande": 20}, r))
                nasc = d - timedelta(days=r.randint(120, 365 * 12))
                pid = self.op(r.choice(self.atendentes), quando, cadastros.salvar_pet, {
                    "tutor_id": tid, "nome": r.choice(PETS_NOMES), "especie": especie, "raca": raca, "porte": porte,
                    "sexo": r.choice("MF"), "data_nascimento": nasc, "ativo": True})
                self.pets.append(pid)
                self.contagem["pets"] += 1

    # ------------------------------------------------------------------
    # Compras e reposição
    # ------------------------------------------------------------------
    def _item_compra(self, sku: str, qtd: float, d: date, inflacao: float) -> dict:
        p = self.produtos[sku]
        custo = round(CUSTO_BASE[sku] * inflacao * self.rnd.uniform(0.96, 1.04), 4)
        item = {"produto_id": p["id"], "quantidade": qtd, "custo_unitario": custo}
        if p["controla_lote"]:
            item["lote_codigo"] = f"{sku.split('-')[-1]}{d:%y%m%d}"
            item["validade"] = (d + timedelta(days=VALIDADE_DIAS.get(sku, 365))).isoformat()
        return item

    def repor_estoque(self, d: date, inicial: bool) -> None:
        r = self.rnd
        meses = (d.year - 2026) * 12 + d.month
        inflacao = 1 + 0.004 * meses  # leve alta de custo mês a mês
        if inicial:
            faltando = {sku: float(p["estoque_minimo"]) * (3 if p["tipo"] == "insumo" else 5)
                        for sku, p in self.produtos.items() if sku in CUSTO_BASE}
        else:
            saldos = {s["sku"]: s for s in self.q(
                "select sku, saldo_atual, estoque_minimo, tipo from produto where ativo")}
            faltando = {}
            for sku, s in saldos.items():
                if sku in CUSTO_BASE and float(s["saldo_atual"]) <= float(s["estoque_minimo"]) * 1.6:
                    alvo = float(s["estoque_minimo"]) * (3 if s["tipo"] == "insumo" else 4)
                    faltando[sku] = max(alvo - float(s["saldo_atual"]), float(s["estoque_minimo"]))
        por_fornecedor: dict[int, list] = {}
        for sku, qtd in faltando.items():
            idx = FORNECEDOR_POR_CATEGORIA.get(self.produtos[sku]["categoria"], 0) % len(self.fornecedores)
            qtd = round(qtd) if self.produtos[sku]["tipo"] != "insumo" else round(qtd, -2) or 100
            por_fornecedor.setdefault(self.fornecedores[idx], []).append(self._item_compra(sku, qtd, d, inflacao))
        for forn, itens in por_fornecedor.items():
            parcelas = 1 if sum(i["quantidade"] * i["custo_unitario"] for i in itens) < 800 else r.choice([2, 3])
            with self.bloco("compras"):
                cid = self.op(self.financeiro, self.em(d, 8, r.randint(0, 30)), compras.criar, forn, itens, parcelas)
                self.op(self.financeiro, self.em(d, 14, r.randint(0, 59)), compras.receber, cid,
                        str(r.randint(10000, 99999)), d + timedelta(days=30))

    # ------------------------------------------------------------------
    # Atendimentos
    # ------------------------------------------------------------------
    def atender(self, d: date, quantidade: int, futuro: bool = False, a_partir: datetime | None = None) -> None:
        r = self.rnd
        comeco = max(self.em(d, 8), a_partir) if a_partir else self.em(d, 8)
        livre = {p["id"]: comeco for p in self.vets + self.tosadores}
        agora_real = datetime.now(TZ)
        for _ in range(quantidade):
            servico = self.servicos[_escolher(SERVICOS_PESO, r)]
            prof = r.choice(self.vets if servico["exige_veterinario"] else self.tosadores)
            inicio = livre[prof["id"]] + timedelta(minutes=r.choice([0, 0, 15, 30, 45]))
            if inicio.hour == 12:  # almoço
                inicio = inicio.replace(hour=13, minute=0)
            fim = inicio + timedelta(minutes=servico["duracao_min"])
            if fim > self.em(d, 18):
                continue
            livre[prof["id"]] = fim
            pet = r.choice(self.pets)
            atendente = r.choice(self.atendentes)
            agendado_em = inicio - timedelta(days=r.randint(0, 6), hours=r.randint(1, 5))
            if futuro:
                agendado_em = min(agendado_em, agora_real)
            executor = self.vets_user.get(prof["nome"], atendente)
            with self.bloco("atendimentos" if not futuro else "agendamentos futuros"):
                aid = self.op(atendente, agendado_em, atendimentos.agendar, pet, servico["id"], prof["id"], inicio)
                if futuro:
                    continue
                sorteio = r.random()
                if sorteio < 0.06:
                    self.op(atendente, inicio + timedelta(minutes=20), atendimentos.cancelar, aid, True, "Não compareceu")
                    self.contagem["faltas"] += 1
                    continue
                if sorteio < 0.09:
                    self.op(atendente, inicio - timedelta(hours=2), atendimentos.cancelar, aid, False, "Tutor desmarcou")
                    self.contagem["cancelados"] += 1
                    continue
                self.op(executor, inicio + timedelta(minutes=r.randint(0, 10)), atendimentos.iniciar, aid)
                venda_id = self.op(executor, fim, atendimentos.concluir, aid, round(r.uniform(2, 38), 1),
                                   None, None)
                forma = _escolher(FORMAS_PESO, r)
                parcelas = r.choice([1, 1, 2, 3]) if forma == "credito" else 1
                self.op(atendente, fim + timedelta(minutes=r.randint(2, 10)), vendas.concluir, venda_id, forma, parcelas)

    # ------------------------------------------------------------------
    # Vendas de balcão
    # ------------------------------------------------------------------
    def vender_balcao(self, d: date, quantidade: int) -> None:
        r = self.rnd
        populares = {sku: w for sku, w in POPULARIDADE.items() if sku in self.produtos}
        for _ in range(quantidade):
            quando = self.em(d, r.randint(8, 17), r.randint(0, 59))
            n_itens = _escolher({1: 60, 2: 30, 3: 10}, r)
            skus = {_escolher(populares, r) for _ in range(n_itens)}
            itens = [{"produto_id": self.produtos[s]["id"], "quantidade": _escolher({1: 80, 2: 15, 3: 5}, r)} for s in skus]
            tutor = r.choice(self.tutores) if self.tutores and r.random() < 0.7 else None
            forma = _escolher(FORMAS_PESO, r)
            parcelas = r.choice([1, 2, 3]) if forma == "credito" else 1
            subtotal = sum(float(self.produtos[s]["preco_venda"]) * i["quantidade"] for s, i in zip(skus, itens))
            desconto = round(subtotal * 0.05, 2) if r.random() < 0.15 else 0
            atendente = r.choice(self.atendentes)
            with self.bloco("vendas de balcão"):
                vid = self.op(atendente, quando, vendas.vender, tutor, itens, forma, parcelas, desconto)
            if r.random() < 0.025 and vid:
                with self.bloco("vendas canceladas"):
                    self.op(self.financeiro, quando + timedelta(hours=1), vendas.cancelar, vid,
                            r.choice(["Cliente desistiu", "Produto com defeito", "Erro no lançamento"]))

    # ------------------------------------------------------------------
    # Financeiro
    # ------------------------------------------------------------------
    def despesas_do_mes(self, d: date) -> None:
        ref = f"{d:%m/%Y}"
        if self.q("select 1 from titulo where descricao = %s", (f"Aluguel {ref}",)):
            return
        faturamento = self.q(
            """select coalesce(sum(total), 0) as v from venda where status = 'concluida'
                and concluida_em >= %s and concluida_em < %s""",
            (self.em((d.replace(day=1) - timedelta(days=1)).replace(day=1), 0), self.em(d.replace(day=1), 0)))[0]["v"]
        lancamentos = [
            ("Aluguel", f"Aluguel {ref}", 2500.00, d.replace(day=10)),
            ("Salários e encargos", f"Folha {ref}", 9800.00, d.replace(day=5) + timedelta(days=1)),
            ("Energia, água e internet", f"Energia, água e internet {ref}", round(self.rnd.uniform(620, 940), 2), d.replace(day=15)),
            ("Manutenção", f"Manutenção e limpeza {ref}", round(self.rnd.uniform(180, 450), 2), d.replace(day=20)),
        ]
        if faturamento:
            lancamentos.append(("Impostos e taxas", f"Simples Nacional {ref}", round(float(faturamento) * 0.06, 2), d.replace(day=20)))
        for cat, desc, valor, venc in lancamentos:
            with self.bloco("despesas"):
                self.op(self.financeiro, self.em(d, 9), financeiro.lancar_despesa, self.cat_fin[cat], desc, valor, venc)

    def rotina_financeira(self, d: date) -> None:
        r = self.rnd
        vencidas = self.q(
            """select par.id, par.valor - par.valor_pago as saldo, par.vencimento, t.tipo
                 from parcela par join titulo t on t.id = par.titulo_id
                where par.status = 'aberta' and par.vencimento <= %s order by par.vencimento""", (d,))
        for p in vencidas:
            atraso = (d - p["vencimento"]).days
            if p["tipo"] == "receber":       # cartão de crédito: a operadora repassa no vencimento
                with self.bloco("recebimentos de cartão"):
                    self.op(self.financeiro, self.em(d, 10), financeiro.baixar, p["id"], p["saldo"],
                            self.conta_banco, "credito")
            elif atraso > 0 or r.random() < 0.9:   # ~10% das contas são pagas com atraso
                juros = round(float(p["saldo"]) * (0.02 + 0.00033 * atraso), 2) if atraso > 0 else 0
                conta = self.q("select id, tipo from vw_saldo_contas order by saldo desc limit 1")[0]
                forma = "dinheiro" if conta["tipo"] == "caixa" else r.choice(["boleto", "transferencia", "pix"])
                with self.bloco("pagamentos"):
                    self.op(self.financeiro, self.em(d, 16, r.randint(0, 59)), financeiro.baixar, p["id"], p["saldo"],
                            conta["id"], forma, juros)

    def perdas(self, d: date) -> None:
        vencidos = self.q("""select l.id, l.produto_id, l.saldo from lote l
                              where l.saldo > 0 and l.validade < %s""", (d,))
        for l in vencidos:
            with self.bloco("perdas por vencimento"):
                self.op(self.admin, self.em(d, 8), estoque.ajustar, l["produto_id"], "perda", l["saldo"],
                        "Lote vencido descartado", l["id"])
        if d.day == 20 and self.rnd.random() < 0.7:
            sku = self.rnd.choice(["PET-BIF", "HIG-AREIA", "ACE-BRIN", "RAC-FIL-3"])
            with self.bloco("perdas e avarias"):
                self.op(self.admin, self.em(d, 17), estoque.ajustar, self.produtos[sku]["id"], "perda", 1,
                        "Embalagem danificada")

    # ------------------------------------------------------------------
    # Um dia completo
    # ------------------------------------------------------------------
    def simular_dia(self, d: date, primeiro: bool) -> None:
        r = self.rnd
        if d.weekday() == 6:      # domingo: fechado
            self.rotina_financeira(d)
            return
        sabado = d.weekday() == 5
        if primeiro:
            for _ in range(60):
                self.novo_cliente(d)
            self.repor_estoque(d, inicial=True)
        else:
            for _ in range(r.choice([0, 0, 1, 1, 2])):
                self.novo_cliente(d)
            if d.weekday() == 0:
                self.repor_estoque(d, inicial=False)
        if d.day >= 3 and d.weekday() < 5:
            self.despesas_do_mes(d)
        self.perdas(d)
        self.atender(d, r.randint(7, 12) if sabado else r.randint(4, 9))
        self.vender_balcao(d, r.randint(6, 11) if sabado else r.randint(3, 8))
        self.rotina_financeira(d)


def ultima_data_simulada() -> date | None:
    """Último dia já simulado (vendas feitas pela equipe simulada)."""
    linha = db.consultar_um(
        """select max(v.criado_em) as m from venda v join usuario u on u.id = v.criado_por
            where u.email like '%@patas.exemplo'""")
    return linha["m"].astimezone(TZ).date() if linha and linha["m"] else None


def gerar(admin: dict, inicio: date, fim: date, progresso: Callable[[float, str], None] | None = None,
          agenda_futura: bool = True, semente: int = 2026) -> dict:
    """Simula de `inicio` a `fim` (inclusive). Uma transação por dia."""
    with db.pool().connection() as trava:
        if not trava.execute("select pg_try_advisory_lock(%s) as ok", (TRAVA_GERADOR,)).fetchone()["ok"]:
            raise ErroNegocio("Já existe uma geração de histórico em andamento. Aguarde ela terminar.")
        try:
            return _gerar(admin, inicio, fim, progresso, agenda_futura, semente)
        finally:
            trava.execute("select pg_advisory_unlock(%s)", (TRAVA_GERADOR,))


def _gerar(admin: dict, inicio: date, fim: date, progresso, agenda_futura: bool, semente: int) -> dict:
    if fim < inicio:
        raise ErroNegocio("A data final deve ser depois da inicial.")
    if fim >= datetime.now(TZ).date():
        raise ErroNegocio("O histórico deve terminar antes de hoje.")
    ultima = ultima_data_simulada()
    if ultima and inicio <= ultima:
        raise ErroNegocio(f"Já existem operações até {ultima:%d/%m/%Y}. Comece depois dessa data.")

    sim = Simulador(admin, semente + inicio.toordinal())
    dias = (fim - inicio).days + 1
    primeiro = ultima is None
    with db.transacao(admin["id"]) as cur:
        sim.cur = cur
        sim.preparar(inicio)
    for i in range(dias):
        d = inicio + timedelta(days=i)
        with db.transacao(admin["id"]) as cur:
            sim.cur = cur
            sim.simular_dia(d, primeiro and i == 0)
        if progresso:
            progresso((i + 1) / dias, f"{d:%d/%m/%Y} — {sum(sim.contagem.values())} operações")
    if agenda_futura:
        with db.transacao(admin["id"]) as cur:
            sim.cur = cur
            agora = datetime.now(TZ)
            proxima_hora = (agora + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
            for k in range(0, 8):
                dia = agora.date() + timedelta(days=k)
                if dia.weekday() != 6:
                    sim.atender(dia, sim.rnd.randint(3, 7), futuro=True, a_partir=proxima_hora if k == 0 else None)
    return {"operacoes": dict(sim.contagem), "recusadas_pelas_regras": dict(sim.recusas)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inicio", type=date.fromisoformat, default=date(2026, 6, 1))
    ap.add_argument("--fim", type=date.fromisoformat, default=datetime.now(TZ).date() - timedelta(days=1))
    ap.add_argument("--admin", required=True, help="e-mail de um administrador cadastrado")
    args = ap.parse_args()
    admin = db.consultar_um("select id, email, perfil from usuario where email = %s and perfil = 'admin'",
                            (args.admin.lower(),))
    if not admin:
        raise SystemExit("Administrador não encontrado. Faça o primeiro login no sistema antes.")
    try:
        res = gerar(admin, args.inicio, args.fim, lambda p, m: print(f"\r{p:6.1%}  {m}", end="", flush=True))
        print("\n", res)
    finally:
        db.pool().close()


if __name__ == "__main__":
    main()
