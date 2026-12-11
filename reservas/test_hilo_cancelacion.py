import os
from unittest import mock

from django.db import connections
from django.test import SimpleTestCase

from reservas import apps


class DebeIniciarHiloTests(SimpleTestCase):
    def _decidir(self, argv, run_main=None):
        entorno = {} if run_main is None else {'RUN_MAIN': run_main}
        with mock.patch('sys.argv', argv), \
                mock.patch.dict(os.environ, entorno, clear=False):
            if run_main is None:
                os.environ.pop('RUN_MAIN', None)
            return apps._debe_iniciar_hilo()

    def test_no_arranca_al_correr_las_pruebas(self):
        self.assertFalse(self._decidir(['manage.py', 'test']))

    def test_arranca_bajo_un_servidor_wsgi(self):
        # uWSGI / gunicorn no pasan 'runserver' ni 'test' en argv
        self.assertTrue(self._decidir(['/usr/local/bin/uwsgi']))

    def test_runserver_solo_arranca_en_el_proceso_hijo(self):
        self.assertFalse(self._decidir(['manage.py', 'runserver']))
        self.assertTrue(self._decidir(['manage.py', 'runserver'], run_main='true'))


class CicloCancelacionTests(SimpleTestCase):
    def test_cierra_las_conexiones_aunque_la_cancelacion_falle(self):
        with mock.patch(
            'reservas.management.commands.cancelar_reservas_bloqueadas.ejecutar_cancelacion',
            side_effect=RuntimeError('fallo de prueba'),
        ), mock.patch.object(connections, 'close_all') as cerrar, \
                mock.patch('django.db.close_old_connections'):
            apps._ciclo_cancelacion()  # no debe propagar el error
        cerrar.assert_called_once()

    def test_cierra_las_conexiones_cuando_todo_sale_bien(self):
        with mock.patch(
            'reservas.management.commands.cancelar_reservas_bloqueadas.ejecutar_cancelacion',
            return_value=2,
        ) as ejecutar, mock.patch.object(connections, 'close_all') as cerrar, \
                mock.patch('django.db.close_old_connections'):
            apps._ciclo_cancelacion()
        ejecutar.assert_called_once()
        cerrar.assert_called_once()
