import hashlib
import hmac
import json
import subprocess
from pathlib import Path
from unittest import mock

from django.core.exceptions import ImproperlyConfigured
from django.test import Client, SimpleTestCase, override_settings

from core import settings as ajustes
from core.views import _python_del_entorno


_SIN_VALOR = object()


def _config_falsa(env):
    """Reemplazo de decouple.config que lee de un dict en vez del .env real."""
    def config(clave, default=_SIN_VALOR, cast=None):
        if clave in env:
            valor = env[clave]
        elif default is not _SIN_VALOR:
            valor = default
        else:
            raise KeyError(clave)  # decouple lanza UndefinedValueError (tambien un error)
        return cast(valor) if cast else valor
    return config


class BaseDeDatosSegunEnvTests(SimpleTestCase):
    def _armar(self, env):
        with mock.patch.object(ajustes, 'config', _config_falsa(env)):
            return ajustes._base_de_datos()

    def test_sin_configuracion_usa_sqlite(self):
        db = self._armar({})
        self.assertEqual(db['ENGINE'], 'django.db.backends.sqlite3')
        self.assertTrue(str(db['NAME']).endswith('db.sqlite3'))

    def test_postgresql_con_todos_los_datos(self):
        db = self._armar({
            'DB_ENGINE': 'postgresql', 'DB_NAME': 'recintos', 'DB_USER': 'u',
            'DB_PASSWORD': 'p', 'DB_HOST': 'h.example', 'DB_PORT': '10123',
        })
        self.assertEqual(db['ENGINE'], 'django.db.backends.postgresql')
        self.assertEqual((db['NAME'], db['USER'], db['HOST'], db['PORT']),
                         ('recintos', 'u', 'h.example', '10123'))
        self.assertEqual(db['CONN_MAX_AGE'], 0)
        self.assertNotIn('OPTIONS', db)

    def test_postgresql_con_sslmode_y_conn_max_age(self):
        db = self._armar({
            'DB_ENGINE': 'PostgreSQL', 'DB_NAME': 'r', 'DB_USER': 'u',
            'DB_PASSWORD': 'p', 'DB_HOST': 'h', 'DB_SSLMODE': 'require',
            'DB_CONN_MAX_AGE': '60',
        })
        self.assertEqual(db['OPTIONS'], {'sslmode': 'require'})
        self.assertEqual(db['CONN_MAX_AGE'], 60)
        self.assertEqual(db['PORT'], '5432')

    def test_postgresql_incompleto_falla_en_vez_de_volver_a_sqlite(self):
        # Falta DB_PASSWORD y DB_HOST: debe fallar, no caer en SQLite en silencio.
        with self.assertRaises(KeyError):
            self._armar({'DB_ENGINE': 'postgresql', 'DB_NAME': 'r', 'DB_USER': 'u'})

    def test_motor_desconocido_falla(self):
        with self.assertRaises(ImproperlyConfigured):
            self._armar({'DB_ENGINE': 'oracle'})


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
