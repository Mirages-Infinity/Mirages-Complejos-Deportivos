import json
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from complejos.models import ConfiguracionSitio


class ContactoSitioTests(TestCase):
    """El correo de contacto del login se edita desde el panel."""

    def setUp(self):
        self.admin = User.objects.create_user('admin@test.cl', 'admin@test.cl', 'clave-de-prueba-123', is_staff=True)
        self.usuario = User.objects.create_user('usuario@test.cl', 'usuario@test.cl', 'clave-de-prueba-123')

    def test_login_no_muestra_contacto_si_no_esta_configurado(self):
        respuesta = self.client.get(reverse('login'), secure=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'contáctanos a')

    def test_admin_guarda_el_correo_y_aparece_en_el_login(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse('panel_contacto'), {'email_contacto': ' Ayuda@Empedrado.cl '}, secure=True)
        self.assertRedirects(respuesta, reverse('panel_contacto'), fetch_redirect_response=False)
        self.assertEqual(ConfiguracionSitio.objects.get().email_contacto, 'ayuda@empedrado.cl')

        self.client.logout()
        login = self.client.get(reverse('login'), secure=True)
        self.assertContains(login, 'contáctanos a')
        self.assertContains(login, 'ayuda@empedrado.cl')

    def test_dejar_el_correo_vacio_oculta_el_mensaje(self):
        ConfiguracionSitio.objects.create(email_contacto='ayuda@empedrado.cl')
        self.client.force_login(self.admin)
        self.client.post(reverse('panel_contacto'), {'email_contacto': ''}, secure=True)
        self.client.logout()
        self.assertNotContains(self.client.get(reverse('login'), secure=True), 'contáctanos a')

    def test_correo_invalido_no_se_guarda(self):
        ConfiguracionSitio.objects.create(email_contacto='ayuda@empedrado.cl')
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse('panel_contacto'), {'email_contacto': 'esto-no-es-un-correo'}, secure=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'no es válido')
        self.assertEqual(ConfiguracionSitio.objects.get().email_contacto, 'ayuda@empedrado.cl')

    def test_usuario_normal_no_puede_editar_el_contacto(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.post(reverse('panel_contacto'), {'email_contacto': 'x@y.cl'}, secure=True)
        self.assertRedirects(respuesta, reverse('inicio'), fetch_redirect_response=False)
        self.assertFalse(ConfiguracionSitio.objects.filter(email_contacto='x@y.cl').exists())

    def test_sin_sesion_pide_login(self):
        respuesta = self.client.get(reverse('panel_contacto'), secure=True)
        self.assertRedirects(respuesta, reverse('login'), fetch_redirect_response=False)


class IconosYNombreDeLaAppTests(TestCase):
    def test_favicon_redirige_al_icono_estatico(self):
        respuesta = self.client.get('/favicon.ico', secure=True)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], f'{settings.STATIC_URL}icons/favicon.ico')

    def test_manifest_usa_el_nombre_recintos_emp_y_sus_iconos_existen(self):
        base = Path(settings.BASE_DIR)
        manifest = json.loads((base / 'static' / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['name'], 'Recintos Emp')
        self.assertEqual(manifest['short_name'], 'Recintos Emp')
        for icono in manifest['icons']:
            self.assertTrue((base / icono['src'].lstrip('/')).is_file(), icono['src'])
        self.assertTrue((base / 'static' / 'icons' / 'favicon.ico').is_file())
        self.assertTrue((base / 'static' / 'icons' / 'apple-touch-icon.png').is_file())

    def test_la_pagina_declara_el_nombre_para_iphone(self):
        respuesta = self.client.get(reverse('inicio'), secure=True)
        self.assertContains(respuesta, 'name="apple-mobile-web-app-title" content="Recintos Emp"')
