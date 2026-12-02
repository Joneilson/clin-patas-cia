"""Fluxos pelas telas (AppTest): cadastro, venda, agendamento, compra e despesa."""
from datetime import timedelta

from streamlit.testing.v1 import AppTest

from conftest import usuario_teste
from core import db, ui


def _admin():
    return db.consultar_um("select * from usuario where email = 'joneilsonjunior@gmail.com'")


def _tela(pagina, usuario=None):
    at = AppTest.from_file(f"telas/{pagina}.py", default_timeout=60)
    at.session_state["usuario"] = usuario or _admin()
    return at.run()


def test_novo_tutor():
    at = _tela("cadastros")
    form_inputs = at.tabs[0].text_input
    form_inputs[1].input("Tutor Teste Tela")  # [0] é a busca
    form_inputs[2].input("98765432100")
    at.tabs[0].button[0].click().run()
    assert not at.exception
    assert db.consultar_um("select 1 from tutor where cpf = '98765432100'")


def test_venda_balcao():
    antes = db.consultar_um("select saldo_atual from produto where sku = 'PET-OSSO'")["saldo_atual"]
    at = _tela("vendas")
    prod = next(p for p in at.selectbox if p.label == "Produto")
    pid = db.consultar_um("select id from produto where sku = 'PET-OSSO'")["id"]
    prod.set_value(pid).run()
    next(b for b in at.button if b.label == "Adicionar").click().run()
    assert not at.exception
    next(b for b in at.button if b.label == "Concluir venda").click().run()
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]
    depois = db.consultar_um("select saldo_atual from produto where sku = 'PET-OSSO'")["saldo_atual"]
    assert depois == antes - 1


def test_desconto_acima_do_limite_bloqueado_para_atendente():
    atendente = usuario_teste("atendente")
    at = _tela("vendas", atendente)
    pid = db.consultar_um("select id from produto where sku = 'PET-OSSO'")["id"]
    next(p for p in at.selectbox if p.label == "Produto").set_value(pid).run()
    next(b for b in at.button if b.label == "Adicionar").click().run()
    next(n for n in at.number_input if n.label == "Desconto (R$)").set_value(5.0).run()
    next(b for b in at.button if b.label == "Concluir venda").click().run()
    assert any("exige perfil administrador" in e.value for e in at.error)


def test_agendar():
    at = _tela("atendimentos")
    aba = at.tabs[1]
    pet = db.consultar_um("select id from pet order by id limit 1")["id"]
    serv = db.consultar_um("select id from servico where nome = 'Banho'")["id"]
    next(s for s in aba.selectbox if s.label == "Pet").set_value(pet).run()
    next(s for s in at.tabs[1].selectbox if s.label == "Serviço").set_value(serv).run()
    prof = db.consultar_um("select id from profissional where nome = 'Bruna Alves'")["id"]
    next(s for s in at.tabs[1].selectbox if s.label == "Profissional").set_value(prof).run()
    import random
    dia = ui.hoje() + timedelta(days=random.randint(30, 3000))
    next(d for d in at.tabs[1].date_input if d.label == "Data").set_value(dia).run()
    next(b for b in at.tabs[1].button if b.label == "Agendar").click().run()
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]


def test_compra_e_despesa():
    at = _tela("financeiro")
    aba = at.tabs[2]
    next(t for t in aba.text_input if t.label.startswith("Descrição")).input("Despesa teste tela")
    next(n for n in aba.number_input if n.label == "Valor total").set_value(150.0)
    aba.button[0].click().run()
    assert not at.exception
    assert db.consultar_um("select 1 from titulo where descricao = 'Despesa teste tela'")


def test_atendente_cancela_orcamento_mas_nao_venda_concluida():
    from core.db import ErroNegocio
    from services import vendas
    atendente = usuario_teste("atendente")
    pid = db.consultar_um("select id from produto where sku = 'PET-BIF'")["id"]
    orc = vendas.criar_orcamento(atendente, None, [{"produto_id": pid, "quantidade": 1}])
    vendas.cancelar(atendente, orc, "Cliente desistiu")
    vid = vendas.vender(atendente, None, [{"produto_id": pid, "quantidade": 1}], "pix")
    try:
        vendas.cancelar(atendente, vid, "teste")
    except ErroNegocio as e:
        assert "perfil" in str(e)
    else:
        raise AssertionError("atendente não deveria cancelar venda concluída")


def test_nao_agenda_no_passado():
    from datetime import datetime, timedelta
    from core.db import ErroNegocio
    from services import atendimentos
    pet = db.consultar_um("select id from pet order by id limit 1")["id"]
    serv = db.consultar_um("select id from servico where nome = 'Banho'")["id"]
    prof = db.consultar_um("select id from profissional where nome = 'Diego Santos'")["id"]
    try:
        atendimentos.agendar(_admin(), pet, serv, prof, datetime.now(ui.TZ) - timedelta(days=2))
    except ErroNegocio as e:
        assert "já passou" in str(e)
    else:
        raise AssertionError("não deveria agendar no passado")


def test_gerador_recusa_periodo_ja_gerado():
    from datetime import date
    from core.db import ErroNegocio
    from scripts import gerar_operacoes
    try:
        gerar_operacoes.gerar(_admin(), date(2026, 6, 1), date(2026, 6, 2))
    except ErroNegocio as e:
        assert "Já existem operações" in str(e)
    else:
        raise AssertionError("deveria recusar período já gerado")
