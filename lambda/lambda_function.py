# -*- coding: utf-8 -*-

# Alexa skill that forwards what the user says to Claude and speaks the answer back.
# Built with the Alexa Skills Kit SDK for Python and the Anthropic Python SDK.
import concurrent.futures
import datetime
import logging
import os
import re
import time
import unicodedata
import zoneinfo
from xml.sax.saxutils import escape

_MODULE_START = time.monotonic()

import anthropic
import ask_sdk_core.utils as ask_utils

from ask_sdk_core.api_client import DefaultApiClient
from ask_sdk_core.skill_builder import CustomSkillBuilder
from ask_sdk_core.dispatch_components import AbstractRequestHandler
from ask_sdk_core.dispatch_components import AbstractExceptionHandler
from ask_sdk_core.handler_input import HandlerInput

from ask_sdk_model import Response

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Haiku: fast enough for Alexa's ~8s window and ~40x cheaper than Opus.
MODEL = "claude-haiku-5-5"
# Alexa waits ~8 seconds for a response, so keep the call short and never retry.
# This is a hard limit on how long we wait, not just on each network read.
CLAUDE_TIMEOUT_SECONDS = 6.8
# The call itself may live longer: if it misses Alexa's window, "sigue" picks it up.
HTTP_TIMEOUT_SECONDS = 25.0
# The first question after a pause also pays for loading the code; never go below this.
MIN_TIMEOUT_SECONDS = 3.0
MAX_TOKENS = 1024
# Only the text of the last turns is kept (Alexa caps the whole response at ~24 KB, and raw
# search results would not fit). Older turns are dropped one by one.
MAX_TURNS = 8
# If the skill is opened again within this time, the conversation continues. Best effort:
# it lives in the Lambda's memory, which AWS may recycle.
MEMORY_SECONDS = 15 * 60

# Internet: Claude decides when to search. Each search costs 0.01 USD on top of the tokens.
WEB_SEARCH = True
MAX_SEARCHES = 1  # More than one rarely fits in Alexa's window.

SYSTEM_PROMPT = (
    "Eres Asistente Chat, un asistente de voz que funciona en un parlante Alexa. "
    "Responde siempre en español neutro, de forma breve y natural para ser escuchada en voz alta: "
    "entre dos y cuatro oraciones. No uses markdown, listas, emojis, enlaces, código ni símbolos; "
    "escribe con palabras las unidades y los signos. "
    "Si la pregunta necesita una respuesta larga, da un resumen. No termines con preguntas para el usuario. "
    "La pregunta viene de un reconocedor de voz: puede no tener tildes ni signos, o traer palabras mal "
    "reconocidas. Interpreta lo más probable y responde directamente. "
    "Es una conversación: usa lo ya hablado para entender preguntas como «¿y cuántos años tiene?». "
)

SEARCH_PROMPT = (
    " Puedes buscar en internet. Busca solo si la respuesta depende de información actual o que puede haber "
    "cambiado, como noticias, clima, precios, resultados o cargos, o si te piden buscar; en lo demás responde "
    "directamente. Haz una sola búsqueda, bien precisa, y responde con lo que encuentres, sin anunciar que vas "
    "a buscar. Puedes nombrar la fuente, pero nunca leas direcciones web. Si no encontraste el dato, dilo."
)
NO_SEARCH_PROMPT = " No tienes acceso a internet: si la respuesta depende de información actual, dilo en pocas palabras."

DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
          "octubre", "noviembre", "diciembre")

# What Alexa says when the skill opens ("Alexa, abre asistente chat" or a routine). Change it freely.
GREETING = "Hola, soy Francisca. ¿Qué quieres saber?"
# Text spoken before every answer, e.g. "Claude dice: ". Empty = the answer starts directly.
ANSWER_PREFIX = ""
NO_KEY_MESSAGE = "La clave de Claude no está configurada correctamente. Revisa el paso de la clave en la guía."
NO_CREDIT_MESSAGE = "No pude responder porque se acabaron los créditos de Claude o se alcanzó el límite de gasto."

SLOW_MESSAGE = "Todavía estoy buscando la respuesta. Di: sigue, y te la cuento."
GOODBYE_MESSAGE = "¡De nada, hasta luego!"

