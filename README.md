# caza-cupos-sh

Monitor headless de la oferta SIIAU para CUCEI con avisos por Telegram y, opcionalmente, ntfy.

## Despliegue inicial

```bash
cp .env.example .env
nano .env
mkdir -p data
sudo chown -R 1000:1000 data
sudo podman compose run --rm caza-cupos-sh --once --dry-run
sudo podman compose up -d --build
```

Configura `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SIIAU_CICLO` y `SIIAU_CLAVES` en `.env`.
Protege ese archivo porque contiene secretos:

```bash
chmod 600 .env
```

El servicio Compose se llama `caza-cupos-sh`. En Oracle Linux con SELinux, el volumen `data/`
se monta con etiqueta privada (`:Z`). El contenedor corre con UID/GID `1000:1000`.
`podman compose` requiere un proveedor Compose instalado, por ejemplo `podman-compose`.

Si utilizas Docker Engine en lugar de Podman, sustituye `sudo podman compose` por `sudo docker compose`.

## Usar el bot en Telegram

Abre el chat privado con tu bot y envía `/start`. El bot solo responde al chat cuyo ID coincide
con `TELEGRAM_CHAT_ID`; otros chats se ignoran.

| Comando | Uso |
| --- | --- |
| `/start` | Confirma que el bot está activo y muestra los comandos principales. |
| `/help` | Muestra la ayuda breve. |
| `/status` | Muestra ciclo, claves, errores y el último chequeo exitoso; también lista NRC conocidos con DIS y marca objetivos o pausas. |
| `/check` | Ejecuta un ciclo inmediato. Tiene un cooldown de 10 segundos y avisa si ya hay otro ciclo en curso. |
| `/restart` | Reinicia la tarea de monitoreo y comienza un ciclo nuevo; conserva el estado y no reinicia el proceso del bot ni el contenedor. |
| `/list` | Muestra las claves vigiladas y los NRC marcados como objetivo. |
| `/watch <CLAVE>` | Agrega una clave. Ejemplo: `/watch V0726`. Su primera lectura establece la línea base y envía un resumen informativo. |
| `/watch <NRC>` | Marca como objetivo un NRC ya visto en una clave vigilada. Ejemplo: `/watch 262054`. |
| `/unwatch <CLAVE>` | Deja de vigilar la clave y elimina los NRC y estados asociados a ella. |
| `/unwatch <NRC>` | Quita la marca de objetivo; el NRC sigue siendo vigilado dentro de su clave. |
| `/pausa <CLAVE\|NRC> [horas]` | Pausa avisos indefinidamente si omites las horas, o por el número indicado. Ejemplos: `/pausa 262054` y `/pausa V0726 2`. |
| `/ok <CLAVE\|NRC> [horas]` | Alias de `/pausa`. |
| `/reanudar <CLAVE\|NRC>` | Quita la pausa. |
| `/test` | Envía una alerta de prueba por Telegram y también por ntfy si `NTFY_URL` está configurada. |

Las claves configuradas inicialmente en `SIIAU_CLAVES` se cargan al crear el estado por primera vez.
Para agregar más claves mientras corre el bot, usa `/watch`. Un NRC solo puede marcarse como objetivo
después de que el bot lo haya encontrado en una clave vigilada. La pausa suprime avisos, pero el
monitor sigue actualizando el estado.

## Operación

Ver estado y logs:

```bash
sudo podman compose ps
sudo podman compose logs -f caza-cupos-sh
```

Actualizar después de publicar cambios:

```bash
git pull
sudo podman compose up -d --build
```

Detener el servicio sin borrar el estado persistido:

```bash
sudo podman compose down
```

Los datos se guardan en `data/state.json`; no borres `data/` si quieres conservar las claves y el
estado observado.

Si el bot completo deja de responder, `/restart` no podrá ejecutarse. Desde la VPS puedes reiniciar
el contenedor sin borrar el estado:

```bash
sudo podman compose restart caza-cupos-sh
```

## Healthchecks.io

1. Crea un check con horario **Simple** y copia su Ping URL.
2. Pon la URL en `HEALTHCHECK_URL` dentro de `.env`.
3. Recrea el servicio para aplicar la configuración:

   ```bash
   sudo podman compose down
   sudo podman compose up -d
   ```

   Esto no elimina la carpeta `data/` ni el estado guardado.

El monitor envía un ping al final de un ciclo con al menos un registro válido.

## Validar el parser

En un entorno local con dependencias instaladas:

```bash
python -m app.main --once --dry-run
```

En el servidor, usa el servicio Compose y la configuración de `.env`:

```bash
sudo podman compose run --rm caza-cupos-sh --once --dry-run
```

El modo dry-run consulta SIIAU una vez e imprime los registros parseados; no envía alertas ni escribe estado.
