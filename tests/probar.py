"""Pruebas sin red: simula las respuestas HTTP de Anthropic y eventos de Alexa en espanol.
Uso: python probar.py <carpeta con lambda_function.py>"""
import importlib, io, json, logging, os, pathlib, socket, sys, tempfile, time, warnings
warnings.filterwarnings("ignore")
D = pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0, str(D)); sys.dont_write_bytecode = True
def blocked(*a, **k): raise AssertionError("INTENTO DE USAR LA RED")
socket.socket.connect = blocked; socket.create_connection = blocked; socket.getaddrinfo = blocked
for k in list(os.environ):
    if k.startswith("ANTHROPIC"): del os.environ[k]
FAKE = "CLAVE-FALSA-DE-PRUEBA-000000"
try: import httpx2 as hx
except ImportError: import httpx as hx
import anthropic
logs = io.StringIO(); logging.basicConfig(stream=logs, level=logging.INFO, force=True)
os.environ["ANTHROPIC_API_KEY"] = FAKE
import lambda_function as L
print("SDK anthropic", anthropic.__version__, "| Python", sys.version.split()[0], "| carga %.2fs" % L._startup_seconds)
res = []; seen = []
def check(name, cond, info=""):
    res.append(bool(cond)); print("OK   " if cond else "FALLA", name, "|", info)
def ev(kind="IntentRequest", intent=None, slot=None, attrs=None, new=True, loc="es-US", slot_name="pregunta"):
    r = {"type": kind, "requestId": "r1", "timestamp": "2026-12-15T03:00:00Z", "locale": loc}
    if intent: r["intent"] = {"name": intent, "confirmationStatus": "NONE", "slots": {slot_name: {"name": slot_name, "confirmationStatus": "NONE", **({"value": slot} if slot else {})}}}
    if kind == "SessionEndedRequest": r["reason"] = "USER_INITIATED"
    app = {"applicationId": "amzn1.ask.skill.prueba"}; u = {"userId": "usuario-prueba"}
    return {"version": "1.0", "session": {"new": new, "sessionId": "s1", "application": app, "user": u, "attributes": attrs or {}},
            "context": {"System": {"application": app, "user": u, "device": {"deviceId": "d", "supportedInterfaces": {}}, "apiEndpoint": "https://api.amazonalexa.com"}}, "request": r}
def mock(status=200, text="Es una región del espacio.", body=None, delay=0, exc=None, content=None, stop="end_turn"):
    def h(req):
        seen.append(req)
        if delay: time.sleep(delay)
        if exc: raise exc("fallo simulado")
        b = body or {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "stop_reason": stop, "stop_sequence": None,
             "content": content if content is not None else [{"type": "thinking", "thinking": "", "signature": "abc"}, {"type": "text", "text": text}], "usage": {"input_tokens": 1, "output_tokens": 1}}
        return hx.Response(status, json=b)
    L.client = anthropic.Anthropic(api_key=FAKE, max_retries=0, timeout=L.CLAUDE_TIMEOUT_SECONDS, http_client=hx.Client(transport=hx.MockTransport(h)))
def ask(e):
    r = L.lambda_handler(e, None); json.dumps(r); resp = r["response"]
    return (resp.get("outputSpeech") or {}).get("ssml", ""), resp.get("shouldEndSession"), r
def err(t, m, d=None): return {"type": "error", "error": {"type": t, "message": m, **({"details": d} if d else {})}}

for loc in ("es-US", "es-MX", "es-ES"):
    mock(); s, end, r = ask(ev(intent="QueEsIntent", slot="un agujero negro", loc=loc))
    check("pregunta normal " + loc, s == "<speak>Es una región del espacio.</speak>" and end is True, s)
b = json.loads(seen[-1].content)
check("se envia a Anthropic con modelo y pregunta correctos", seen[-1].url.host == "api.anthropic.com" and b["model"] == "claude-haiku-5-5" and b["messages"][-1]["content"] == "qué es un agujero negro" and b["output_config"] == {"effort": "low"} and "español" in b["system"], b["messages"])
for i, v, exp in (("QuienIntent","inventó el teléfono","quién inventó el teléfono"),("CuandoIntent","murió gabriela mistral","cuándo murió gabriela mistral"),("ChatIntent","cuánto mide la torre eiffel","cuánto mide la torre eiffel")):
    mock(); ask(ev(intent=i, slot=v)); got = json.loads(seen[-1].content)["messages"][-1]["content"]; check("conserva palabra interrogativa " + i, got == exp, got)