# Whole phrases (no accents) that end the conversation or ask for the answer that was late.
GOODBYE_PHRASES = {
    "no", "gracias", "muchas gracias", "no gracias", "no muchas gracias", "nada", "nada mas", "no nada mas",
    "nada gracias", "eso es todo", "eso es todo gracias", "listo gracias", "ok gracias", "chao", "chao gracias",
    "adios", "hasta luego",
}
# Orders to finish: "termina la conversación", "finaliza la llamada por favor", "cuelga"...
# Only the whole phrase counts, so "cómo termina la película" is still a question.
END_PATTERN = re.compile(
    r"(?:(?:ya|ok|bueno|listo|por favor|francisca|quiero|puedes) )*"
    r"(?:termina|terminar|terminemos|terminamos|finaliza|finalizar|finalicemos|cierra|cerrar|acaba|acabar|"
    r"corta|cortar|cuelga|colgar|fin|deten|detener)"
    r"(?: (?:de )?(?:la|esta|el|este) (?:conversacion|llamada|sesion|charla|chat|platica))?"
    r"(?: (?:ya|ahora|por favor|gracias|francisca))*"
)
CONTINUE_PHRASES = {
    "sigue", "si", "si sigue", "continua", "continuar", "seguir", "dale", "ok", "ya", "bueno", "dime", "a ver",
    "cuentame", "sigue buscando", "y", "listo",
}

# Amazon only hands over the words captured by the slot, without the words before it
# ("quién inventó el teléfono" arrives as "inventó el teléfono"). Each intent therefore
# says which words to put back in front of the question.
INTENT_PREFIXES = {
    "ChatIntent": "",
    # Free text with no leading word, after opening the skill (custom slot type TextoLibre).
    "LibreIntent": "",
    "QueIntent": "qué",
    "QueEsIntent": "qué es",
    "CualIntent": "cuál",
    "QuienIntent": "quién",
    "CuandoIntent": "cuándo",
    "DondeIntent": "dónde",
    "DeDondeIntent": "de dónde",
    "ComoIntent": "cómo",
    "PorQueIntent": "por qué",
    "ParaQueIntent": "para qué",
    "EnQueIntent": "en qué",
    "DeQueIntent": "de qué",
    "AQueIntent": "a qué",
    "CuantoIntent": "cuánto",
    "CuantosIntent": "cuántos",
    "EsVerdadIntent": "es verdad que",
    "ExplicaIntent": "explícame",
    "CuentaIntent": "cuéntame",
    "EscribeIntent": "escribe",
    "RecomiendaIntent": "recomiéndame",
    "TraduceIntent": "traduce",
    "CalculaIntent": "calcula",
}

KEY_FILE = os.path.join(os.path.dirname(__file__), "anthropic_key.txt")


