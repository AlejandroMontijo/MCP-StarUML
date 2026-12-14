# Modo en vivo: habla con la aplicacion de StarUML abierta por su API local (StarUML 8.1 o mas nueva).
# StarUML escucha solo en 127.0.0.1 (Preferencias > API Server, puerto 58321 por omision). La primera llamada pide un
# token: StarUML muestra un dialogo para permitir el acceso a "MCP StarUML". El token dura hasta que StarUML se
# reinicia; si responde 401 se pide otro una vez. StarUML 7 no tiene tokens (404) ni execute_script.
#
# Sirve para tres cosas: ver la imagen de un diagrama sin el CLI ni Chrome, saber que archivo tiene abierto y si tiene
# cambios sin guardar, y recargar en StarUML el .mdj que el MCP acaba de escribir (y comprobar que StarUML lo leyo
# completo). Sin dependencias: urllib de la biblioteca estandar.
import json
import logging
import os
import tempfile
import time
import urllib.error
import urllib.request

log = logging.getLogger('staruml_mcp')

PUERTO_POR_OMISION = 58321
NOMBRE_APP = 'MCP StarUML'  # aparece en el dialogo de StarUML que pide permitir el acceso
ESPERA_RECARGA = 15.0  # segundos maximos para que StarUML termine de abrir el archivo
HOST = 'http://127.0.0.1'  # StarUML escucha solo en IPv4 y localhost puede resolver a ::1

_token = None      # None: no se ha pedido; '' : StarUML 7, no hace falta
_token_puerto = None


class VivoError(Exception):
    """Falla al hablar con StarUML abierto (no corre, API apagada, acceso negado, script con error...)."""


class SinConexion(VivoError):
    """No hay API de StarUML en el puerto: StarUML cerrado o con la API apagada."""


def activo():
    """False si STARUML_MCP_API=0 (modo en vivo apagado)."""
    return os.environ.get('STARUML_MCP_API', '1').strip().lower() not in ('0', 'no', 'false', 'off')


def puerto():
    v = os.environ.get('STARUML_MCP_API_PORT', '').strip()
    if not v:
        return PUERTO_POR_OMISION
    try:
        p = int(v)
    except ValueError:
        raise VivoError(f'STARUML_MCP_API_PORT no es un numero: {v!r}') from None
    if not 0 < p < 65536:
        raise VivoError(f'STARUML_MCP_API_PORT fuera de rango: {p}')
    return p


def _timeout():
    try:
        return float(os.environ.get('STARUML_MCP_API_TIMEOUT', '') or 60)
    except ValueError:
        return 60.0


def _post(slug, datos, token, timeout):
    req = urllib.request.Request(f'{HOST}:{puerto()}{slug}', data=json.dumps(datos).encode('utf-8'), method='POST',
                                 headers={'Content-Type': 'application/json'})
    if token:
        req.add_header('Authorization', f'Bearer {token}')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, ConnectionError, OSError) as e:
        razon = getattr(e, 'reason', e)
        raise SinConexion(f'StarUML no responde en 127.0.0.1:{puerto()} ({razon}). Abre StarUML 8.1 o mas nueva y '
                          'revisa Preferencias > API Server (Run on Start y el puerto; si lo cambias, define '
                          'STARUML_MCP_API_PORT con el mismo).') from None


