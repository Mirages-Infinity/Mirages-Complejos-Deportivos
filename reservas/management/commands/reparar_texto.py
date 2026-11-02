"""
Management command: reparar_texto

Repara en la base de datos los textos con caracteres extraños (por ejemplo "actualizÃ³"
en vez de "actualizó"), que quedaron guardados cuando el código tenía la codificación dañada.

Por defecto solo muestra qué cambiaría. Para aplicar los cambios:
    python manage.py reparar_texto --aplicar

Es seguro repetirlo: solo toca textos que contienen esos caracteres y se pueden recuperar.
"""

import re

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import models

def _construir_patron():
    # Un carácter inicial (Â, Ã, â) seguido de los que quedan al leer UTF-8 como Windows-1252
    cont = []
    for b in range(0x80, 0xC0):
        try:
            cont.append(bytes([b]).decode('cp1252'))
        except UnicodeDecodeError:
            pass
    clase = '[' + re.escape(''.join(sorted(set(cont)))) + ']'
    unidad = f'(?:â{clase}{{2}}|[ÂÃ]{clase})'
    return re.compile(f'(?:{unidad})+')


PATRON = _construir_patron()


def reparar(texto):
    """Devuelve el texto corregido (o el mismo si no tiene nada que reparar)."""
    def _una(m):
        try:
            return m.group(0).encode('cp1252').decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            return m.group(0)
    return PATRON.sub(_una, texto)


class Command(BaseCommand):
    help = 'Repara textos con caracteres extraños guardados en la base de datos.'

    def add_arguments(self, parser):
        parser.add_argument('--aplicar', action='store_true', help='Guarda los cambios (sin esto solo los muestra).')

    def handle(self, *args, **opciones):
        aplicar = opciones['aplicar']
        total = 0
        for modelo in apps.get_models():
            campos = [
                f for f in modelo._meta.get_fields()
                if isinstance(f, (models.CharField, models.TextField))
                and not f.primary_key and not getattr(f, 'choices', None)
            ]
            for campo in campos:
                cambios = 0
                for pk, valor in modelo.objects.exclude(**{campo.name: None}).values_list('pk', campo.name):
                    if not isinstance(valor, str) or not PATRON.search(valor):
                        continue
                    nuevo = reparar(valor)
                    if nuevo == valor:
                        continue
                    cambios += 1
                    if cambios <= 2:
                        self.stdout.write(f'  {modelo.__name__}.{campo.name} #{pk}: {valor[:60]!r} -> {nuevo[:60]!r}')
                    if aplicar:
                        # update() evita tocar fechas automáticas y señales del modelo
                        modelo.objects.filter(pk=pk).update(**{campo.name: nuevo})
                if cambios:
                    total += cambios
                    self.stdout.write(self.style.WARNING(f'{modelo.__name__}.{campo.name}: {cambios} texto(s)'))

        if not total:
            self.stdout.write(self.style.SUCCESS('No hay textos que reparar.'))
        elif aplicar:
            self.stdout.write(self.style.SUCCESS(f'Listo: {total} texto(s) reparados.'))
        else:
            self.stdout.write(f'Se repararían {total} texto(s). Ejecuta con --aplicar para guardarlos.')