def _load_api_key():
    """Return the API key, or None if it is missing or is clearly not a key."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        try:
            # utf-8-sig: Windows Notepad may add an invisible mark at the start of the file.
            with open(KEY_FILE, encoding="utf-8-sig") as f:
                key = f.read()
        except (OSError, UnicodeDecodeError):
            return None
    key = key.strip()
    # A key with spaces or line breaks would make the HTTP library fail with an error that
    # includes the key itself, so it is discarded here and never reaches the logs.
    if not re.fullmatch(r"[!-~]{20,}", key):
        return None
    return key


API_KEY = _load_api_key()
client = anthropic.Anthropic(
    api_key=API_KEY,
    timeout=HTTP_TIMEOUT_SECONDS,
    max_retries=0,
) if API_KEY else None

# One thread per call, only to be able to stop waiting when Alexa's time runs out.
_executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)
_startup_seconds = 0.0  # Set at the end of the file; charged to the first question only.


# Alexa session id -> call that missed the time limit and may still finish.
_late_calls = {}
# Alexa user id -> (time of the last answer, history).
_memory = {}
_time_zones = {}  # Alexa device id -> time zone name


class ClaudeTooSlow(Exception):
    """Claude did not finish within the time Alexa allows."""


def _normalize(text):
    """Lowercase, no accents and no punctuation, to compare short phrases."""
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def _get_time_zone(handler_input):
    """Time zone set on the Echo (no permission needed), or None. Asked once per device."""
    system = handler_input.request_envelope.context.system
    device_id = system.device.device_id
    if device_id not in _time_zones:
        try:
            ups = handler_input.service_client_factory.get_ups_service()
            name = _executor.submit(ups.get_system_time_zone, device_id).result(timeout=1.0)
            zoneinfo.ZoneInfo(name)  # Fails here if the name is not valid.
            _time_zones[device_id] = name
        except Exception as e:  # Never lose an answer over this.
            logger.warning("Could not read the time zone: %s", type(e).__name__)
            _time_zones[device_id] = None  # Don't spend time on it again.
    return _time_zones[device_id]


def _build_system_prompt(time_zone):
    now = datetime.datetime.now(zoneinfo.ZoneInfo(time_zone) if time_zone else datetime.timezone.utc)
    prompt = SYSTEM_PROMPT + (SEARCH_PROMPT if WEB_SEARCH else NO_SEARCH_PROMPT)
    prompt += " Hoy es %s %d de %s de %d y son las %s" % (
        DAYS[now.weekday()], now.day, MONTHS[now.month - 1], now.year, now.strftime("%H:%M"))
    if time_zone:
        return prompt + (" en la zona horaria del usuario, %s. Si preguntan por algo local, como el clima, y no "
                         "dicen el lugar, supón la ciudad de esa zona horaria y nómbrala." % time_zone)
    return prompt + " en hora UTC; no conoces la hora local ni la ubicación del usuario."


def _start_call(history, time_zone):
    options = {}
    if WEB_SEARCH:
        # "direct": plain search, without the extra code-execution step that filters results.
        tool = {"type": "web_search_20260318", "name": "web_search", "max_uses": MAX_SEARCHES,
                "allowed_callers": ["direct"]}
        if time_zone:
            tool["user_location"] = {"type": "approximate", "timezone": time_zone}
        options["tools"] = [tool]
    return _executor.submit(
        client.messages.create,
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=_build_system_prompt(time_zone),
        messages=history,
        timeout=HTTP_TIMEOUT_SECONDS,
        # Sent as a raw body field so this works on any SDK version the runtime installs.
        extra_body={"output_config": {"effort": "low"}},
        **options,
    )


def _call_claude(history, time_zone, session_id, deadline, resume=False):
    """Call Claude, waiting at most until the deadline. With resume, first try the late call."""
    late = _late_calls.pop(session_id, None)
    call = late if resume and late else _start_call(history, time_zone)
    while True:
        try:
            return call.result(timeout=max(0.0, deadline - time.monotonic()))
        except anthropic.APITimeoutError:
            raise ClaudeTooSlow()
        except anthropic.APIConnectionError:
            # AWS freezes the Lambda between requests, which can break the late call: ask again.
            if call is not late:
                raise
            call = _start_call(history, time_zone)
        except concurrent.futures.TimeoutError:
            _late_calls.clear()
            _late_calls[session_id] = call
            raise ClaudeTooSlow()


def _answer_text(content):
    """Text after the last search; anything before it is just "let me look that up"."""
    last_search = max((i for i, b in enumerate(content) if b.type == "web_search_tool_result"), default=-1)
    # Citations split a sentence into several blocks, so they are joined without spaces.
    return "".join(b.text for b in content[last_search + 1:] if b.type == "text").strip()


def _is_out_of_credit(error):
    """True if the API refused the call because of credits or the spending limit."""
    if error.status_code == 402:
        return True
    body = error.body if isinstance(error.body, dict) else {}
    detail = body.get("error") if isinstance(body.get("error"), dict) else body
    details = detail.get("details") if isinstance(detail.get("details"), dict) else {}
    if details.get("error_code") == "enforced_spend_limit_reached":
        return True
    message = str(detail.get("message", "")).lower()
    return error.status_code in (400, 403, 429) and (
        "credit balance" in message or "usage limit" in message or "spend limit" in message)


def _to_speech(text):
    """Strip markdown leftovers and escape characters that break SSML."""
    text = re.sub(r"[*_#`>]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return escape(text)


def ask_claude(handler_input, question, deadline, resume=False):
    """Send the question (plus the conversation so far) to Claude and return the spoken answer."""
    session = handler_input.attributes_manager.session_attributes
    alexa_session = handler_input.request_envelope.session
    user_id = alexa_session.user.user_id
    if "history" not in session:
        saved_at, saved = _memory.get(user_id, (0, []))
        session["history"] = saved if time.time() - saved_at < MEMORY_SECONDS else []
    history = session["history"]

    session["pending"] = question
    messages = history + [{"role": "user", "content": question}]
    response = _call_claude(messages, _get_time_zone(handler_input), alexa_session.session_id, deadline, resume)
    del session["pending"]

    if response.stop_reason == "refusal":
        return "Lo siento, no puedo ayudar con eso."
    answer = _answer_text(response.content)
    speech = _to_speech(answer)
    if not speech:
        return "No se me ocurrió una respuesta. Prueba a preguntarlo de otra forma."

    session["history"] = (messages + [{"role": "assistant", "content": answer}])[-MAX_TURNS * 2:]
    _memory[user_id] = (time.time(), session["history"])
    # Spoken prefix so it's clear the answer came from Claude, not Alexa's own search.
    return ANSWER_PREFIX + speech


class LaunchRequestHandler(AbstractRequestHandler):
    """Handler for Skill Launch."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool

        return ask_utils.is_request_type("LaunchRequest")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        global _startup_seconds
        _startup_seconds = 0.0  # Already paid by this greeting; the first question gets the full time.
        speak_output = GREETING
        _get_time_zone(handler_input)  # So the first question doesn't have to wait for it.

        return (
            handler_input.response_builder
                .speak(speak_output)
                .ask(speak_output)
                .response
        )


