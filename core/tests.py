import hashlib
import hmac
import json
import subprocess
from pathlib import Path
from unittest import mock

from django.test import Client, SimpleTestCase, override_settings

from core.views import _python_del_entorno


class PythonDelEntornoTests(SimpleTestCase):
    def test_devuelve_un_interprete_de_python_que_funciona(self):
        ruta = _python_del_entorno()
        self.assertTrue(Path(ruta).is_file(), ruta)
        resultado = subprocess.run([ruta, '--version'], capture_output=True, text=True)
        self.assertEqual(resultado.returncode, 0)
        self.assertIn('Python', resultado.stdout + resultado.stderr)

    def test_ignora_sys_executable_cuando_es_uwsgi(self):
        """En PythonAnywhere sys.executable es uwsgi: no debe usarse para correr manage.py."""
        with mock.patch('core.views.sys.executable', '/usr/local/bin/uwsgi'):
            self.assertNotIn('uwsgi', _python_del_entorno())


SECRETO = 'secreto-de-prueba'


@override_settings(GITHUB_WEBHOOK_SECRET=SECRETO)
class DeployWebhookRamasTests(SimpleTestCase):
    """Solo los push a main se despliegan; el resto de las ramas se ignora."""

    def _enviar(self, evento, payload, firma_valida=True):
        cuerpo = json.dumps(payload).encode()
        firma = 'sha256=' + hmac.new(SECRETO.encode(), cuerpo, hashlib.sha256).hexdigest()
        if not firma_valida:
            firma = 'sha256=' + '0' * 64
        return Client().post(
            '/deploy/webhook/',
            data=cuerpo,
            content_type='application/json',
            HTTP_X_GITHUB_EVENT=evento,
            HTTP_X_HUB_SIGNATURE_256=firma,
            secure=True,
        )

    def _ejecucion_falsa(self):
        return mock.Mock(returncode=0, stdout='ok', stderr='')

    def test_push_a_otra_rama_se_ignora_sin_tocar_el_servidor(self):
        with mock.patch('core.views.subprocess.run') as run, \
                mock.patch('core.views.threading.Thread') as hilo:
            respuesta = self._enviar('push', {'ref': 'refs/heads/copia-main'})
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertTrue(datos['ignored'])
        self.assertEqual(datos['ref'], 'refs/heads/copia-main')
        run.assert_not_called()
        hilo.assert_not_called()

    def test_push_a_main_se_despliega(self):
        with mock.patch('core.views.subprocess.run', return_value=self._ejecucion_falsa()) as run, \
                mock.patch('core.views.threading.Thread') as hilo:
            respuesta = self._enviar('push', {'ref': 'refs/heads/main'})
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertNotIn('ignored', datos)
        self.assertTrue(datos['reload_scheduled'])
        # git pull + migrate + collectstatic
        self.assertEqual(run.call_count, 3)
        hilo.return_value.start.assert_called_once()

    def test_ping_no_se_ignora(self):
        """El ping de GitHub no trae 'ref' y debe seguir respondiendo bien."""
        with mock.patch('core.views.subprocess.run', return_value=self._ejecucion_falsa()), \
                mock.patch('core.views.threading.Thread'):
            respuesta = self._enviar('ping', {'zen': 'hola'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn('ignored', respuesta.json())

    def test_firma_invalida_se_rechaza_aunque_sea_otra_rama(self):
        with mock.patch('core.views.subprocess.run') as run:
            respuesta = self._enviar('push', {'ref': 'refs/heads/copia-main'}, firma_valida=False)
        self.assertEqual(respuesta.status_code, 403)
        run.assert_not_called()
