# caza-cupos-sh

Monitor headless de la oferta SIIAU para CUCEI con avisos por Telegram y ntfy.

## Despliegue inicial

```bash
cp .env.example .env
# Edita el token, chat ID y claves.
mkdir -p data
sudo chown 1000:1000 data
docker compose up -d --build
```

Verifica con `id -u` que el usuario del VPS sea 1000. Ubuntu suele usar `ubuntu` y Oracle Linux `opc`.
El volumen usa `:Z` para que Podman/Docker con SELinux pueda escribir de forma privada en `data/`.

## Actualizacion

```bash
git pull
docker compose up -d --build
```

Logs:

```bash
docker compose logs -f
```

## Healthchecks.io

1. Crea un check y copia su URL.
2. Pega la URL en `HEALTHCHECK_URL` dentro de `.env`.
3. Reinicia con `docker compose up -d --build`.

## Validar el parser

```bash
python -m app.main --once --dry-run
```

El modo dry-run consulta SIIAU una vez, imprime una tabla y no usa Telegram ni escribe estado.
