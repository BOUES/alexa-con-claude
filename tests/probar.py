"""Pruebas sin red: simula las respuestas HTTP de Anthropic y eventos de Alexa en espanol.
Uso: python probar.py <carpeta con lambda_function.py> [1|2]   (1 o 2: solo esa parte; se pueden correr a la vez)"""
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

PARTE = sys.argv[2] if len(sys.argv) > 2 else ""
if PARTE != "2":
    for loc in ("es-US", "es-MX", "es-ES"):
        mock(); s, end, r = ask(ev(intent="QueEsIntent", slot="un agujero negro", loc=loc))
        check("pregunta normal " + loc, s == "<speak>Es una región del espacio.</speak>" and end is False and "reprompt" not in r["response"], s)
    b = json.loads(seen[-1].content)
    check("se envia a Anthropic con modelo y pregunta correctos", seen[-1].url.host == "api.anthropic.com" and b["model"] == "claude-haiku-5-5" and b["messages"][-1]["content"] == "qué es un agujero negro" and b["output_config"] == {"effort": "low"} and "español" in b["system"], b["messages"])
    for i, v, exp in (("QuienIntent","inventó el teléfono","quién inventó el teléfono"),("CuandoIntent","murió gabriela mistral","cuándo murió gabriela mistral"),("ChatIntent","cuánto mide la torre eiffel","cuánto mide la torre eiffel")):
        mock(); ask(ev(intent=i, slot=v)); got = json.loads(seen[-1].content)["messages"][-1]["content"]; check("conserva palabra interrogativa " + i, got == exp, got)
    mock(); s, end, _ = ask(ev(intent="LibreIntent", slot="nosotros en el futuro seremos más jóvenes", slot_name="texto")); got = json.loads(seen[-1].content)["messages"][-1]["content"]; check("modo libre (LibreIntent, slot texto)", got == "nosotros en el futuro seremos más jóvenes" and end is False, got)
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
        ):
        mock(**kw); s, end, _ = ask(ev(intent="ChatIntent", slot="hola")); check(n, exp in s and end is True, s)
    for n, kw, exp in (("timeout de red", dict(exc=hx.ReadTimeout), "Todavía estoy buscando"), ("rechazo del modelo", dict(stop="refusal", content=[]), "no puedo ayudar"),
        ("respuesta vacia", dict(stop="max_tokens", content=[{"type":"thinking","thinking":"","signature":"a"}]), "No se me ocurrió")):
        mock(**kw); s, end, _ = ask(ev(intent="ChatIntent", slot="hola")); check(n + " (sesion abierta)", exp in s and end is False, s)
    mock(delay=12); L._startup_seconds = 0; t = time.monotonic(); s, *_ = ask(ev(intent="ChatIntent", slot="hola")); dt = time.monotonic() - t
    check("Claude lento: corta antes de 8 s", "Todavía estoy buscando" in s and dt < 7.2, "%.2fs %s" % (dt, s))
    mock(delay=12); L._startup_seconds = 2.0; t = time.monotonic(); ask(ev(intent="ChatIntent", slot="hola")); dt = time.monotonic() - t
    check("arranque en frio de 2 s: total < 8 s", dt + 2 < 7.2 and L._startup_seconds == 0, "%.2fs + 2s" % dt)
    L._memory.clear(); mock(); _, _, r = ask(ev(intent="ChatIntent", slot="uno")); n0 = len(seen)
    ask(ev(intent="ChatIntent", slot="dos", attrs=r["sessionAttributes"], new=False)); m = json.loads(seen[-1].content)["messages"]
    check("historial valido", [x["role"] for x in m] == ["user","assistant","user"], len(m))
    check("el historial es solo texto", all(isinstance(x["content"], str) for x in m), m)
