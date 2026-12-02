from core import db


def usuario_teste(perfil: str) -> dict:
    """Usuário de teste do perfil pedido (criado na primeira vez)."""
    email = f"teste.{perfil}@patas.local"
    u = db.consultar_um("select * from usuario where email = %s", (email,))
    if not u:
        with db.transacao() as cur:
            cur.execute("insert into usuario (email, nome, perfil) values (%s, %s, %s) returning *",
                        (email, f"Teste {perfil}", perfil))
            u = cur.fetchone()
    return u