mock(); s, end, _ = ask(ev(intent="LibreIntent", slot="nosotros en el futuro seremos más jóvenes", slot_name="texto")); got = json.loads(seen[-1].content)["messages"][-1]["content"]; check("modo libre (LibreIntent, slot texto)", got == "nosotros en el futuro seremos más jóvenes" and end is True, got)
mock(text="**Hola** <b> & # adiós"); s, *_ = ask(ev(intent="ChatIntent", slot="x")); check("limpia markdown y escapa SSML", "*" not in s and "&lt;" in s and "&amp;" in s, s)
for n, e in (("abrir", ev("LaunchRequest")), ("ayuda", ev(intent="AMAZON.HelpIntent")), ("fallback", ev(intent="AMAZON.FallbackIntent")), ("sin pregunta", ev(intent="ChatIntent"))):
    s, end, _ = ask(e); check(n + " (deja la sesion abierta)", "¿" in s and end is False, s)
for n in ("Stop", "Cancel", "NavigateHome"):
    s, end, _ = ask(ev(intent=f"AMAZON.{n}Intent")); check(n, "Hasta luego" in s and end is True, s)
s, *_ = ask(ev("SessionEndedRequest")); check("fin de sesion", s == "")
for n, kw, exp in (("clave rechazada 401", dict(status=401, body=err("authentication_error","invalid x-api-key")), "clave"),
    ("sin creditos 402", dict(status=402, body=err("billing_error","x")), "créditos"),
    ("sin creditos 400", dict(status=400, body=err("invalid_request_error","Your credit balance is too low")), "créditos"),
    ("tope de gasto 429", dict(status=429, body=err("rate_limit_error","x",{"error_code":"enforced_spend_limit_reached"})), "límite de gasto"),
    ("limite de uso 429", dict(status=429, body=err("rate_limit_error","x")), "ocupado"),
    ("saturado 529", dict(status=529, body=err("overloaded_error","x")), "ocupado"),
    ("error 500", dict(status=500, body=err("api_error","x")), "problema"),
    ("error 400 comun", dict(status=400, body=err("invalid_request_error","x")), "problema"),
    ("sin conexion", dict(exc=hx.ConnectError), "conectarme"),
    ("timeout de red", dict(exc=hx.ReadTimeout), "demoró"),
    ("rechazo del modelo", dict(stop="refusal", content=[]), "no puedo ayudar"),
    ("respuesta vacia", dict(stop="max_tokens", content=[{"type":"thinking","thinking":"","signature":"a"}]), "No se me ocurrió")):
    mock(**kw); s, end, _ = ask(ev(intent="ChatIntent", slot="hola")); check(n, exp in s and end is True, s)
mock(delay=12); L._startup_seconds = 0; t = time.monotonic(); s, *_ = ask(ev(intent="ChatIntent", slot="hola")); dt = time.monotonic() - t
check("Claude lento: corta antes de 8 s", "demoró" in s and dt < 7.2, "%.2fs %s" % (dt, s))
mock(delay=12); L._startup_seconds = 2.0; t = time.monotonic(); ask(ev(intent="ChatIntent", slot="hola")); dt = time.monotonic() - t
check("arranque en frio de 2 s: total < 8 s", dt + 2 < 7.2 and L._startup_seconds == 0, "%.2fs + 2s" % dt)
mock(); _, _, r = ask(ev(intent="ChatIntent", slot="uno")); n0 = len(seen)
ask(ev(intent="ChatIntent", slot="dos", attrs=r["sessionAttributes"], new=False)); m = json.loads(seen[-1].content)["messages"]
check("historial valido", [x["role"] for x in m] == ["user","assistant","user"], len(m))
# clave: archivo ausente, vacio, con BOM, con salto de linea interno
del os.environ["ANTHROPIC_API_KEY"]
with tempfile.TemporaryDirectory(dir=str(pathlib.Path(__file__).parent)) as td:
    f = pathlib.Path(td)/"anthropic_key.txt"; L.KEY_FILE = str(f)
    check("sin archivo de clave", L._load_api_key() is None)
    for n, c, ok in (("archivo vacio", b"", 0), ("con BOM y salto final", b"\xef\xbb\xbf" + FAKE.encode() + b"\r\n", 1), ("salto interno", FAKE.encode() + b"\nXX", 0), ("UTF-16", FAKE.encode("utf-16"), 0)):
        f.write_bytes(c); check("clave: " + n, (L._load_api_key() == FAKE) == bool(ok) and (ok or L._load_api_key() is None))
L.client = None; s, end, _ = ask(ev(intent="ChatIntent", slot="hola")); check("sin clave: avisa y cierra", "clave de Claude no está" in s and end, s)
check("la clave nunca aparece en los logs", FAKE not in logs.getvalue(), "%d caracteres de log" % len(logs.getvalue()))
print(f"\nRESULTADO: {sum(res)} de {len(res)} pruebas correctas"); sys.stdout.flush(); os._exit(0 if all(res) else 1)
