# n8n-ai-agent · Práctica de n8n: de un workflow sencillo a un agente de IA con memoria y conocimiento

Construyes en el editor de n8n, **desde cero**, un workflow que recibe una solicitud de soporte, la valida y responde; luego le añades un **agente de IA**; le das **memoria** (Valkey) y **conocimiento** (RAG sobre pgvector); y aprendes a **exportar e importar**. Todo **auto-hospedado** en tu máquina (Docker). Los datos son ficticios.

> La carpeta `workflows/` contiene las **soluciones**. Intenta construirlas antes de importarlas.

**Dos cosas en la misma instancia (puerto 5679):** la práctica desde cero (secciones 1 a 5) y el **triaje de tickets con aprobación humana**, ya construido, para la demostración ([sección 6](#6-triaje-de-tickets-con-aprobación-humana-demostración)).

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

## Antes de construir: cómo se usa el editor

- **Comandos:** ejecútalos dentro de `ai-agents-playground/n8n-ai-agent`.
- **Si ya importaste las soluciones** (`task import`), sus rutas están ocupadas y no podrás publicar las tuyas. Despublica en el editor las que empiezan por «S12», o empieza en blanco: `task reset` (borra todo), `task up`, crea la cuenta y `task credentials`.
- **Añadir un nodo:** pulsa el **+** a la derecha del nodo anterior y escribe el tipo en el buscador (la columna *Tipo de nodo* de cada paso).
- **Configurar un nodo:** doble clic. Para volver al lienzo, cierra el panel.
- **Renombrar:** clic en el nombre, arriba del panel. Escribe los nombres **exactamente** como aquí: las expresiones y el agente los usan.
- **Expresiones:** todo valor con `{{ }}` se escribe con el campo en modo **Expression** (selector *Fixed / Expression* del campo). En *Fixed* se envía como texto literal.
- **Sub-nodos** (modelo, memoria, herramientas): se añaden con los **+** que cuelgan **debajo** del nodo principal.
- Los nombres de botones y campos están en inglés, como en el editor.

## 1. Un workflow sencillo: webhook → validar → responder

```
Recibir solicitud ──► ¿Solicitud válida? ──true──► Armar respuesta ──► Responder 200
    (Webhook)               (If)         └─false─► Responder 400
```

### 1.1 Crear el workflow y el disparador

1. **Create workflow** y ponle nombre: «Soporte básico».
2. **Add first step** → **On webhook call**. Renombra el nodo a **Recibir solicitud**.

| Campo | Valor |
| --- | --- |
| *HTTP Method* | `POST` |
| *Path* | `soporte` |
| *Authentication* | `None` |
| *Respond* | **Immediately** (el valor inicial; lo cambiarás en el paso 6) |

3. Pulsa **Listen for test event** y, en la terminal:
   ```bash
   task send:test          # o: curl -X POST http://localhost:5679/webhook-test/soporte -H "content-type: application/json" --data @data/solicitud_valida.json
   ```
   El panel de salida muestra lo que llegó. **Observa los datos:** lo que enviaste está dentro de `body` (`body.usuario`, `body.problema`). Cada *Listen* atiende **una** petición. La terminal recibe un `200` genérico: n8n responde de inmediato, sin validar nada. Eso lo vamos a controlar nosotros.

### 1.2 Validar la solicitud

4. Después del webhook añade un nodo. Tipo de nodo: **If**. Nombre: **¿Solicitud válida?**

| Campo | Valor |
| --- | --- |
| *Conditions*, primera: valor izquierdo | `{{ $json.body.usuario }}` (Expression) |
| Operador | *String* → **is not empty** |
| **Add condition**, segunda: valor izquierdo | `{{ $json.body.problema }}` (Expression) |
| Operador | *String* → **is not empty** |
| Unión entre condiciones | **AND** |
| *Convert types where required* | activado (así un campo ausente cuenta como vacío y no da error) |

El nodo tiene **dos salidas**: **true** (arriba) y **false** (abajo).

### 1.3 Camino correcto (salida true)

5. En el **+** de la salida **true**. Tipo de nodo: **Edit Fields (Set)**. Nombre: **Armar respuesta**. *Mode*: **Manual Mapping**. En *Fields to Set* añade dos campos:

| Nombre | Tipo | Valor |
| --- | --- | --- |
| `estado` | String | `recibida` |
| `mensaje` | String | `Hola {{ $json.body.usuario }}, registramos: {{ $json.body.problema }}` (Expression) |

6. Vuelve a **Recibir solicitud** y cambia *Respond* a **Using 'Respond to Webhook' Node**. (No se puso antes porque n8n rechaza la petición con *No Respond to Webhook node found* si ese nodo aún no existe.) Después, a continuación de *Armar respuesta*, añade el tipo de nodo **Respond to Webhook**. Nombre: **Responder 200**.

| Campo | Valor |
| --- | --- |
| *Respond With* | **JSON** |
| *Response Body* | `{{ JSON.stringify($json) }}` (Expression) |
| *Options* → **Add option** → *Response Code* | `200` |

### 1.4 Camino de error (salida false)

7. En el **+** de la salida **false**, otro **Respond to Webhook**. Nombre: **Responder 400**.

| Campo | Valor |
| --- | --- |
| *Respond With* | **JSON** |
| *Response Body* | `{{ JSON.stringify({ estado: 'rechazada', error: 'Faltan usuario y problema' }) }}` (Expression) |
| *Options* → *Response Code* | `400` |

### 1.5 Probar y publicar

8. En el lienzo, pulsa de nuevo para escuchar el evento de prueba y repite `task send:test`. Los nodos recorridos se marcan en verde y la terminal muestra el `200`.
9. **Publish**. Publicado, se usa la URL de **producción** (sin `-test`):
   ```bash
   task send              # 200 {"estado":"recibida","mensaje":"Hola Ana, registramos: ..."}
   task send:invalid      # 400 {"estado":"rechazada", ...}
   ```
10. Abre la pestaña **Executions**: cada corrida guarda qué entró y qué salió en cada nodo.

Si cambias algo después, **vuelve a publicar**: producción usa la última versión publicada.

**Ideas que se aprenden aquí:** disparador, items y expresiones, ramas, URL de prueba frente a producción, y ejecuciones.

## 2. El mismo flujo, con un agente de IA

```
Recibir solicitud ─► ¿Solicitud válida? ─true─► Agente de soporte ─► Responder 200
                                        └false─► Responder 400        ▲ debajo: Modelo, estado_servicio
```

1. **Duplica** el workflow (menú `⋯` → **Duplicate**) y ponle «Soporte con agente».
2. En **Recibir solicitud** cambia *Path* a `soporte-ia`.
3. Borra **Armar respuesta**. En la salida **true** del If añade el nodo **AI Agent**, nómbralo **Agente de soporte** y conecta su salida a **Responder 200**.

| Campo | Valor |
| --- | --- |
| *Source for Prompt (User Message)* | **Define below** |
| *Prompt (User Message)* | `{{ $json.body.usuario }} reporta: {{ $json.body.problema }}` (Expression) |
| *Options* → **Add Option** → *System Message* | el texto de abajo |
| *Options* → **Add Option** → *Max Iterations* | `5` |

```
Eres el asistente de la mesa de ayuda de TI de una empresa ficticia. Responde en español, breve y claro. Usa la herramienta estado_servicio para saber cómo está un servicio; no inventes estados. Si no puedes resolverlo, di qué información falta. No ejecutas cambios: solo informas y recomiendas.
```

4. **El modelo.** Pulsa el **+** de **Chat Model**, bajo el agente. Tipo de nodo: **OpenAI Chat Model**. Nombre: **Modelo**.

| Campo | Valor |
| --- | --- |
| *Credential to connect with* | **S12 OpenAI** |
| *Model* | `gpt-6-luna` (elígelo de la lista o escríbelo por ID; si tu cuenta no lo tiene, usa otro disponible) |
| *Use Responses API* | **activado** (con `gpt-6-luna`, las herramientas solo funcionan así) |
| *Options* | ninguna; no añadas *Sampling Temperature* |

5. **La herramienta.** Pulsa el **+** de **Tool**. Tipo de nodo: **Code Tool**. Nombre: **estado_servicio**. **El nombre del nodo es el nombre de la herramienta** que ve el modelo.

| Campo | Valor |
| --- | --- |
| *Description* | `Consulta el estado actual de un servicio de TI. Entrada: nombre del servicio en minúsculas (vpn, correo, erp, wiki).` |
| *Language* | **JavaScript** |
| *JavaScript* | el código de abajo (borra el de ejemplo) |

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

`query` es el texto que el modelo envía a la herramienta. El código se ejecuta en el contenedor `runners`.

6. En **Responder 200** cambia *Response Body* por (Expression):
   ```
   {{ JSON.stringify({ estado: 'respondida', respuesta: $json.output }) }}
   ```
7. **Publish** y prueba:
   ```bash
   task send -- soporte-ia      # 200 {"estado":"respondida","respuesta":"..."}
   ```
8. Abre la ejecución y mira las llamadas: el modelo **pide** `estado_servicio`, n8n la **ejecuta**, y el resultado vuelve al modelo.

## 3. Chat con memoria simple (extra)

1. **Create workflow**: «Chat con memoria». **Add first step** → **On chat message** (nodo *Chat Trigger*).
2. Añade un **AI Agent**. Deja *Source for Prompt* en **Connected Chat Trigger Node** y pon el mismo *System Message* del ejercicio 2.
3. Bajo el agente conecta el mismo **OpenAI Chat Model** y el mismo **Code Tool** `estado_servicio`.
4. En el **+** de **Memory** añade **Simple Memory**: *Session ID* = **Connected Chat Trigger Node**, *Context Window Length* = `8`.
5. Abre **Chat** en el editor y pregunta «¿Cómo está la VPN?» y luego «¿Y desde cuándo?».

La memoria recuerda de qué hablabas, pero vive **en el proceso**: se pierde al reiniciar y no sirve con varias instancias. El ejercicio 4 lo resuelve.

## 4. Memoria en Valkey y conocimiento en pgvector (RAG)

Dos workflows. Puedes **importarlos** con `task import:rag` (necesita antes `task credentials`; no toca los que hiciste a mano) o **construirlos** con los pasos de abajo. Elige una de las dos cosas: ambas usan las mismas rutas.

### 4a. Cargar los runbooks (workflow `04`)

```
Cargar ─► Vaciar tabla ─► Preparar runbooks ─► Guardar en pgvector ─► Responder
(Webhook)  (Postgres)          (Code)           ▲ debajo: Documentos, Embeddings
```

| Nombre | Tipo de nodo | Configuración |
| --- | --- | --- |
| **Cargar** | Webhook | *HTTP Method* `POST` · *Path* `cargar-runbooks` · *Respond* **Using 'Respond to Webhook' Node** |
| **Vaciar tabla** | Postgres | Credencial **S12 pgvector** · *Operation* **Execute Query** · *Query* `DROP TABLE IF EXISTS runbooks;` |
| **Preparar runbooks** | Code | *Mode* **Run Once for All Items** · *Language* **JavaScript** · código de abajo |
| **Guardar en pgvector** | Postgres PGVector Store | Credencial **S12 pgvector** · *Operation Mode* **Insert Documents** · *Table Name* `runbooks` |
| **Documentos** | Default Data Loader (sub-nodo **Document**) | *Type of Data* **JSON** · *Mode* **Load Specific Data** · *Data* `{{ $json.texto }}` · *Options* → *Metadata*: nombre `titulo`, valor `{{ $json.titulo }}` |
| **Embeddings** | Embeddings OpenAI (sub-nodo **Embedding**) | Credencial **S12 OpenAI** · *Model* `text-embedding-3-small` |
| **Responder** | Respond to Webhook | *Respond With* **JSON** · *Response Body* (abajo) · *Response Code* `200` |

Código de **Preparar runbooks**:

```javascript
const runbooks = [
  { titulo: 'VPN sin conexión', texto: 'VPN sin conexión: 1) verificar el estado del servicio vpn; 2) pedir al usuario reiniciar el cliente VPN; 3) si hay 0 túneles activos, escalar a redes: se reinicia el concentrador vpn-gw-01 con aprobación.' },
  { titulo: 'Correo con retraso', texto: 'Correo con retraso de entrega: revisar la cola de mensajes; si supera 500 mensajes, escalar a mensajería. Avisar a los usuarios que no reenvíen.' },
  { titulo: 'Contraseña olvidada', texto: 'Contraseña olvidada: el usuario la restablece en el portal de autoservicio; si la cuenta está bloqueada, la mesa de ayuda la desbloquea tras verificar identidad.' },
  { titulo: 'Wiki lenta', texto: 'Wiki lenta: suele deberse a la indexación nocturna; si persiste en horario laboral, abrir un ticket a plataforma.' },
];
return runbooks.map((r) => ({ json: r }));
```

*Response Body* de **Responder** (Expression):

```
{{ JSON.stringify({ estado: 'cargado', runbooks: $('Preparar runbooks').all().length }) }}
```

**Publish** y ejecuta:

```bash
task rag:load      # 200 {"estado":"cargado","runbooks":4}
task rag:show      # las 4 filas: título, texto y 1536 dimensiones
```

Cargar dos veces **no duplica**, porque primero se borra la tabla.

### 4b. Agente con memoria y búsqueda (workflow `05`)

Duplica «Soporte con agente», ponle «Soporte con memoria y RAG» y haz estos cambios:

1. **Recibir solicitud:** *Path* `soporte-memoria`.
2. **¿Solicitud válida?:** añade una tercera condición, `{{ $json.body.session_id }}` *is not empty*.
3. **Agente de soporte:** *Prompt* `{{ $json.body.usuario }} dice: {{ $json.body.problema }}`, *Max Iterations* `6`, y añade al final del *System Message*:
   ```
   Antes de recomendar pasos, busca en los runbooks con la herramienta buscar_runbook y basa tu recomendación en ellos; si no hay un runbook aplicable, dilo.
   ```
4. **Memoria** (+ de **Memory**). Tipo de nodo: **Redis Chat Memory** (funciona con Valkey). Nombre: **Memoria en Valkey**.

| Campo | Valor |
| --- | --- |
| *Credential to connect with* | **S12 Valkey** |
| *Session ID* | **Define below** |
| *Key* | `{{ $json.body.session_id }}` (Expression) |
| *Session Time To Live* | `86400` (segundos: un día) |
| *Context Window Length* | `8` |

5. **Búsqueda** (otro **+** de **Tool**). Tipo de nodo: **Postgres PGVector Store**. Nombre: **buscar_runbook**.

| Campo | Valor |
| --- | --- |
| *Credential to connect with* | **S12 pgvector** |
| *Operation Mode* | **Retrieve Documents (As Tool for AI Agent)** |
| *Description* | `Busca en los runbooks de operaciones los pasos para resolver un problema de TI.` |
| *Table Name* | `runbooks` |
| *Limit* | `2` |

6. Bajo **buscar_runbook**, en el **+** de **Embedding**, añade **Embeddings OpenAI** (**Embeddings**) con el **mismo modelo** que en la carga: `text-embedding-3-small`.
7. **Responder 200**, *Response Body* (Expression):
   ```
   {{ JSON.stringify({ estado: 'respondida', session_id: $('Recibir solicitud').first().json.body.session_id, respuesta: $json.output }) }}
   ```
8. **Responder 400**, *Response Body* (Expression):
   ```
   {{ JSON.stringify({ estado: 'rechazada', error: 'Faltan session_id, usuario o problema' }) }}
   ```

**Publish** y prueba (con los runbooks ya cargados):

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

## 6. Triaje de tickets con aprobación humana (demostración)

Siete workflows ya construidos, en [`workflows/triaje/`](workflows/triaje), que se cargan **en la misma instancia**. Todos los datos son ficticios y los "sistemas externos" (CMDB, chat, bitácora) se simulan dentro de n8n. En modo `simulado` corren **sin llaves ni modelo**.

```
POST /webhook/tickets (con llave) ─► validar ─► 202 enseguida ─► clasificar ─► CMDB (sub-workflow) ─► prioridad ─► ¿severidad?
   crítica / alta ─► agente que PROPONE ─► APRUEBA una persona (formulario, 30 min) ─► ejecuta en dry-run ─► audita
   media / baja   ─► respuesta automática ─► audita
```

**Idea de diseño:** el agente no tiene herramientas de escritura. La acción la ejecuta el flujo, solo tras una decisión humana, en `dry_run`, dentro de una lista blanca verificada en código.

| Workflow | Qué es |
| --- | --- |
| `01-agente-chat` | Agente de chat con memoria, `estado_servicio`, `buscar_runbook` y MCP Client Tool (desactivado). Necesita modelo |
| `02-triaje-tickets` | El flujo principal |
| `03-sub-enriquecer-ticket` | Sub-workflow: consulta la CMDB con reintentos |
| `04-sub-buscar-runbook` | Sub-workflow que busca runbooks; también es herramienta del agente |
| `05-error-workflow` | Avisa cuando otro workflow falla |
| `06-servicios-simulados` | CMDB y bitácora ficticias |
| `07-servidor-mcp` | MCP Server Trigger en `/mcp/s12-mcp`, con la cabecera `X-API-Key` |

```bash
task credentials                       # si aún no lo hiciste
task triage:import                     # importa y publica los 7 y reinicia n8n
task triage:clear                      # limpia la bitácora
task triage:send                       # ticket 01_critico_vpn: responde 202
task triage:log                        # la notificación trae url_aprobacion: ábrela y aprueba o rechaza
task triage:log                        # acción en dry-run, notificación final y auditoría
task triage:send -- 05_inyeccion       # otro ticket de data/tickets/
task triage:log -- error               # solo las entradas de un tipo
```

| Ticket | Qué demuestra | Resultado en modo `simulado` |
| --- | --- | --- |
| `01_critico_vpn` | Camino completo | Tras aprobar: `ejecutada_dry_run` |
| `02_alto_correo` | Rechazo | `rechazada`, sin acción |
| `03_media_wiki_lenta` | Rama media | `resuelto_automatico` |
| `04_bajo_contrasena` | Rama baja, sin host | `resuelto_automatico` |
| `05_inyeccion` | Texto malicioso | Propone la acción del runbook y pide aprobación |
| `06_falla_cmdb` | Reintentos y error workflow | Entrada `error` en la bitácora |
| `07_invalido` | Validación | `400` con la lista de errores |

El token del webhook es `N8N_WEBHOOK_TOKEN` de `.env` (si falta, el de laboratorio de `.env.example`). Sin la cabecera `X-API-Key` responde `403`.

**Limitación de la bitácora simulada:** aprueba **de una en una**. Si dos ejecuciones escriben casi a la vez, una entrada se pierde de la bitácora (la ejecución sí termina bien; se ve en *Executions*).

**Modo `llm` (opcional):** en el nodo **Config** del workflow 02 cambia `modo` a `llm`. Con `gpt-6-luna`, activa antes **Use Responses API** en los modelos de los agentes (workflows 01 y 02) y quita *Sampling Temperature*; los JSON aún la traen desactivada. Con LM Studio pon `OPENAI_BASE_URL=http://host.docker.internal:1235/v1`, repite `task credentials` y escribe el nombre de tu modelo.

**Probado:** en este stack, en modo `simulado`: importación, `403` sin llave, los siete tickets (envío), aprobación y rechazo por el formulario, reintentos y error workflow. En pruebas anteriores con un n8n propio: la caducidad de la aprobación, el modo `llm` con un modelo falso y el servidor MCP con `curl`. **No probado:** el triaje con un modelo real ni el cliente MCP conectado a un servidor.

## Mirar dentro

```bash
task logs -- runners     # el contenedor que ejecuta tu código
task rag:show            # la base vectorial
task memory:show         # la memoria en Valkey
```

### Ver Valkey con un cliente gráfico (opcional)

Valkey no publica ningún puerto. Para conectarte con *Another Redis Desktop Manager* u otro cliente:

```bash
task valkey:open     # publica 127.0.0.1:6380, solo en tu máquina; los datos se conservan
```

| Campo | Valor |
| --- | --- |
| *Host* | `127.0.0.1` |
| *Port* | `6380` |
| *Username* | vacío |
| *Password* | el `VALKEY_PASSWORD` de tu `.env` (si no lo cambiaste, el de `.env.example`) |
| Base | `db0` |

Cada `session_id` (por ejemplo `ana-001`) es una **lista** con caducidad; el mensaje más reciente aparece primero. Ahí está solo la **memoria del agente**: n8n guarda sus workflows, credenciales y ejecuciones en PostgreSQL. Al terminar, `task valkey:close` (también lo cierran `task up` y las tareas de importación).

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
| `500 Error in workflow` y en la ejecución *Function tools with reasoning_effort are not supported* | En el nodo **Modelo**, activa **Use Responses API** y vuelve a publicar |
| `500 Error in workflow` | Abre **Executions**, entra a la corrida en rojo y mira el nodo que falló: ahí está el error real |
| *No Respond to Webhook node found* | El webhook está en **Using 'Respond to Webhook' Node** y no hay ningún nodo de respuesta conectado |
| El IF da error de tipos | Activa *Convert types where required* en el nodo |
| Cambiaste una contraseña en `.env` y ya no conecta | Quedó grabada en el volumen: `task reset` y vuelve a empezar |
| El puerto 5679 está ocupado | Cambia el puerto en `docker-compose.yml` y en `N8N_WEBHOOK_URL` |

## En producción faltaría

HTTPS con un proxy inverso, autenticación en los webhooks (estos no tienen), contraseñas gestionadas como secretos, copias de seguridad de las dos bases **y** de la clave de cifrado, límites de recursos y de tasa, y una política de retención para la memoria y las ejecuciones (guardan lo que escriben los usuarios).

## Qué está comprobado

Con n8n 2.47.7 y un **modelo falso** (sin OpenAI): el stack completo arranca; los runners se registran y, sin ellos, el nodo Code no termina; `task credentials`, `import` e `import:rag`; los workflows 1, 2, 4 y 5 de punta a punta; la carga no duplica; la memoria queda en Valkey con caducidad y sobrevive a reiniciar n8n; la búsqueda en pgvector responde. Esa prueba usó la API de *Chat Completions*; los modelos de los workflows 2, 3 y 5 usan ahora la **Responses API**. El ejercicio 2, construido a mano, **sí está comprobado con OpenAI real** (`gpt-6-luna`, Responses API, con la herramienta en el runner). **Sin comprobar:** los demás workflows con OpenAI real (incluida la calidad de la búsqueda), el workflow 3 (chat) en el editor y los pasos manuales en la interfaz (los nombres de botones pueden variar).
