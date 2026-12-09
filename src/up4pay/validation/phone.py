"""Mozambican wallet phone normalization shared by inputs and gateways."""
import re


def normalize_phone(phone):
    phone = re.sub(r'[\s()+-]', '', phone)
    if phone.startswith('258'):
        phone = phone[3:]
    if not re.fullmatch(r'8[2-8][0-9]{7}', phone):
        raise ValueError('Número de Telefone moçambicano inválido.')
    return phone
