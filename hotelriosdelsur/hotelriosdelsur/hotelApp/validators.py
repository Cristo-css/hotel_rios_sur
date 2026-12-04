import re
from django.core.exceptions import ValidationError


def normalizar_rut(valor):
    return valor.replace('.', '').replace(' ', '').strip().upper()


def validar_rut(valor):
    rut = normalizar_rut(valor)
    if not re.fullmatch(r'\d{7,8}-[\dK]', rut):
        raise ValidationError('Ingrese un RUT válido, por ejemplo 12345678-5.')
    cuerpo, dv = rut.split('-')
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - suma % 11
    esperado = '0' if resto == 11 else 'K' if resto == 10 else str(resto)
    if dv != esperado:
        raise ValidationError('El dígito verificador del RUT no es válido.')
