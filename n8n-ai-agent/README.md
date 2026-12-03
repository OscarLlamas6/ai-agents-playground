# n8n-ai-agent · Práctica de n8n: de un workflow sencillo a un agente de IA con memoria y conocimiento

Construyes en el editor de n8n, **desde cero**, un workflow que recibe una solicitud de soporte, la valida y responde; luego le añades un **agente de IA**; le das **memoria** (Valkey) y **conocimiento** (RAG sobre pgvector); y aprendes a **exportar e importar**. Todo **auto-hospedado** en tu máquina (Docker). Los datos son ficticios.

> La carpeta `workflows/` contiene las **soluciones**. Intenta construirlas antes de importarlas.

**Dos cosas en esta carpeta:** la práctica desde cero (este README, puerto 5679) y [`n8n-workflows/`](n8n-workflows), un flujo completo de **triaje de tickets con aprobación humana** ya construido, para la demostración (puerto 5678, con su propio README). Pueden estar encendidos a la vez.

## Qué se levanta

```
tu navegador ──► n8n (:5679) ──┬──► db         PostgreSQL: workflows, credenciales y ejecuciones de n8n
                 editor,       ├──► runners    ejecutan el código de los nodos Code y Code Tool
                 webhooks      ├──► pgvector   PostgreSQL + vector: los runbooks (RAG)
                               └──► valkey     la memoria de las conversaciones
                      └──────────► OpenAI      modelo y embeddings
```

| Servicio | Imagen | Para qué |
| --- | --- | --- |
| `n8n` | `n8nio/n8n:2.47.7` | La aplicación. Es el único que publica un puerto, y solo en `127.0.0.1` |
| `runners` | `n8nio/runners:2.47.7` | **Task runners externos**: el código que escribes se ejecuta fuera del proceso de n8n. Debe ser la misma versión que n8n |
| `db` | `postgres:17-alpine` | La base de n8n (en lugar del SQLite por defecto) |
| `pgvector` | `pgvector/pgvector:pg18` | Base vectorial del agente, **separada** de la de n8n |
| `valkey` | `valkey/valkey:9.0.2` | Compatible con Redis: memoria del agente con caducidad |

¿Por qué separar? La base de la plataforma (n8n) y los datos del agente tienen dueños, copias de seguridad y riesgos distintos.

## Requisitos

