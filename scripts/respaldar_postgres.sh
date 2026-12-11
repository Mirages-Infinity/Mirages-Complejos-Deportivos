#!/bin/bash
# Respaldo mensual de la base PostgreSQL de recintosempedrado.cl (PythonAnywhere).
#
# PythonAnywhere solo programa tareas diarias u horarias. Por eso la tarea corre
# todos los dias y este script solo hace el respaldo si todavia no existe uno del
# mes en curso: en la practica sale el dia 1 de cada mes y, si ese dia falla,
# reintenta al dia siguiente.
#
# - Lee los datos de conexion del .env del proyecto en el momento de correr: la
#   clave de la base no se copia a ningun otro archivo.
# - Guarda los respaldos en ~/respaldos_recintos (solo legibles por el usuario).
# - Conserva los ultimos 12 respaldos y borra los mas antiguos.
#
# Uso:
#   respaldar_postgres.sh            respalda solo si falta el del mes en curso
#   respaldar_postgres.sh --forzar   respalda ahora mismo
#
# Restaurar en una base VACIA (con la clave de la base en la variable PGPASSWORD):
#   pg_restore -h HOST -p PUERTO -U USUARIO -d NOMBRE_BD --no-owner --exit-on-error ARCHIVO.dump

set -euo pipefail

ENV_FILE="${ENV_FILE:-$HOME/recintos/.env}"
DESTINO="${DESTINO:-$HOME/respaldos_recintos}"
MANTENER="${MANTENER:-12}"
LOG="$DESTINO/respaldo.log"

mkdir -p "$DESTINO"
chmod 700 "$DESTINO"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }

# Valor de una clave del .env, sin comillas ni saltos de linea de Windows.
valor() {
    { grep -E "^$1=" "$ENV_FILE" || true; } | head -n 1 | cut -d= -f2- | tr -d '\r' \
        | sed -E "s/^[\"']//; s/[\"']\$//"
}

# Los demas dias del mes no hay nada que hacer.
if [ "${1:-}" != "--forzar" ] && ls "$DESTINO"/recintos_"$(date +%Y-%m)"-*.dump > /dev/null 2>&1; then
    exit 0
fi

if [ "$(valor DB_ENGINE)" != "postgresql" ]; then
    log "ERROR: DB_ENGINE no es postgresql en $ENV_FILE; no hay base PostgreSQL que respaldar."
    exit 1
fi

HOST="$(valor DB_HOST)"
PUERTO="$(valor DB_PORT)"
PUERTO="${PUERTO:-5432}"
USUARIO="$(valor DB_USER)"
BD="$(valor DB_NAME)"
for dato in HOST USUARIO BD; do
    if [ -z "${!dato}" ]; then
        log "ERROR: falta DB_${dato/USUARIO/USER} en $ENV_FILE."
        exit 1
    fi
done
export PGPASSWORD="$(valor DB_PASSWORD)"

ARCHIVO="$DESTINO/recintos_$(date +%Y-%m-%d_%H%M).dump"
PARCIAL="$ARCHIVO.parcial"
trap 'rm -f "$PARCIAL"' EXIT

log "Iniciando respaldo de la base '$BD' en $HOST:$PUERTO ..."
if ! pg_dump -h "$HOST" -p "$PUERTO" -U "$USUARIO" -d "$BD" \
        --format=custom --compress=6 --file="$PARCIAL"; then
    log "ERROR: pg_dump fallo."
    exit 1
fi

# Comprobar que el archivo se puede leer antes de darlo por bueno.
if ! pg_restore --list "$PARCIAL" > /dev/null; then
    log "ERROR: el respaldo generado no es valido; se descarta."
    exit 1
fi

chmod 600 "$PARCIAL"
mv "$PARCIAL" "$ARCHIVO"
log "OK: $ARCHIVO ($(du -h "$ARCHIVO" | cut -f1))"

# Conservar solo los ultimos MANTENER respaldos.
ls -1t "$DESTINO"/recintos_*.dump 2> /dev/null | tail -n +"$((MANTENER + 1))" | while read -r viejo; do
    rm -f -- "$viejo"
    log "Borrado respaldo antiguo: $viejo"
done