class ChatIntentHandler(AbstractRequestHandler):
    """Handler for free-form questions, forwarded to Claude. Covers every intent in INTENT_PREFIXES."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return (ask_utils.is_request_type("IntentRequest")(handler_input) and
                (ask_utils.get_intent_name(handler_input) in INTENT_PREFIXES or
                 # A lone "sigue" may not match any phrase; if an answer is waiting, that is what it means.
                 (ask_utils.is_intent_name("AMAZON.FallbackIntent")(handler_input) and
                  "pending" in handler_input.attributes_manager.session_attributes)))

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        global _startup_seconds
        deadline = time.monotonic() + max(MIN_TIMEOUT_SECONDS, CLAUDE_TIMEOUT_SECONDS - _startup_seconds)
        _startup_seconds = 0.0
        pending = handler_input.attributes_manager.session_attributes.pop("pending", None)
        # LibreIntent uses slot "texto": Alexa does not allow one slot name with two different types.
        slots = handler_input.request_envelope.request.intent.slots or {}
        question = next((slots[n].value for n in ("pregunta", "texto") if n in slots and slots[n].value), "")
        prefix = INTENT_PREFIXES.get(ask_utils.get_intent_name(handler_input), "")
        question = (prefix + " " + question).strip() if question else ""

        phrase = _normalize(question)
        resume = bool(pending) and (not phrase or phrase in CONTINUE_PHRASES)
        if resume:
            question = pending
        elif END_PATTERN.fullmatch(phrase):
            return handler_input.response_builder.speak("¡Hasta luego!").set_should_end_session(True).response
        elif phrase in GOODBYE_PHRASES:
            return handler_input.response_builder.speak(GOODBYE_MESSAGE).set_should_end_session(True).response
        elif not question:
            speak_output = "No entendí la pregunta. ¿Puedes repetirla?"
            return handler_input.response_builder.speak(speak_output).ask(speak_output).response

        if client is None:
            logger.error("Anthropic API key is missing or malformed")
            return handler_input.response_builder.speak(NO_KEY_MESSAGE).set_should_end_session(True).response

        keep_open = False
        try:
            speak_output = ask_claude(handler_input, question, deadline, resume)
            keep_open = True
        except ClaudeTooSlow:
            logger.warning("Claude timed out")
            speak_output = SLOW_MESSAGE
            keep_open = True
        except anthropic.AuthenticationError:
            logger.error("Anthropic rejected the API key")
            speak_output = NO_KEY_MESSAGE
        except anthropic.APIStatusError as e:
            logger.error("Claude API error %s: %s", e.status_code, e.message)
            if _is_out_of_credit(e):
                speak_output = NO_CREDIT_MESSAGE
            elif e.status_code in (429, 529):
                speak_output = "Claude está ocupado en este momento. Intenta de nuevo en unos segundos."
            else:
                speak_output = "Tuve un problema al hablar con Claude. Intenta de nuevo."
        except anthropic.APIConnectionError as e:
            # Only the type: the full error could include request headers.
            logger.error("Could not reach Claude API: %s", type(e).__name__)
            speak_output = "No pude conectarme con Claude. Intenta de nuevo."

        # After an answer the microphone stays open a few seconds for the next question. There is no
        # reprompt on purpose: if nobody speaks, the session just ends in silence.
        return (
            handler_input.response_builder
                .speak(speak_output)
                .set_should_end_session(not keep_open)
                .response
        )


class HelpIntentHandler(AbstractRequestHandler):
    """Handler for Help Intent."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return ask_utils.is_intent_name("AMAZON.HelpIntent")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        speak_output = "Hazme una pregunta que empiece, por ejemplo, con dime, qué es, quién, o cómo. ¿Qué quieres saber?"

        return (
            handler_input.response_builder
                .speak(speak_output)
                .ask(speak_output)
                .response
        )


