import subprocess
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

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
