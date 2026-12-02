"""Atendimentos: agenda, execução, consumo de insumos e cobrança."""
from __future__ import annotations

from datetime import date, datetime

from psycopg import Cursor

from core.config import pode
from core.db import ErroNegocio
from services._base import exigir, usar_transacao


def agendar(usuario: dict, pet_id: int, servico_id: int, profissional_id: int, inicio: datetime,
            observacoes: str | None = None, cur: Cursor | None = None) -> int:
    exigir(usuario, "agendar")
    if not (pet_id and servico_id and profissional_id and inicio):
        raise ErroNegocio("Preencha pet, serviço, profissional, data e hora.")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select %s::timestamptz < fn_agora() - interval '30 minutes' as passado", (inicio,))
        if c.fetchone()["passado"]:
            raise ErroNegocio("Não é possível agendar num horário que já passou.")
        c.execute("select op_agendar_atendimento(%s, %s, %s, %s::timestamptz, %s::text) as id",
                  (pet_id, servico_id, profissional_id, inicio, (observacoes or "").strip() or None))
        return c.fetchone()["id"]


def iniciar(usuario: dict, atendimento_id: int, cur: Cursor | None = None) -> None:
    exigir(usuario, "atender")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_iniciar_atendimento(%s)", (atendimento_id,))


def concluir(usuario: dict, atendimento_id: int, peso_kg: float | None = None, observacoes: str | None = None,
             proxima_dose: date | None = None, cur: Cursor | None = None) -> int:
    """Conclui, consome os insumos e devolve o id da cobrança (venda em aberto)."""
    exigir(usuario, "atender")
    if peso_kg is not None and peso_kg <= 0:
        peso_kg = None
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_concluir_atendimento(%s, %s::numeric, %s::text, %s::date) as venda_id",
                  (atendimento_id, peso_kg, (observacoes or "").strip() or None, proxima_dose))
        return c.fetchone()["venda_id"]


def cancelar(usuario: dict, atendimento_id: int, falta: bool = False, motivo: str | None = None,
             cur: Cursor | None = None) -> None:
    if not (pode(usuario["perfil"], "agendar") or pode(usuario["perfil"], "atender")):
        raise ErroNegocio("Seu perfil não permite esta operação.")
    with usar_transacao(usuario["id"], cur) as c:
        c.execute("select op_cancelar_atendimento(%s, %s::boolean, %s::text)", (atendimento_id, falta, motivo))