if PARTE != "1":
    def last(): return json.loads(seen[-1].content)
    # --- internet ---
    mock(); ask(ev(intent="ChatIntent", slot="hola"))
    b = last(); check("ofrece la busqueda web, una por pregunta", b["tools"] == [{"type": "web_search_20260318", "name": "web_search", "max_uses": 1, "allowed_callers": ["direct"]}], b["tools"])
    check("sabe la fecha", str(time.gmtime().tm_year) in b["system"] and "UTC" in b["system"], b["system"][-110:])
    busq = [{"type": "text", "text": "Voy a buscarlo."}, {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "dolar hoy"}},
        {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [{"type": "web_search_result", "url": "https://e.com", "title": "T", "encrypted_content": "X" * 30000, "page_age": None}]},
        {"type": "text", "text": "El dólar está a "}, {"type": "text", "text": "novecientos pesos", "citations": [{"type": "web_search_result_location", "url": "https://e.com", "title": "T", "encrypted_index": "E", "cited_text": "c"}]}, {"type": "text", "text": ", según el banco."}]
    L._memory.clear(); mock(content=busq); s, end, r = ask(ev(intent="ChatIntent", slot="a cuánto está el dólar"))
    check("respuesta con busqueda: sin preambulo y bien unida", s == "<speak>El dólar está a novecientos pesos, según el banco.</speak>", s)
    check("los resultados no van en la sesion (limite 24 KB)", len(json.dumps(r)) < 2000, "%d bytes" % len(json.dumps(r)))
    falla = busq[:2] + [{"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": {"type": "web_search_tool_result_error", "error_code": "unavailable"}}, {"type": "text", "text": "No pude encontrarlo."}]
    mock(content=falla); s, *_ = ask(ev(intent="ChatIntent", slot="x")); check("busqueda con error", s == "<speak>No pude encontrarlo.</speak>", s)
    L._time_zones["d"] = "America/Mexico_City"; mock(); ask(ev(intent="ChatIntent", slot="clima")); b = last()
    check("usa la zona horaria del Echo", b["tools"][0]["user_location"] == {"type": "approximate", "timezone": "America/Mexico_City"} and "America/Mexico_City" in b["system"], b["system"][-60:])
    L._time_zones.clear()
    class UPS:
        def get_system_time_zone(self, d): return "America/Bogota"
    class HI:
        request_envelope = type("E", (), {"context": type("C", (), {"system": type("S", (), {"device": type("D", (), {"device_id": "d"})})})})
        service_client_factory = type("F", (), {"get_ups_service": lambda self: UPS()})()
    check("lee la zona horaria de Alexa", L._get_time_zone(HI) == "America/Bogota"); L._time_zones.clear()
    # --- continuidad ---
    L._memory.clear(); mock(); _, _, r = ask(ev(intent="QuienIntent", slot="es gabriela mistral"))
    ask(ev(intent="LibreIntent", slot="y dónde nació", slot_name="texto", attrs=r["sessionAttributes"], new=False)); m = last()["messages"]
    check("repregunta con contexto", [x["content"] for x in m] == ["quién es gabriela mistral", "Es una región del espacio.", "y dónde nació"], len(m))
    ask(ev(intent="ChatIntent", slot="otra")); check("recuerda al volver a abrir", len(last()["messages"]) == 5)
    L._memory["usuario-prueba"] = (time.time() - L.MEMORY_SECONDS - 1, L._memory["usuario-prueba"][1])
    ask(ev(intent="ChatIntent", slot="otra")); check("olvida despues de 15 minutos", len(last()["messages"]) == 1)
    at = {}
    for i in range(12): _, _, r = ask(ev(intent="ChatIntent", slot="p%d" % i, attrs=at, new=False)); at = r["sessionAttributes"]
    check("historial con tope, empieza por el usuario", len(at["history"]) == 16 and at["history"][0] == {"role": "user", "content": "p4"}, len(at["history"]))
    for w in ("no", "Muchas gracias", "eso es todo", "nada más"):
        n0 = len(seen); s, end, _ = ask(ev(intent="LibreIntent", slot=w, slot_name="texto", attrs=at, new=False)); check("despedida: " + w, "hasta luego" in s and end is True and len(seen) == n0, s)
    for w in ("termina la conversación", "finaliza la llamada", "Francisca, termina la llamada por favor", "cuelga", "corta la llamada", "fin de la conversación", "quiero terminar la conversación"):
        n0 = len(seen); s, end, _ = ask(ev(intent="LibreIntent", slot=w, slot_name="texto", attrs=at, new=False)); check("salida: " + w, s == "<speak>¡Hasta luego!</speak>" and end is True and len(seen) == n0, s)
    n0 = len(seen); ask(ev(intent="LibreIntent", slot="finaliza la llamada", slot_name="texto", attrs={"pending": "noticias"}, new=False)); check("salida con respuesta pendiente", len(seen) == n0)
    for i, w in (("ComoIntent", "termina la película titanic"), ("LibreIntent", "corta la carne en trozos"), ("CuandoIntent", "termina la llamada")):
        mock(); n0 = len(seen); s, end, _ = ask(ev(intent=i, slot=w, slot_name="texto", attrs=at, new=False)); check("no se confunde: " + w, len(seen) == n0 + 1 and end is False)
    L._startup_seconds = 5.0; ask(ev("LaunchRequest")); check("tras el saludo, la primera pregunta tiene el tiempo completo", L._startup_seconds == 0)
    # --- respuesta lenta y "sigue" ---
    def lento(attrs=None):
        s, end, r = ask(ev(intent="ChatIntent", slot="noticias", attrs=attrs, new=False)); return s, end, r["sessionAttributes"]
    T = L.CLAUDE_TIMEOUT_SECONDS; L.CLAUDE_TIMEOUT_SECONDS = 3.0
    for w, intent in (("sigue", "LibreIntent"), (None, "AMAZON.FallbackIntent")):
        L._memory.clear(); mock(delay=4, text="Noticia lista."); n0 = len(seen); s, end, at = lento(); check("lenta: deja abierta la sesion", "sigue" in s and end is False and at["pending"] == "noticias", s)
        s, end, r = ask(ev(intent=intent, slot=w, slot_name="texto", attrs=at, new=False))
        check("sigue (%s): entrega la misma llamada, sin pagar otra" % intent, "Noticia lista." in s and len(seen) == n0 + 1 and "pending" not in r["sessionAttributes"] and len(r["sessionAttributes"]["history"]) == 2, s)
    mock(delay=4); s, end, at = lento(); L._late_calls.clear(); mock(text="Segundo intento."); s, *_ = ask(ev(intent="LibreIntent", slot="sí", slot_name="texto", attrs=at, new=False))
    check("sigue sin llamada guardada: pregunta de nuevo", "Segundo intento." in s and last()["messages"][-1]["content"] == "noticias", s)
    class Rota:
        def result(self, timeout=None): raise anthropic.APIConnectionError(request=hx.Request("POST", "https://x"))
    L._late_calls["s1"] = Rota(); mock(text="Reconectado."); s, *_ = ask(ev(intent="LibreIntent", slot="sigue", slot_name="texto", attrs=at, new=False)); check("sigue con conexion rota: reintenta", "Reconectado." in s, s)
    mock(delay=4); s, end, at = lento(); mock(text="Otra cosa."); s, _, r = ask(ev(intent="ChatIntent", slot="qué hora es", attrs=at, new=False))
    check("pregunta nueva reemplaza a la pendiente", "Otra cosa." in s and last()["messages"][-1]["content"] == "qué hora es" and not L._late_calls, s)
    L.CLAUDE_TIMEOUT_SECONDS = T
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
