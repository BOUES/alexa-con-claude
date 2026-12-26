# Alexa con Claude

Hazle preguntas a **Claude** (la IA de Anthropic) por voz desde tu **Amazon Echo**, en **español**, sin tener un computador encendido en tu casa.

```
Tú:     "Alexa, francisca"
Alexa:  "Hola, soy Francisca. ¿Qué quieres saber?"
Tú:     "¿Es verdad que los pulpos tienen tres corazones?"
Alexa:  "Es cierto. Los pulpos tienen tres corazones: dos branquiales, que bombean la sangre a través de las branquias, y uno sistémico…"
Tú:     "¿Y cuántos cerebros?"            ← sin volver a llamarla
Tú:     "¿Qué noticias hay hoy?"          ← busca en internet
Tú:     "Termina la conversación"
Alexa:  "¡Hasta luego!"
```

> **¿Quién es Francisca?** Es **Claude**. "Francisca" es solo el nombre que el autor quiso ponerle al saludo: no es otra IA ni otro modelo. Puedes ponerle el nombre que quieras en [Personalizar](#5-personalizar).

**Novedades de la versión 1.1:** busca en **internet**, sabe la **fecha y la hora**, mantiene la **conversación** (puedes hacer preguntas relacionadas sin volver a llamarla) y se cierra con frases como *"termina la conversación"*. [Cómo actualizar](#actualizar-desde-la-versión-10).

> Proyecto personal y no oficial. No está afiliado con Amazon ni con Anthropic.
> Es un fork de [Bravodin/claude-skill-alexa](https://github.com/Bravodin/claude-skill-alexa), que funciona en portugués y usa Alexa-hosted. Esta versión está en español, usa una función **AWS Lambda propia** y agrega el modo de pregunta libre. Todo el crédito de la idea original es de su autor.

---

## Índice

1. [Cómo funciona](#1-cómo-funciona)
2. [Qué necesitas y cuánto cuesta](#2-qué-necesitas-y-cuánto-cuesta)
3. [Paso a paso](#3-paso-a-paso)
   - [A. Cuenta de Anthropic y clave de API](#a-cuenta-de-anthropic-y-clave-de-api)
   - [B. Cuenta de AWS y presupuesto de gasto cero](#b-cuenta-de-aws-y-presupuesto-de-gasto-cero)
   - [C. Crear la skill de Alexa](#c-crear-la-skill-de-alexa)
   - [D. Crear la función AWS Lambda](#d-crear-la-función-aws-lambda)
   - [E. Conectar la skill con la Lambda](#e-conectar-la-skill-con-la-lambda)
   - [F. Probar en la consola de Alexa](#f-probar-en-la-consola-de-alexa)
   - [G. Probar en tu Echo](#g-probar-en-tu-echo)
   - [H. Rutina para llamarla más corto ("Alexa, francisca")](#h-rutina-para-llamarla-más-corto-alexa-francisca)
4. [Cómo usarla](#4-cómo-usarla)
5. [Personalizar](#5-personalizar)
6. [Problemas comunes](#6-problemas-comunes)
7. [Seguridad](#7-seguridad)
8. [Estructura del repositorio](#8-estructura-del-repositorio)
9. [Para desarrolladores](#9-para-desarrolladores)

---

## 1. Cómo funciona

```
 Tu voz ──► Echo ──► Alexa (Amazon) ──► Tu skill "Asistente Chat"
                                              │
                                              ▼
                                   Tu función AWS Lambda (Python)
                                              │  usa tu clave de API
                                              ▼
                                   API de Claude (Anthropic) ──► respuesta
                                              │
 Tu oído ◄── Echo ◄── Alexa ◄─────────────────┘
```

- **Skill de Alexa:** define cómo se llama ("asistente chat") y qué frases entiende.
- **AWS Lambda:** el código de este repositorio. Recibe la pregunta, se la envía a Claude y devuelve la respuesta para que Alexa la lea en voz alta.
- **Claude Haiku** (`claude-haiku-5-5`): el modelo más rápido y barato. Es importante porque Alexa solo espera unos **8 segundos** la respuesta.

**¿Por qué AWS Lambda y no Alexa-hosted?** Desde diciembre de 2026 Amazon ya no deja crear skills *Alexa-hosted*, así que el código tiene que vivir en una Lambda de tu propia cuenta de AWS. Para uso personal, AWS la cubre en su capa gratuita.

---

## 2. Qué necesitas y cuánto cuesta

| Qué | Para qué | Costo |
|---|---|---|
| Un **Amazon Echo** (o la app Alexa) | Hablarle | — |
| Cuenta de **Amazon Developer** ([developer.amazon.com](https://developer.amazon.com/alexa/console/ask)) | Crear la skill | Gratis |
| Cuenta de **AWS** ([aws.amazon.com](https://aws.amazon.com)) | Alojar el código (Lambda) | Gratis para uso personal (capa gratuita de Lambda: 1 millón de llamadas al mes). Pide tarjeta al registrarte |
| Cuenta de **Anthropic** ([console.anthropic.com](https://console.anthropic.com)) | Usar Claude | Prepago, desde **5 USD**. Alcanzan para unas 400 preguntas con búsqueda en internet, o unas 10.000 sin búsqueda ([detalle](#cuánto-cuesta-cada-pregunta)) |

### Cuánto cuesta cada pregunta

Desde la versión 1.1, el costo depende de si Claude busca en internet. **Una pregunta con búsqueda cuesta unas 20 veces más que una sin búsqueda**, aunque sigue siendo poco más de un centavo de dólar:

| Tipo de pregunta | Ejemplo | Costo aproximado | Con 5 USD |
|---|---|---|---|
| **Sin búsqueda** | *"¿los pulpos tienen tres corazones?"* | 0,0005 USD | unas 10.000 |
| **Con búsqueda** | *"¿qué noticias hay hoy?"* | 0,012 USD | unas 400 |

Si haces 10 preguntas al día, en un mes gastarías más o menos:

| Cuántas buscan en internet | Al mes |
|---|---|
| Ninguna | 0,15 USD |
| 3 de cada 10 | 1,20 USD |
| Todas | 3,60 USD |

Son **estimaciones**: el costo cambia según el largo de la conversación y de lo que Claude lea en internet. Tu gasto real está en la [consola de Anthropic](https://console.anthropic.com). Se calcularon con los [precios oficiales](https://platform.claude.com/docs/en/about-claude/pricing) de diciembre de 2026: 10 USD por cada 1.000 búsquedas, y Claude Haiku 5.5 a 0,10 USD por millón de tokens de entrada y 0,50 USD por millón de salida.

**Para gastar menos:** Claude solo busca cuando la pregunta lo necesita. Si no quieres búsquedas, pon `WEB_SEARCH = False` ([Personalizar](#5-personalizar)).

**Las cuentas pueden tener correos distintos.** La cuenta Amazon de tu Echo, la de AWS, la de developer y la de Anthropic no tienen que ser la misma. Lo único importante es que la **skill quede en la misma cuenta de Amazon que tu Echo**, o que tu Echo esté en esa cuenta, para poder probarla en modo desarrollo. Si usas la misma cuenta de Amazon para developer y para el Echo, todo funciona directo.

**Idioma del Echo:** la skill trae modelos para **Español (EE. UU.)** `es-US`, **Español (México)** `es-MX` y **Español (España)** `es-ES`. Revisa en la app Alexa → Dispositivos → tu Echo → Idioma cuál usa el tuyo, y crea la skill en **ese mismo idioma**. El autor de este fork lo usa en Chile con el Echo en *Español (Estados Unidos)*.

---

## 3. Paso a paso

Tiempo total: entre 45 y 60 minutos la primera vez. No necesitas saber programar.

### A. Cuenta de Anthropic y clave de API

1. Entra a [console.anthropic.com](https://console.anthropic.com) y crea una cuenta.
2. **Billing → Add credits:** carga 5 USD. Recomendado: deja la **recarga automática apagada**, así nunca gastas más de lo que cargaste.
3. **API keys → Create key.** Ponle un nombre, por ejemplo `alexa`.
4. **Copia la clave y guárdala en un lugar seguro**, como un gestor de contraseñas. Anthropic la muestra **una sola vez**.

> ⚠️ **Nunca compartas tu clave**: ni por chat, ni con una IA, ni en GitHub, ni en una captura de pantalla. Si alguna vez se ve en una foto o en una pantalla compartida, **bórrala y crea otra** (API keys → ⋯ → Delete).

### B. Cuenta de AWS y presupuesto de gasto cero

1. Crea la cuenta en [aws.amazon.com](https://aws.amazon.com) (*Create an AWS account*). Te pedirá correo, tarjeta y verificación por teléfono.
   - Si te pregunta por un plan, el normal (de pago con capa gratuita) sirve.
   - En el último paso, **plan de soporte**: elige **Basic support – Free**. Si no completas este paso, la consola de Lambda no carga y te manda a "Complete your account setup".
2. **Presupuesto de gasto cero**, para que AWS te avise si algo cobra:
   - Busca **Billing and Cost Management → Budgets → Create budget**.
   - Elige la plantilla **Zero spend budget**, pon tu correo y créalo.
   - AWS te manda un correo para **confirmar la suscripción a la alerta**: ábrelo y confírmala.
3. **Seguridad de la cuenta:** AWS pide activar **MFA** (verificación en dos pasos) en el usuario raíz. Hazlo desde el menú de tu cuenta → *Security credentials* → *Assign MFA device*.

### C. Crear la skill de Alexa

1. Entra a la [Alexa Developer Console](https://developer.amazon.com/alexa/console/ask) con tu cuenta de Amazon. Si te lleva a una página de "Alexa+ for Builders" o de solicitud de acceso, **no la llenes**: busca el botón **Console**, que lleva a la consola clásica.
2. **Create Skill** y llena así:
   - **Skill name:** `Asistente Chat`
   - **Primary locale:** el idioma de tu Echo, por ejemplo **Spanish (US)**.
   - **Type of experience:** *Other*.
   - **Model:** **Custom**.
   - **Hosting services:** **Provision your own**. Es la única opción que va a funcionar.
   - **Template:** *Start from Scratch*.
3. Cuando se abra la skill, en el menú izquierdo entra a **Interaction Model → JSON Editor**.
4. Arrastra el archivo de tu idioma desde la carpeta [`interactionModels/custom/`](interactionModels/custom/) de este repo, por ejemplo `es-US.json`, al recuadro **"Drag and drop a .json file"**.
5. Haz clic en **Save** y luego en **Build skill** (arriba a la derecha). Espera a que diga *"Build Successful"*, que toma unos 30 a 60 segundos.
6. Copia el **Skill ID**. Está en *Endpoint* o en la lista de skills, con forma `amzn1.ask.skill.xxxxxxxx-…`. Lo usarás en el paso D.

> El modelo usa el nombre de invocación **"asistente chat"**. Si quieres otro, cámbialo en *Invocations → Skill Invocation Name*. Debe tener al menos dos palabras y estar en minúsculas.

### D. Crear la función AWS Lambda

1. Descarga **`asistente-chat-aws.zip`** desde la sección [**Releases**](../../releases/latest) de este repositorio. Ya trae el código y todas sus librerías. Si prefieres armarlo tú, mira [Para desarrolladores](#9-para-desarrolladores).
2. En la consola de AWS, **arriba a la derecha elige la región "EE. UU. Este (Norte de Virginia) us-east-1"**. Es la recomendada para Alexa en América.
3. Busca **Lambda → Crear función**:
   - **Crear desde cero.**
   - **Nombre:** `asistente-chat`
   - **Tiempo de ejecución:** **Python 3.14**
   - **Arquitectura:** **x86_64**. Tiene que ser esta, porque el zip está hecho para x86_64.
   - **Crear función.**
4. **Subir el código:** en la pestaña **Código**, abre **Cargar desde / Actualizar → Archivo .zip**, elige `asistente-chat-aws.zip` y guarda. Debe aparecer *"Se ha actualizado correctamente la función"*.
5. **Memoria y tiempo:** en **Configuración → Configuración general → Editar**:
   - **Memoria:** `1024` MB. Con más memoria la función arranca más rápido.
   - **Tiempo de espera:** `0 min 10 s`.
   - Guarda.
6. **Tu clave de API:** en **Configuración → Variables de entorno → Editar → Agregar variable de entorno**:
   - **Clave:** `ANTHROPIC_API_KEY`
   - **Valor:** pega tu clave de Anthropic del paso A. Hazlo tú y no dejes que nadie vea la pantalla.
   - Guarda.
7. **Disparador de Alexa:** en el diagrama de arriba, **Agregar desencadenador**:
   - Fuente: **Alexa** → **Alexa Skills Kit**.
   - **Verificación del ID de la skill: Habilitar.** Pega el **Skill ID** del paso C.6. Así solo tu skill puede usar tu Lambda y tu clave.
   - Agregar.
8. Copia el **ARN de la función**, que aparece arriba a la derecha con forma `arn:aws:lambda:us-east-1:123456789012:function:asistente-chat`.

### E. Conectar la skill con la Lambda

1. Vuelve a la Alexa Developer Console, a tu skill → **Endpoint** en el menú izquierdo.
2. Elige **AWS Lambda ARN**.
3. En **Default Region** pega el ARN del paso D.8. Si el campo ya tenía texto, **bórralo entero antes** (Ctrl+A y Supr).
4. **Save.**

### F. Probar en la consola de Alexa

1. Pestaña **Test** (arriba). Cambia *Skill testing is enabled in* de *Off* a **Development**.
2. Revisa que el idioma, a la izquierda, sea el de tu skill, por ejemplo *Spanish (US)*.
3. Escribe y presiona Enter:
   - `pregúntale a asistente chat qué es un agujero negro` → debe contestar Claude.
   - `abre asistente chat` → *"Hola, soy Francisca. ¿Qué quieres saber?"*. Luego escribe cualquier pregunta, por ejemplo `los pulpos tienen tres corazones`.

Si funciona aquí, ya funciona en tu Echo. Si sale un error, revisa [Problemas comunes](#6-problemas-comunes).

### G. Probar en tu Echo

La skill en modo desarrollo aparece sola en los Echo de la **misma cuenta de Amazon** con la que la creaste, sin necesidad de publicarla. Di:

> *"Alexa, pregúntale **a** asistente chat quién inventó el teléfono"*

Usa "a" y no "al": *"pregúntale al asistente chat"* a veces no lo reconoce.

### H. Rutina para llamarla más corto ("Alexa, francisca")

Decir "pregúntale a asistente chat" es largo. Con una rutina basta con **"Alexa, francisca"**:

1. App **Alexa** en el celular → **Más → Rutinas → +**.
2. **Nombre de la rutina:** el que quieras, por ejemplo `claude`.
3. **Cuando esto suceda → Voz →** escribe `francisca`. Puedes usar otro nombre, pero "claude" Alexa lo entiende peor.
4. **Agregar acción → Personalizado →** escribe `abre asistente chat`.
5. **Escuchar a Alexa desde:** elige tu Echo, o "el dispositivo con el que hablas" si aparece.
6. **Guardar.** Puede tardar uno o dos minutos en activarse.

Ahora: *"Alexa, francisca"* → *"Hola, soy Francisca. ¿Qué quieres saber?"* → dices tu pregunta tal cual.

---

## 4. Cómo usarla

| Forma | Ejemplo | Notas |
|---|---|---|
| **Rutina + pregunta libre** (la más cómoda) | *"Alexa, francisca"* … *"nosotros en el futuro seremos más jóvenes"* | Después de abrir la skill puedes decir **cualquier frase**, sin palabra especial al inicio. |
| **Abrir la skill** | *"Alexa, abre asistente chat"* … tu pregunta | Igual que la rutina. |
| **Una sola frase** | *"Alexa, pregúntale a asistente chat **dime** si los gatos ven colores"* | Aquí la pregunta **debe empezar** con una palabra gatillo. Si no, Alexa no se la pasa a la skill. |

**Palabras gatillo** para la forma de una sola frase: *dime, quiero saber, es verdad que, sabes, explícame, cuéntame, háblame de, qué, qué es, quién, cómo, por qué, para qué, cuándo, dónde, de dónde, cuál, cuánto, cuántos, escribe, recomiéndame, traduce, calcula…*

**Tips:**
- **Sigue conversando:** después de cada respuesta el micrófono queda abierto unos segundos. Pregunta otra cosa, o algo relacionado (*"¿y dónde nació?"*), sin decir "Alexa".
- **Interrumpirla:** mientras habla, di *"Alexa"* y tu pregunta de corrido.
- **Terminar:** *"termina la conversación"*, *"finaliza la llamada"*, *"cuelga"*, *"gracias"*, *"eso es todo"*, *"chao"*, o quédate en silencio.
- **Si dice "Todavía estoy buscando":** responde *"sigue"* y te da la respuesta. Alexa solo espera unos 8 segundos, y a veces una búsqueda no alcanza.
- **Memoria corta:** si la vuelves a abrir antes de 15 minutos, normalmente recuerda la conversación.
- Habla **de corrido**. Si haces una pausa larga, Alexa cree que terminaste.
- Si una respuesta no tiene sentido, probablemente Alexa transcribió mal. Repite la pregunta empezando con *"dime…"*.
- Las respuestas son cortas, de 2 a 4 oraciones, porque se escuchan en voz alta.
- Claude busca en internet **solo cuando hace falta**: noticias, clima, precios, resultados. Usa la zona horaria configurada en tu Echo para la hora y las búsquedas locales. Puede equivocarse: para algo importante, revisa la fuente.

### ¿Por qué existe la "palabra gatillo"?

Alexa no deja que una skill reciba texto 100 % libre. El tipo de casilla que captura frases largas (`AMAZON.SearchQuery`) obliga a que la frase empiece con una palabra fija. Por eso el modelo trae unas 23 intenciones (`ChatIntent`, `QueIntent`, `QuienIntent`…), una por cada palabra de inicio.

El **modo libre** usa un truco: la intención `LibreIntent` tiene una casilla de **tipo propio** (`TextoLibre`) con unas 240 frases de ejemplo muy variadas. Un tipo propio sí puede ir solo, sin palabra antes, y Alexa termina aceptando casi cualquier frase. Funciona después de abrir la skill.

---

## 5. Personalizar

Todo se cambia en [`lambda/lambda_function.py`](lambda/lambda_function.py), al inicio del archivo:

| Qué | Variable | Valor actual |
|---|---|---|
| Saludo al abrir y nombre | `GREETING` | `"Hola, soy Francisca. ¿Qué quieres saber?"`. Cambia "Francisca" por el nombre que quieras |
| Texto antes de cada respuesta | `ANSWER_PREFIX` | `""` (ninguno). Ejemplo: `"Claude dice: "` |
| Modelo | `MODEL` | `"claude-haiku-5-5"`. Modelos más grandes son más lentos y pueden pasarse de los 8 s de Alexa |
| Estilo y largo de las respuestas | `SYSTEM_PROMPT` | Español neutro, de 2 a 4 oraciones, sin markdown |
| Buscar en internet | `WEB_SEARCH` | `True`. Con `False` no busca y no hay costo por búsquedas |
| Búsquedas por pregunta | `MAX_SEARCHES` | `1`. Más de una rara vez alcanza en los 8 s |
| Cuánto recuerda | `MAX_TURNS` y `MEMORY_SECONDS` | 8 turnos y 15 minutos |
| Frases para terminar | `GOODBYE_PHRASES` y `END_PATTERN` | *gracias, chao, termina la conversación…* |

**Cómo aplicar un cambio:**
1. Edita `lambda_function.py`.
2. **Opción fácil:** en Lambda → pestaña **Código**, abre `lambda_function.py` en el editor web, haz el mismo cambio y presiona **Deploy**.
3. **Opción zip:** reemplaza `lambda_function.py` dentro de `asistente-chat-aws.zip` (o arma uno nuevo, ver [Para desarrolladores](#9-para-desarrolladores)) y súbelo en **Actualizar → Archivo .zip**.

**Cambiar las frases del modo libre:** edita los valores del tipo `TextoLibre` en `interactionModels/custom/<idioma>.json`, súbelo en el JSON Editor, y luego **Save** y **Build skill**. No le cambies el nombre al slot `texto`: Alexa no permite usar el mismo nombre de slot (`pregunta`) con dos tipos distintos.

### Actualizar desde la versión 1.0

Descarga el `asistente-chat-aws.zip` nuevo desde [**Releases**](../../releases/latest) y súbelo en Lambda → **Código → Actualizar → Archivo .zip**. No hay que cambiar nada en la consola de Alexa ni volver a poner la clave.

---

## 6. Problemas comunes

| Síntoma | Causa probable | Solución |
|---|---|---|
| Alexa responde con su búsqueda normal o dice *"No tengo claro cómo ayudarte con eso"* | La pregunta de una sola frase no empezaba con palabra gatillo, o la skill no estaba abierta | Empieza con *"dime…"*, o abre primero la skill o la rutina |
| *"Alexa no reconoce asistente chat"* | Dijiste "al asistente chat", o el idioma de la skill no coincide con el del Echo | Di *"pregúntale **a** asistente chat"* y revisa el idioma (sección 2) |
| *"La clave de Claude no está configurada correctamente"* | Falta la variable `ANTHROPIC_API_KEY`, está mal pegada o fue borrada | Revisa Lambda → Configuración → Variables de entorno |
| *"Se acabaron los créditos de Claude…"* | Sin saldo en Anthropic | Recarga en console.anthropic.com → Billing |
| *"Todavía estoy buscando la respuesta. Di: sigue…"* | Claude tardó más que los ~8 s que espera Alexa | Di *"sigue"*. La primera pregunta del día es la más lenta porque la Lambda "despierta" |
| No busca en internet y dice *"Tuve un problema al hablar con Claude"* | La búsqueda web puede estar desactivada en tu organización de Anthropic | Revísala en la consola de Anthropic → Settings → Capabilities, o pon `WEB_SEARCH = False` |
| *"Hubo un problema con la respuesta de la skill"* | La Lambda falló o el endpoint está mal | Revisa el ARN en *Endpoint*, el disparador de Alexa con el Skill ID correcto, y los registros en Lambda → Monitorear → Ver registros de CloudWatch |
| La consola de Lambda manda a *"Complete your account setup"* | No terminaste el registro de AWS | Completa el paso del plan de soporte (Basic – Free) |
| El Build de la skill falla | El JSON se editó mal | Vuelve a subir el `.json` original del repo |

---

## 7. Seguridad

- La clave de API **solo** va en la variable de entorno `ANTHROPIC_API_KEY` de tu Lambda. **Nunca** en el código, en el zip ni en GitHub. Este repositorio **no contiene ninguna clave**.
- El código **nunca escribe la clave en los registros**: si la clave viene mal formada, se descarta antes de usarla.
- La **verificación del Skill ID** en el disparador impide que otra skill use tu Lambda y gaste tus créditos.
- Recomendado: deja la **recarga automática apagada** en Anthropic y configura un **límite de gasto** (*Settings → Limits*), además del **presupuesto de gasto cero** en AWS.
- Si tu clave aparece en una foto, una pantalla compartida o un chat, **bórrala y crea otra** de inmediato.

---

## 8. Estructura del repositorio

| Ruta | Qué es |
|---|---|
| `lambda/lambda_function.py` | Código de la skill (ASK SDK para Python + SDK de Anthropic) |
| `lambda/requirements.txt` | Versiones exactas de las librerías para Lambda Python 3.14 x86_64 |
| `interactionModels/custom/es-US.json` | Modelo de voz para Español (EE. UU.) |
| `interactionModels/custom/es-MX.json` | Modelo de voz para Español (México) |
| `interactionModels/custom/es-ES.json` | Modelo de voz para Español (España) |
| `skill.json` | Manifiesto de la skill (nombre, descripción y frases de ejemplo) |
| `scripts/build-zip-aws.py` | Arma `dist/asistente-chat-aws.zip` con el código y sus librerías |
| `tests/probar.py` | 74 pruebas sin red: simulan Alexa y la API de Claude |

---

## 9. Para desarrolladores

### Armar el zip tú mismo

Necesitas **Python 3.14** y `pip`. Las librerías se descargan ya compiladas para Linux x86_64, así que sirve desde Windows, Mac o Linux:

```bash
python scripts/build-zip-aws.py
# crea dist/asistente-chat-aws.zip (unos 8 MB)
```

### Correr las pruebas

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Mac/Linux: source .venv/bin/activate
pip install -r lambda/requirements.txt
python tests/probar.py lambda
# RESULTADO: 74 de 74 pruebas correctas
```

Las pruebas bloquean la red y usan una clave falsa. Cubren las preguntas por cada intención y cada idioma, el modo libre, la limpieza de markdown y SSML, los errores de la API (clave inválida, sin créditos, saturación, timeout), el límite de 8 s de Alexa y que la clave nunca aparezca en los registros.

### Detalles técnicos

- **Límite de tiempo:** Alexa corta a los ~8 s. La llamada a Claude tiene un tope duro de 6,8 s, que se reduce si la Lambda viene de un arranque en frío. Si no alcanza, la llamada queda pendiente y *"sigue"* la recupera; si se perdió, pregunta de nuevo.
- **Internet:** usa la [herramienta de búsqueda web](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool) de la API de Claude, en modo directo. No se leen en voz alta los pasos intermedios.
- **Fecha y hora:** se pide la zona horaria del Echo a la API de Alexa, que no requiere permisos. Si falla, usa UTC.
- **Esfuerzo bajo:** se pide `output_config: {"effort": "low"}` para respuestas rápidas.
- **Historial:** se guarda solo el texto de los últimos 8 turnos en los atributos de sesión, porque Alexa limita la respuesta a 24 KB. Una copia queda 15 minutos en la memoria de la Lambda.
- **Prefijos:** Alexa entrega solo lo que capturó la casilla, sin la palabra de inicio. Por ejemplo, "quién inventó el teléfono" llega como "inventó el teléfono". El código vuelve a poner la palabra según la intención (`INTENT_PREFIXES`).

---

## Créditos

- Idea y código base: [Bravodin/claude-skill-alexa](https://github.com/Bravodin/claude-skill-alexa) (portugués, Alexa-hosted).
- Este fork: traducción y adaptación al español (es-US, es-MX y es-ES), migración a AWS Lambda propia, modo de pregunta libre, palabras gatillo en español, rutina, límites de tiempo, manejo de errores y pruebas.
- Hecho con [Claude](https://www.anthropic.com/claude) y el [Alexa Skills Kit SDK para Python](https://github.com/alexa/alexa-skills-kit-sdk-for-python).
