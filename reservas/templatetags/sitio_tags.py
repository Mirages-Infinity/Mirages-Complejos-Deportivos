from django import template

from complejos.models import ConfiguracionSitio

register = template.Library()


@register.simple_tag
def email_contacto():
    """Correo de contacto configurado en el panel ('' si no hay ninguno)."""
    config = ConfiguracionSitio.objects.only('email_contacto').first()
    return config.email_contacto if config else ''