class CancelOrStopIntentHandler(AbstractRequestHandler):
    """Single handler for Cancel, Stop and Navigate Home Intent."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return (ask_utils.is_intent_name("AMAZON.CancelIntent")(handler_input) or
                ask_utils.is_intent_name("AMAZON.StopIntent")(handler_input) or
                ask_utils.is_intent_name("AMAZON.NavigateHomeIntent")(handler_input))

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        speak_output = "¡Hasta luego!"

        return (
            handler_input.response_builder
                .speak(speak_output)
                .set_should_end_session(True)
                .response
        )

class FallbackIntentHandler(AbstractRequestHandler):
    """Single handler for Fallback Intent."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return ask_utils.is_intent_name("AMAZON.FallbackIntent")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In FallbackIntentHandler")
        speech = "No entendí. Prueba a empezar con dime, o con qué es. ¿Qué quieres saber?"
        reprompt = "No te escuché bien. ¿Qué quieres saber?"

        return handler_input.response_builder.speak(speech).ask(reprompt).response

class SessionEndedRequestHandler(AbstractRequestHandler):
    """Handler for Session End."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return ask_utils.is_request_type("SessionEndedRequest")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response

        # Any cleanup logic goes here.

        return handler_input.response_builder.response


class IntentReflectorHandler(AbstractRequestHandler):
    """The intent reflector is used for interaction model testing and debugging.
    It will simply repeat the intent the user said. You can create custom handlers
    for your intents by defining them above, then also adding them to the request
    handler chain below.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return ask_utils.is_request_type("IntentRequest")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        intent_name = ask_utils.get_intent_name(handler_input)
        speak_output = "Se activó " + intent_name + "."

        return (
            handler_input.response_builder
                .speak(speak_output)
                # .ask("add a reprompt if you want to keep the session open for the user to respond")
                .response
        )


class CatchAllExceptionHandler(AbstractExceptionHandler):
    """Generic error handling to capture any syntax or routing errors. If you receive an error
    stating the request handler chain is not found, you have not implemented a handler for
    the intent being invoked or included it in the skill builder below.
    """
    def can_handle(self, handler_input, exception):
        # type: (HandlerInput, Exception) -> bool
        return True

    def handle(self, handler_input, exception):
        # type: (HandlerInput, Exception) -> Response
        logger.error(exception, exc_info=True)

        speak_output = "Lo siento, tuve un problema. Intenta de nuevo."

        return (
            handler_input.response_builder
                .speak(speak_output)
                .ask(speak_output)
                .response
        )

# The SkillBuilder object acts as the entry point for your skill, routing all request and response
# payloads to the handlers above. Make sure any new handlers or interceptors you've
# defined are included below. The order matters - they're processed top to bottom.


# The API client is only used to ask Alexa for the Echo's time zone.
sb = CustomSkillBuilder(api_client=DefaultApiClient())

sb.add_request_handler(LaunchRequestHandler())
sb.add_request_handler(ChatIntentHandler())
sb.add_request_handler(HelpIntentHandler())
sb.add_request_handler(CancelOrStopIntentHandler())
sb.add_request_handler(FallbackIntentHandler())
sb.add_request_handler(SessionEndedRequestHandler())
sb.add_request_handler(IntentReflectorHandler()) # make sure IntentReflectorHandler is last so it doesn't override your custom intent handlers

sb.add_exception_handler(CatchAllExceptionHandler())

lambda_handler = sb.lambda_handler()

_startup_seconds = time.monotonic() - _MODULE_START
