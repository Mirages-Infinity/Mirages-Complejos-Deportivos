import hashlib
import hmac
import json
import os
import subprocess
import sys
import threading
import time

import requests
from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST


# Unica rama que se despliega en produccion (el servidor tiene main en el disco).
RAMA_PRODUCCION = 'refs/heads/main'


def service_worker(request):
    """Sirve el service worker en la raiz (/sw.js) para que su alcance
    cubra todo el sitio y no solo /static/, que es donde vive el archivo."""
    sw_path = settings.BASE_DIR / 'static' / 'sw.js'
    with open(sw_path, 'r', encoding='utf-8') as f:
        contenido = f.read()
    response = HttpResponse(contenido, content_type='application/javascript')
    response['Service-Worker-Allowed'] = '/'
    return response


def _python_del_entorno():
    """Ruta del Python del entorno virtual con el que corre la app.

    Bajo uWSGI (PythonAnywhere) sys.executable apunta al binario de uwsgi y no a
    Python, asi que ejecutar [sys.executable, 'manage.py', ...] falla con
    "unrecognized option". sys.prefix, en cambio, apunta al entorno virtual."""
    for ruta in (
        os.path.join(sys.prefix, 'bin', 'python'),
        os.path.join(sys.prefix, 'Scripts', 'python.exe'),
    ):
        if os.path.isfile(ruta):
            return ruta
    return sys.executable


def _recargar_app():
    """Pide la recarga de la app. Se llama en un hilo aparte y con una
    pequena espera: recargar reinicia el propio proceso que la pide, asi
    que si se hace de forma sincrona dentro de la vista, el proceso muere
    a mitad de la respuesta y GitHub ve un 502 aunque todo haya salido bien."""
    time.sleep(2)

    # Intento 1 (preferido): API oficial de PythonAnywhere. El proceso de la
    # app web corre en un entorno restringido que normalmente no puede
    # tocar archivos fuera de su propio proyecto, asi que esta es la forma
    # confiable de pedir la recarga.
    if settings.PYTHONANYWHERE_API_TOKEN and settings.PYTHONANYWHERE_USERNAME:
        api_url = (
            f'https://www.pythonanywhere.com/api/v0/user/'
            f'{settings.PYTHONANYWHERE_USERNAME}/webapps/{settings.WSGI_RELOAD_DOMAIN}/reload/'
        )
        try:
            resp = requests.post(
                api_url,
                headers={'Authorization': f'Token {settings.PYTHONANYWHERE_API_TOKEN}'},
                timeout=30,
            )
            if resp.status_code == 200:
                return
        except requests.RequestException:
            pass

    # Intento 2 (respaldo, puede no tener permisos): tocar el archivo WSGI.
    wsgi_file = settings.WSGI_RELOAD_FILE
    if wsgi_file and os.path.exists(wsgi_file):
        try:
            os.utime(wsgi_file, None)
        except OSError:
            pass


@csrf_exempt
@require_POST
def deploy_webhook(request):
    """Recibe el webhook de push de GitHub, hace git pull, migra la base, recolecta estaticos y recarga la app."""
    secret = settings.GITHUB_WEBHOOK_SECRET
    if not secret:
        return HttpResponseForbidden('Webhook no configurado en el servidor')

    signature = request.headers.get('X-Hub-Signature-256', '')
    expected = 'sha256=' + hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return HttpResponseForbidden('Firma invalida')

    # Solo la rama main va a produccion. Los push a cualquier otra rama (por
    # ejemplo copia-main, donde se trabaja) se ignoran: el servidor solo hace
    # pull de main, asi que desplegar no cambiaria nada y solo recargaria la app.
    if request.headers.get('X-GitHub-Event') == 'push':
        try:
            rama = json.loads(request.body or b'{}').get('ref')
        except (ValueError, AttributeError):
            rama = None
        if rama is not None and rama != RAMA_PRODUCCION:
            return JsonResponse({
                'ok': True,
                'ignored': True,
                'reason': f'Solo se despliega {RAMA_PRODUCCION}',
                'ref': rama,
            })

    pull = subprocess.run(
        ['git', 'pull'],
        cwd=settings.BASE_DIR,
        capture_output=True,
        text=True,
        timeout=60,
    )

    # Si una migracion falla no se recarga la app: asi sigue corriendo el codigo
    # anterior, que es consistente con la base de datos, y el error queda visible
    # en la respuesta de la entrega en GitHub.
    migrate = None
    if pull.returncode == 0:
        migrate = subprocess.run(
            [_python_del_entorno(), 'manage.py', 'migrate', '--noinput'],
            cwd=settings.BASE_DIR,
            capture_output=True,
            text=True,
            timeout=120,
        )

    collectstatic = None
    if migrate is not None and migrate.returncode == 0:
        collectstatic = subprocess.run(
            [_python_del_entorno(), 'manage.py', 'collectstatic', '--noinput'],
            cwd=settings.BASE_DIR,
            capture_output=True,
            text=True,
            timeout=60,
        )

    reload_scheduled = migrate is not None and migrate.returncode == 0
    if reload_scheduled:
        threading.Thread(target=_recargar_app, daemon=True).start()

    return JsonResponse({
        'ok': reload_scheduled and collectstatic.returncode == 0,
        'reload_scheduled': reload_scheduled,
        'pull_stdout': pull.stdout,
        'pull_stderr': pull.stderr,
        'migrate_stdout': migrate.stdout if migrate else None,
        'migrate_stderr': migrate.stderr if migrate else None,
        'collectstatic_stdout': collectstatic.stdout if collectstatic else None,
        'collectstatic_stderr': collectstatic.stderr if collectstatic else None,
    })