def _json(cuerpo):
    try:
        return json.loads(cuerpo.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return None


def _pedir_token(timeout):
    # el usuario tiene que contestar el dialogo de StarUML: se le da tiempo de sobra
    estado, cuerpo = _post('/request_api_token', {'appName': NOMBRE_APP}, None, max(timeout, 120))
    if estado == 404:
        return ''  # StarUML 7: sin tokens
    j = _json(cuerpo) or {}
    if estado != 200 or not j.get('success') or not isinstance(j.get('data'), str):
        raise VivoError('StarUML no dio acceso a su API' + (f": {j['error']}" if j.get('error') else f' (HTTP {estado})')
                        + '. Si saliste de su dialogo con Deny, vuelve a intentarlo y elige Allow.')
    return j['data']


def _token_actual(timeout, vencido=None):
    global _token, _token_puerto
    if _token_puerto != puerto() or (vencido is not None and _token == vencido):
        _token = None
    if _token is None:
        _token = _pedir_token(timeout)
        _token_puerto = puerto()
    return _token


def olvidar_token():
    global _token, _token_puerto
    _token = _token_puerto = None


def api(slug, datos=None, timeout=None):
    """Llama un comando de la API de StarUML y devuelve su campo data. Lanza SinConexion o VivoError."""
    if not activo():
        raise SinConexion('El modo en vivo esta apagado (STARUML_MCP_API=0).')
    timeout = timeout or _timeout()
    datos = datos or {}
    token = _token_actual(timeout)
    estado, cuerpo = _post(slug, datos, token, timeout)
    if estado == 401:  # StarUML se reinicio: el token ya no vale
        token = _token_actual(timeout, vencido=token)
        estado, cuerpo = _post(slug, datos, token, timeout)
    j = _json(cuerpo)
    if estado != 200 or not isinstance(j, dict) or not j.get('success'):
        detalle = (j or {}).get('error') if isinstance(j, dict) else None
        if estado == 404:
            raise VivoError(f'Esta version de StarUML no tiene el comando {slug} (execute_script pide StarUML 8.1 o mas nueva).')
        raise VivoError(f'StarUML rechazo {slug} (HTTP {estado})' + (f': {detalle}' if detalle else ''))
    return j.get('data')


def script(codigo, timeout=None):
    """Ejecuta JavaScript en StarUML (como su Script Console, QuickJS). Devuelve {'resultado', 'consola'}. El valor de
    la ultima expresion llega como texto; si el script hace JSON.stringify(...), 'resultado' ya viene decodificado."""
    d = api('/execute_script', {'code': codigo}, timeout) or {}
    consola = [f"[{o.get('level', 'log')}] {o.get('message', '')}" for o in d.get('output') or []]
    if d.get('error') is not None:
        raise VivoError('El script fallo en StarUML: ' + str(d['error']) + ('\n' + '\n'.join(consola) if consola else ''))
    res = d.get('result')
    if isinstance(res, str):
        # StarUML formatea el resultado como su consola: los textos llegan entre comillas
        try:
            res = json.loads(res)
            if isinstance(res, str):
                res = json.loads(res)
        except ValueError:
            pass
    return {'resultado': res, 'consola': consola}


_ESTADO_JS = ('JSON.stringify({archivo: app.project.getFilename(), modificado: app.repository.isModified(), '
              'version: app.version, proyecto: (function () { var p = app.project.getProject(); return p ? p._id : null })(), '
              'diagrama_actual: (function () { var d = app.diagrams.getCurrentDiagram(); '
              'return d ? {id: d._id, nombre: d.name, tipo: d.constructor.name} : null })()})')

# Ultimo .mdj que el MCP cargo en StarUML con loadFromJson: StarUML 8.1 lo deja sin archivo asociado
# (getFilename() da null), asi que se reconoce por la ruta recordada y el id de su Project. Se guarda tambien en un
# archivo para que otro proceso del MCP (otra sesion del cliente) lo reconozca.
_cargado = {}


def _archivo_estado():
    return os.environ.get('STARUML_MCP_VIVO_ESTADO') or os.path.join(tempfile.gettempdir(), 'staruml_mcp_vivo.json')


def _recordar(ruta, proyecto):
    _cargado.clear()
    _cargado.update(ruta=os.path.abspath(ruta), proyecto=proyecto)
    try:
        with open(_archivo_estado(), 'w', encoding='utf-8') as f:
            json.dump(_cargado, f)
    except OSError as err:
        log.info('no se pudo guardar el estado del modo en vivo: %s', err)


def _recuerdo():
    if _cargado:
        return _cargado
    try:
        with open(_archivo_estado(), encoding='utf-8') as f:
            r = json.load(f)
        return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def estado():
    """Que tiene abierto StarUML: {'archivo', 'modificado', 'version', 'diagrama_actual'}. SinConexion si no corre."""
    r = script(_ESTADO_JS)['resultado']
    if not isinstance(r, dict):
        raise VivoError(f'StarUML devolvio un estado inesperado: {r!r}')
    return r


def diagramas():
    return api('/get_all_diagrams_info') or []


def imagen(diagrama_id):
    """PNG (base64) del diagrama tal como lo dibuja StarUML ahora, con lo que no se ha guardado."""
    return api('/get_diagram_image_by_id', {'diagramId': diagrama_id})


def misma_ruta(a, b):
    if not a or not b:
        return False
    norm = lambda p: os.path.normcase(os.path.realpath(os.path.abspath(os.path.expanduser(p))))
    return norm(a) == norm(b)


def abierto_en_vivo(ruta):
    """Estado de StarUML si tiene abierto este archivo; None si no hay API, si esta apagada o si tiene otro archivo."""
    if not activo():
        return None
    try:
        e = estado()
    except SinConexion:
        return None
    except VivoError as err:
        log.info('modo en vivo no disponible: %s', err)
        return None
    if misma_ruta(e.get('archivo'), ruta):
        return e
    rec = _recuerdo() if not e.get('archivo') else {}
    if rec.get('proyecto') and e.get('proyecto') == rec['proyecto'] and misma_ruta(rec.get('ruta'), ruta):
        return dict(e, archivo=os.path.abspath(ruta), cargado_por_mcp=True)
    return dict(e, otro_archivo=True)


def modelo_en_memoria():
    """Texto JSON del proyecto tal como esta en StarUML (con lo que no se ha guardado), para respaldarlo antes de
    reemplazarlo."""
    r = script('JSON.stringify(app.repository.writeObject(app.project.getProject()))')['resultado']
    if isinstance(r, str):
        r = json.loads(r)
    if not isinstance(r, dict) or not r.get('_type'):
        raise VivoError('StarUML no devolvio el proyecto en memoria')
    return json.dumps(r, ensure_ascii=False, indent='\t')


def _ids(o, res):
    if isinstance(o, dict):
        if isinstance(o.get('_id'), str):
            res.append(o['_id'])
        for v in o.values():
            _ids(v, res)
    elif isinstance(o, list):
        for v in o:
            _ids(v, res)
    return res


def _revisar_carga(ruta, ids):
    """Despues de recargar: StarUML tiene el archivo, sin cambios pendientes y todos los ids del archivo."""
    codigo = ('(function () { var ids = ' + json.dumps(ids) + '; var faltan = []; '
              'for (var i = 0; i < ids.length; i++) { if (!app.repository.get(ids[i])) faltan.push(ids[i]) } '
              'return JSON.stringify({archivo: app.project.getFilename(), modificado: app.repository.isModified(), '
              'faltan: faltan.length, ejemplos: faltan.slice(0, 5)}) })()')
    return script(codigo)['resultado']


def recargar(ruta, datos, espera=None):
    """Carga en StarUML abierto el .mdj que se acaba de escribir y comprueba que lo leyo completo. Usa
    app.project.loadFromJson con el mismo contenido del archivo: en StarUML 8.1 el comando project:open no acepta una
    ruta (abre su selector de archivos y la API deja de contestar mientras esta abierto), y los scripts no leen
    archivos. StarUML queda sin archivo asociado: el MCP lo recuerda para las siguientes escrituras y la respuesta
    avisa que guardar desde StarUML pedira elegir el archivo."""
    ruta = os.path.abspath(ruta)
    ids = _ids(datos, [])
    # (StarUML 8.1 no deja asociar el archivo: asignar app.project.filename solo crea una propiedad suelta)
    script('app.project.loadFromJson(' + json.dumps(datos, ensure_ascii=False) + '); true')
    fin = time.monotonic() + (ESPERA_RECARGA if espera is None else espera)
    r = None
    while True:
        try:
            r = _revisar_carga(ruta, ids)
        except VivoError as err:
            r = {'error': str(err)}
        listo = isinstance(r, dict) and 'error' not in r and r.get('faltan') == 0
        if listo or time.monotonic() > fin:
            break
        time.sleep(0.3)
    res = {'recargado': bool(listo), 'metodo': 'loadFromJson', 'elementos': len(ids)}
    if not listo:
        res['problema'] = r
        return res
    if isinstance(datos, dict) and datos.get('_id'):
        _recordar(ruta, datos['_id'])
    if not misma_ruta(r.get('archivo'), ruta):
        res['aviso'] = ('StarUML muestra el modelo actualizado pero sin archivo asociado. El MCP puede seguir '
                        'escribiendo este .mdj; para guardar desde StarUML usa File > Save As y elige este mismo '
                        'archivo (o cierralo sin guardar y vuelve a abrirlo).')
    if r.get('modificado'):
        res['aviso_modificado'] = ('StarUML marca el proyecto como modificado despues de cargarlo: la siguiente '
                                   'escritura pedira guardarlo o descartarlo primero.')
    return res
