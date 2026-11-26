"""Constantes de negócio e permissões por perfil."""

NOME_EMPRESA = "Patas & Cia"
FUSO = "America/Recife"

# RN10 — desconto acima deste percentual do subtotal só com perfil administrador
LIMITE_DESCONTO = 0.10

PERFIS = {
    "admin": "Administrador",
    "atendente": "Atendente",
    "veterinario": "Veterinário",
    "financeiro": "Financeiro",
    "avaliador": "Avaliador",
}

# Páginas que cada perfil vê no menu
PAGINAS_POR_PERFIL = {
    "inicio":        {"admin", "atendente", "veterinario", "financeiro", "avaliador"},
    "atendimentos":  {"admin", "atendente", "veterinario", "avaliador"},
    "vendas":        {"admin", "atendente", "financeiro", "avaliador"},
    "compras":       {"admin", "financeiro", "avaliador"},
    "estoque":       {"admin", "atendente", "veterinario", "financeiro", "avaliador"},
    "financeiro":    {"admin", "financeiro", "avaliador"},
    "cadastros":     {"admin", "atendente", "veterinario", "avaliador"},
    "usuarios":      {"admin"},
    "administracao": {"admin"},
}

# Ações sensíveis dentro das páginas
ACOES_POR_PERFIL = {
    "desconto_acima_limite": {"admin"},
    "cancelar_venda":        {"admin", "financeiro", "avaliador"},
    "vender":                {"admin", "atendente", "avaliador"},
    "comprar":               {"admin", "financeiro", "avaliador"},
    "ajustar_estoque":       {"admin", "avaliador"},
    "baixar_parcela":        {"admin", "financeiro", "avaliador"},
    "estornar_baixa":        {"admin", "financeiro", "avaliador"},
    "lancar_despesa":        {"admin", "financeiro", "avaliador"},
    "atender":               {"admin", "veterinario", "atendente", "avaliador"},  # atendente registra banho/tosa
    "agendar":               {"admin", "atendente", "avaliador"},
    "cadastrar_catalogo":    {"admin", "avaliador"},          # produtos, serviços, fornecedores, equipe
    "cadastrar_clientes":    {"admin", "atendente", "avaliador"},  # tutores e pets
}

FORMAS_VENDA = {"pix": "PIX", "dinheiro": "Dinheiro", "debito": "Cartão de débito", "credito": "Cartão de crédito"}
FORMAS_BAIXA = {**FORMAS_VENDA, "boleto": "Boleto", "transferencia": "Transferência"}
PORTES = {"pequeno": "Pequeno", "medio": "Médio", "grande": "Grande"}
ESPECIES = {"cao": "Cão", "gato": "Gato", "outro": "Outro"}
STATUS_ATENDIMENTO = {
    "agendado": "Agendado", "em_atendimento": "Em atendimento", "concluido": "Concluído",
    "cancelado": "Cancelado", "faltou": "Faltou",
}
TIPOS_MOV = {
    "entrada_compra": "Entrada (compra)", "devolucao_compra": "Devolução ao fornecedor",
    "saida_venda": "Saída (venda)", "estorno_venda": "Estorno de venda",
    "consumo_atendimento": "Consumo em atendimento", "ajuste_entrada": "Ajuste (entrada)",
    "ajuste_saida": "Ajuste (saída)", "perda": "Perda",
}


def pode(perfil: str, acao: str) -> bool:
    return perfil in ACOES_POR_PERFIL.get(acao, set())
