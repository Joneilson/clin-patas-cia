"""Comprovante de venda (HTML simples, para imprimir ou baixar)."""
from __future__ import annotations

from html import escape

from core import ui
from core.config import FORMAS_VENDA, NOME_EMPRESA
from repositories import consultas as q


def gerar_html(venda_id: int) -> str:
    v = q.venda(venda_id)
    itens = q.itens_venda(venda_id)
    linhas = "".join(
        f"<tr><td>{escape(str(r.descricao))}</td><td class='n'>{ui.qtd(r.quantidade)}</td>"
        f"<td class='n'>{ui.brl(r.preco_unitario)}</td><td class='n'>{ui.brl(r.total)}</td></tr>"
        for r in itens.itertuples()
    )
    pagamento = FORMAS_VENDA.get(v["forma_pagamento"] or "", "—")
    if v["parcelas"] and v["parcelas"] > 1:
        pagamento += f" em {v['parcelas']}x"
    situacao = {"concluida": "PAGO / CONCLUÍDO", "orcamento": "ORÇAMENTO", "cancelada": "CANCELADA"}[v["status"]]
    return f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Comprovante {v['id']}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:560px;margin:24px auto;color:#222}}
h1{{font-size:20px;margin:0}}table{{width:100%;border-collapse:collapse;margin:12px 0}}
td,th{{padding:6px 4px;border-bottom:1px solid #ddd;text-align:left;font-size:14px}}.n{{text-align:right}}
.tot td{{font-weight:600;border:0}}.sel{{display:inline-block;padding:2px 8px;border:1px solid #222;font-size:12px}}</style>
<h1>{NOME_EMPRESA} — Clínica veterinária e pet shop</h1>
<p>Comprovante nº {v['id']} · {ui.data_br(v['concluida_em'] or v['criado_em'])} · <span class="sel">{situacao}</span></p>
<p>Cliente: {escape(v['cliente'])}{' · CPF ' + v['cpf'] if v.get('cpf') else ''}<br>Atendido por: {escape(v['vendedor'])}</p>
<table><tr><th>Item</th><th class='n'>Qtd</th><th class='n'>Unitário</th><th class='n'>Total</th></tr>{linhas}
<tr class="tot"><td colspan="3" class="n">Subtotal</td><td class="n">{ui.brl(v['subtotal'])}</td></tr>
<tr class="tot"><td colspan="3" class="n">Desconto</td><td class="n">{ui.brl(v['desconto'])}</td></tr>
<tr class="tot"><td colspan="3" class="n">Total</td><td class="n">{ui.brl(v['total'])}</td></tr></table>
<p>Pagamento: {pagamento}</p>
{f"<p>Cancelada em {ui.data_br(v['cancelada_em'])}: {escape(v['motivo_cancelamento'])}</p>" if v['status'] == 'cancelada' else ''}
<p style="font-size:12px;color:#666">Documento sem valor fiscal · empresa fictícia (projeto acadêmico)</p></html>"""
