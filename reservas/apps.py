import threading
import time
import logging

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class ReservasConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'reservas'

    def ready(self):
        if _debe_iniciar_hilo():
            _iniciar_hilo_cancelacion()


def _es_servidor_desarrollo():
    """Devuelve True si estamos corriendo bajo 'manage.py runserver'."""
    import sys
    return 'runserver' in sys.argv


def _debe_iniciar_hilo():
    """Decide si este proceso debe correr el hilo de cancelacion automatica."""
    import os
    import sys
    # No durante las pruebas: el hilo abriria una conexion a la base de pruebas
    # y esta no se podria borrar al terminar (con PostgreSQL).
    if len(sys.argv) > 1 and sys.argv[1] == 'test':
        return False
    # Evitar arrancar el hilo dos veces en el dev server (RUN_MAIN lo marca)
    return os.environ.get('RUN_MAIN') == 'true' or not _es_servidor_desarrollo()


def _iniciar_hilo_cancelacion():
    hilo = threading.Thread(target=_bucle_cancelacion, daemon=True, name='cancelacion-bloqueos')
    hilo.start()
    logger.info('Hilo de cancelación automática de reservas iniciado.')


def _ciclo_cancelacion():
    """Una pasada de la cancelacion automatica, sin dejar conexiones abiertas."""
    from django.db import close_old_connections, connections

    close_old_connections()
    try:
        from reservas.management.commands.cancelar_reservas_bloqueadas import ejecutar_cancelacion
        canceladas = ejecutar_cancelacion()
        if canceladas:
            logger.info(f'Cancelación automática: {canceladas} reserva(s) cancelada(s).')
    except Exception:
        logger.exception('Error en el hilo de cancelación automática.')
    finally:
        # Este hilo no atiende peticiones web, asi que Django nunca le cierra la
        # conexion. Cerrarla en cada pasada evita dejarla abierta entre pasadas
        # y, con PostgreSQL, que quede rota para siempre si el servidor de base
        # de datos se reinicia.
        connections.close_all()


def _bucle_cancelacion():
    """Espera a que Django esté listo y luego corre cada 60 s."""
    # Pequeña espera inicial para que ORM y conexión a BD estén disponibles
    time.sleep(10)

    while True:
        _ciclo_cancelacion()
        time.sleep(60)