- Docker con Compose (abierto y corriendo), `curl` y `python3`. Opcional: [Task](https://taskfile.dev).
- Varios GB libres en disco para las imágenes (la primera descarga tarda: hazla antes).
- Para los ejercicios 2, 3 y 4: una llave de OpenAI (cada mensaje cuesta centavos; el 4 usa además *embeddings*).

## 0. Levantar el stack

```bash
cd ai-agents-playground/n8n-ai-agent
cp .env.example .env          # pon tu OPENAI_API_KEY; cambia las claves ANTES del primer arranque
docker compose pull           # una sola vez
docker compose up -d --wait   # o: task up
docker compose ps             # db, n8n, pgvector y valkey en healthy; runners arriba
```

Abre **http://localhost:5679** y crea la **cuenta del propietario** (correo y contraseña locales). La primera persona que entra es dueña de la instancia. Después:

```bash
task credentials              # o: python3 scripts/seed_credentials.py
```

Crea en n8n tres credenciales leyendo tu `.env`, sin imprimir llaves: **S12 OpenAI**, **S12 Valkey** y **S12 pgvector**.

## 1. Un workflow sencillo: webhook → validar → responder

Los nombres de los botones están en inglés, como en el editor; pueden variar un poco entre versiones.

1. **Create workflow** y ponle nombre: «Soporte básico».
2. **Add first step → On webhook call**. Configura: *HTTP Method* `POST`, *Path* `soporte`, *Respond* **Using 'Respond to Webhook' node**. Renombra el nodo a **Recibir solicitud**.
3. Pulsa **Listen for test event** y, en una terminal:
   ```bash
   task send:test          # o: curl -X POST http://localhost:5679/webhook-test/soporte -H "content-type: application/json" --data @data/solicitud_valida.json
   ```
   El nodo muestra lo que llegó. **Observa los datos:** el cuerpo está en `body` (`body.usuario`, `body.problema`).
4. Añade un nodo **IF** (**¿Solicitud válida?**) con dos condiciones unidas con **AND**, de tipo *String → is not empty*: `{{ $json.body.usuario }}` y `{{ $json.body.problema }}`. En las opciones del nodo, usa validación de tipos **flexible** (*Less strict*), para que un campo ausente cuente como vacío en vez de dar error.
5. Salida **true**: nodo **Edit Fields (Set)** (**Armar respuesta**) con `estado` = `recibida` y `mensaje` = `Hola {{ $json.body.usuario }}, registramos: {{ $json.body.problema }}`.
6. Después: **Respond to Webhook** (**Responder 200**): *Respond With* **JSON**, *Response Body* `{{ JSON.stringify($json) }}`, *Response Code* `200`.
7. Salida **false**: otro **Respond to Webhook** (**Responder 400**): JSON `{{ JSON.stringify({ estado: 'rechazada', error: 'Faltan usuario y problema' }) }}`, código `400`.
8. Vuelve a probar con **Listen for test event** + `task send:test`. Luego **Publish** (publicar) el workflow.
9. Con el workflow publicado se usa la URL de **producción** (sin `-test`):
   ```bash
   task send              # 200 {"estado":"recibida","mensaje":"Hola Ana, ..."}
   task send:invalid      # 400 {"estado":"rechazada", ...}
   ```
10. Abre la pestaña **Executions**: cada corrida guarda qué entró y qué salió en cada nodo.

**Ideas que se aprenden aquí:** disparador, items y expresiones, ramas, URL de prueba frente a producción, y ejecuciones.

## 2. El mismo flujo, con un agente de IA

1. **Duplica** el workflow (menú `⋯` → *Duplicate*), ponle «Soporte con agente» y cambia el *Path* del webhook a `soporte-ia`.
2. En la rama **true**, sustituye *Armar respuesta* por un nodo **AI Agent** (**Agente de soporte**): *Source for Prompt* **Define below**, texto `{{ $json.body.usuario }} reporta: {{ $json.body.problema }}`. En *Options → System Message*:
   > Eres el asistente de la mesa de ayuda de TI de una empresa ficticia. Responde en español, breve y claro. Usa la herramienta estado_servicio para saber cómo está un servicio; no inventes estados. No ejecutas cambios: solo informas y recomiendas.
3. Conecta al agente un **OpenAI Chat Model** (**Modelo**): elige la credencial **S12 OpenAI** y un modelo disponible en tu cuenta.
4. Conecta como herramienta un **Code Tool** (**estado_servicio**), con *Description* `Consulta el estado actual de un servicio de TI. Entrada: nombre del servicio en minúsculas (vpn, correo, erp, wiki).` y este código:
   ```javascript
   const ESTADOS = {
     vpn: 'degradado: 0 túneles activos desde las 08:15',
     correo: 'operativo, con retraso de entrega de 5 minutos',
     erp: 'operativo',
     wiki: 'operativo, respuesta lenta',
   };
   const s = String(query).toLowerCase().trim();
   const clave = Object.keys(ESTADOS).find((k) => s.includes(k));
   return clave ? `${clave}: ${ESTADOS[clave]}` : `Servicio desconocido: ${s}. Conocidos: ${Object.keys(ESTADOS).join(', ')}`;
   ```
   **El nombre del nodo es el nombre de la herramienta** que ve el modelo. Este código se ejecuta en el contenedor `runners`.
5. En **Responder 200** usa `{{ JSON.stringify({ estado: 'respondida', respuesta: $json.output }) }}`. Publica y prueba:
   ```bash
   task send -- soporte-ia
   ```
6. Abre la ejecución y mira las llamadas: el modelo **pide** `estado_servicio`, n8n la **ejecuta**, y el resultado vuelve al modelo.

## 3. Chat con memoria simple (extra)

Workflow nuevo: **Chat Trigger** → **AI Agent** con el mismo modelo y herramienta, más una **Simple Memory** (ventana de 8). Abre **Chat** en el editor y pregunta «¿Cómo está la VPN?» y luego «¿Y desde cuándo?». La memoria recuerda de qué hablabas, pero vive **en el proceso**: se pierde al reiniciar y no sirve con varias instancias. El ejercicio 4 lo resuelve.

## 4. Memoria en Valkey y conocimiento en pgvector (RAG)

Dos workflows. Puedes construirlos o importarlos con `task import:rag` (necesita antes `task credentials`), que no toca los que hiciste a mano.

### 4a. Cargar los runbooks (workflow `04`)

`Webhook /cargar-runbooks` → **Postgres** (vacía la tabla) → **Code** (4 runbooks ficticios) → **Postgres PGVector Store** en modo *Insert Documents*, con dos sub-nodos: **Default Data Loader** (el texto, con el título como metadato) y **Embeddings OpenAI** (`text-embedding-3-small`) → **Respond to Webhook**.

```bash
task rag:load      # 200 {"estado":"cargado","runbooks":4}
task rag:show      # las 4 filas: título, texto y 1536 dimensiones
```

Cargar dos veces **no duplica**, porque primero se vacía la tabla.

### 4b. Agente con memoria y búsqueda (workflow `05`)

El flujo del ejercicio 2, en la ruta `soporte-memoria`, con dos piezas más conectadas al agente:

- **Redis Chat Memory** (funciona con Valkey): credencial **S12 Valkey**, *Session ID* = *Define below*, clave `{{ $json.body.session_id }}`, caducidad `86400` s, ventana de 8.
- **Postgres PGVector Store** en modo *Retrieve Documents (As Tool)*, llamado **buscar_runbook**, con los mismos **Embeddings** y la misma tabla `runbooks`.

```bash
task memory:ask        # "La VPN no conecta desde esta mañana"  (session_id ana-001)
task memory:followup   # "¿Y qué pasos sigo?"  : no repite el problema; la memoria lo sabe
task memory:show       # las conversaciones en Valkey: sesión, caducidad y mensajes
```

Prueba esto: `docker compose restart n8n` y vuelve a hacer `task memory:followup`. **La conversación sigue ahí**, porque no vive en n8n. Y cambia el `session_id` en `data/memoria_2.json`: es otra conversación y el agente no sabe de qué hablas.

**Para entender el RAG:** abre la ejecución y mira qué devolvió `buscar_runbook`. El modelo no «sabe» los pasos: los recupera de pgvector por similitud y responde con ellos.

## 5. Exportar e importar

**Desde el editor.** Menú `⋯` → **Download**: baja el JSON del workflow. Para importarlo: crea un workflow vacío → menú `⋯` → **Import from File**.

**Desde la línea de comandos** (todos a la vez):

```bash
task export          # deja un JSON por workflow en ./export
task import          # importa TODAS las soluciones de ./workflows, publica las de webhook y reinicia
task import:rag      # importa y publica solo la 04 y la 05
```

Dos workflows publicados no pueden usar la misma ruta de webhook. Si ya publicaste tus versiones de `soporte` o `soporte-ia`, `task import` falla con *There is a conflict with one of the webhooks*: despublica las tuyas antes, o usa `task import:rag`.

Equivale a `docker compose exec n8n n8n export:workflow --all --separate --output=/tmp/export` y `docker compose exec n8n n8n import:workflow --separate --input=/import/workflows`.

Fíjate en el JSON: es una lista de nodos y un mapa de conexiones, **sin secretos** (las credenciales van por identificador y nombre). Por eso se puede guardar en Git. En otra instancia hay que crear las credenciales (aquí, `task credentials`) o elegirlas en cada nodo.

## Mirar dentro

```bash
task logs -- runners     # el contenedor que ejecuta tu código
task rag:show            # la base vectorial
task memory:show         # la memoria en Valkey
```

## Apagar

```bash
docker compose down       # o: task down   (conserva cuenta, credenciales, workflows, runbooks y memoria)
docker compose down -v    # o: task reset  (borra todo)
```

## Si algo falla

| Síntoma | Causa y solución |
| --- | --- |
| `404` al llamar a `/webhook/...` | El workflow no está **publicado**, o la ruta no es esa. Tras importar por CLI hay que publicar y reiniciar (las tareas de importación ya lo hacen) |
| *There is a conflict with one of the webhooks* | Otro workflow publicado usa esa ruta: despublícalo y repite, o usa `task import:rag` |
| `404` en `/webhook-test/...` | El editor no está escuchando: pulsa **Listen for test event** justo antes |
| La petición se queda colgada y hay un nodo Code | El contenedor `runners` no está en marcha: `docker compose ps`, `task logs -- runners` |
| «Credential ... does not exist» o nodo sin credencial | Ejecuta `task credentials` |
| El agente o la carga fallan al llamar a OpenAI | Falta `OPENAI_API_KEY` en `.env` (repite `task credentials`) o el modelo no existe en tu cuenta |
| `relation "runbooks" does not exist` | No se han cargado los runbooks: `task rag:load` |
| El IF da error de tipos | Usa validación flexible (*Less strict*) en el nodo |
| Cambiaste una contraseña en `.env` y ya no conecta | Quedó grabada en el volumen: `task reset` y vuelve a empezar |
| El puerto 5679 está ocupado | Cambia el puerto en `docker-compose.yml` y en `N8N_WEBHOOK_URL` |

## En producción faltaría

HTTPS con un proxy inverso, autenticación en los webhooks (estos no tienen), contraseñas gestionadas como secretos, copias de seguridad de las dos bases **y** de la clave de cifrado, límites de recursos y de tasa, y una política de retención para la memoria y las ejecuciones (guardan lo que escriben los usuarios).

## Qué está comprobado

Con n8n 2.47.7 y un **modelo falso** (sin OpenAI): el stack completo arranca; los runners se registran y, sin ellos, el nodo Code no termina; `task credentials`, `import` e `import:rag`; los workflows 1, 2, 4 y 5 de punta a punta; la carga no duplica; la memoria queda en Valkey con caducidad y sobrevive a reiniciar n8n; la búsqueda en pgvector responde. **Sin comprobar:** los workflows con OpenAI real (incluida la calidad de la búsqueda), el workflow 3 (chat) en el editor y los pasos manuales en la interfaz (los nombres de botones pueden variar).
