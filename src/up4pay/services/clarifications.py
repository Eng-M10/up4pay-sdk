"""Explain provider states without claiming a debit did or did not happen."""
def get_charge_clarification(charge):
    state = charge.public_state if charge else 'AMBIGUO'
    can_query = bool(charge and charge.provider_reference)
    messages = {
        'CRIADO': (
            'Pedido de pagamento registado',
            'O pedido foi registado. Ainda não recebemos confirmação de pagamento nem de débito na carteira.',
            'Aguarde a resposta da carteira móvel. Não inicie outro pagamento enquanto este pedido estiver em aberto.',
            'nao_confirmado',
        ),
        'PENDENTE': (
            'À espera de confirmação',
            'O pagamento está em processamento. Ainda não conseguimos confirmar se a sua carteira foi debitada.',
            'Se recebeu o pedido na carteira, confirme apenas no telefone. Se já autorizou ou encontrou um débito no extrato, não volte a pagar; aguarde o esclarecimento.',
            'nao_confirmado',
        ),
        'AMBIGUO': (
            'Pagamento por esclarecer',
            'Não recebemos uma resposta conclusiva. O pagamento pode ter sido processado e a sua carteira pode ter sido debitada.',
            'Não efectue um novo pagamento. Verifique o extrato da carteira e acompanhe o estado deste pedido.',
            'possivel',
        ),
        'CONFIRMADO': (
            'Pagamento confirmado',
            'O provedor confirmou o pagamento.',
            'Guarde a referência de acompanhamento. Não é necessário pagar novamente.',
            'confirmado',
        ),
        'FALHADO': (
            'Pagamento não concluído',
            'O provedor reportou uma falha no pagamento.',
            'Antes de tentar novamente, verifique o extrato da carteira. Se encontrar um débito, contacte o suporte com a referência e não repita o pagamento.',
            'nao_confirmado',
        ),
        'EXPIRADO': (
            'Prazo de confirmação terminado',
            'O provedor informou que o pagamento expirou sem confirmação.',
            'Antes de tentar novamente, verifique o extrato da carteira. Se encontrar um débito, contacte o suporte com a referência e não repita o pagamento.',
            'nao_confirmado',
        ),
        'REVERTIDO': (
            'Pagamento revertido',
            'O provedor indicou que o pagamento foi revertido.',
            'Confira a devolução no extrato da carteira e contacte o suporte se o movimento ainda não estiver esclarecido.',
            'revertido',
        ),
    }
    title, message, guidance, debit = messages.get(state, messages['AMBIGUO'])
    if state in {'CRIADO', 'PENDENTE', 'AMBIGUO'} and not can_query:
        guidance += ' Ainda não temos referência para consultar o provedor. Contacte o suporte e indique a referência de acompanhamento.'
    return {
        'estado': state if state in messages else 'AMBIGUO',
        'titulo': title, 'mensagem': message, 'orientacao': guidance,
        'debito': debit, 'pode_consultar': can_query,
        'atualizado_em': charge.updated_at if charge else None,
    }
