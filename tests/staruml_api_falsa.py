# API local de StarUML 8.1 simulada (la que usa el modo en vivo), con la misma forma que la real:
#   POST /request_api_token {appName}            -> {success, data: token}   (404 en StarUML 7)
#   POST /execute_script {code}  (Bearer token)  -> {success, data: {result, error, output}}
#   POST /get_all_diagrams_info                  -> {success, data: [{id, type, name, description}]}
#   POST /get_diagram_image_by_id {diagramId}    -> {success, data: <PNG en base64>}
# Sin token valido responde 401. No ejecuta JavaScript: reconoce los scripts que manda staruml_mcp/vivo.py y para
# cualquier otro usa `scripts` (funcion codigo -> valor). Como la consola de StarUML, el resultado llega como texto
# y un texto va entre comillas.
import base64
import json
import os
import re
import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def png(ancho=3, alto=2):
    fila = b'\x00' + b'\xff\xff\xff' * ancho
    datos = zlib.compress(fila * alto)

    def trozo(tipo, d):
        return struct.pack('>I', len(d)) + tipo + d + struct.pack('>I', zlib.crc32(tipo + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + trozo(b'IHDR', struct.pack('>IIBBBBB', ancho, alto, 8, 2, 0, 0, 0))
            + trozo(b'IDAT', datos) + trozo(b'IEND', b''))


def _ids(o, res):
    if isinstance(o, dict):
        if isinstance(o.get('_id'), str):
            res.add(o['_id'])
        for v in o.values():
            _ids(v, res)
    elif isinstance(o, list):
        for v in o:
            _ids(v, res)
    return res


def _diagramas(o, res):
    if isinstance(o, dict):
        if 'Diagram' in str(o.get('_type', '')):
            res.append({'id': o['_id'], 'type': o['_type'], 'name': o.get('name', ''), 'description': ''})
        for v in o.values():
            _diagramas(v, res)
    elif isinstance(o, list):
        for v in o:
            _diagramas(v, res)
    return res


class StarUMLFalso:
    def __init__(self, archivo=None, modificado=False, filename_asignable=False, version7=False):
        self.archivo = os.path.abspath(archivo) if archivo else None
        self.modificado = modificado
        self.filename_asignable = filename_asignable  # StarUML 8.1 real: no se sabe; por omision se queda en null
        self.selector_abierto = False                 # project:open abre el selector de archivos (8.1)
        self.version7 = version7
        self.modelo = None           # JSON cargado
        self.diagrama_actual = None  # id
        self.tokens_dados = 0
        self.token = None
        self.scripts = None          # funcion codigo -> valor (o excepcion -> error)
        self.llamadas = []
        self.perder_ids = set()      # ids que "StarUML" no logra cargar
        if self.archivo and os.path.exists(self.archivo):
            self._abrir(self.archivo)
        self.modificado = modificado
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), self._manejador())
        self.puerto = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()

    def cerrar(self):
        self.srv.shutdown()
        self.srv.server_close()

    def reiniciar(self):
        """Como reiniciar StarUML: el token que se dio ya no vale."""
        self.token = None

    def _abrir(self, ruta):
        with open(ruta, encoding='utf-8') as f:
            self.modelo = json.load(f)
        self.archivo = os.path.abspath(ruta)
        self.modificado = False
        dg = _diagramas(self.modelo, [])
        self.diagrama_actual = dg[0]['id'] if dg else None

    def _ejecutar(self, codigo):
        if 'diagrama_actual' in codigo and 'getFilename' in codigo:
            d = next((x for x in _diagramas(self.modelo or {}, []) if x['id'] == self.diagrama_actual), None)
            return json.dumps({'archivo': self.archivo, 'modificado': self.modificado, 'version': '8.1.0',
                               'proyecto': (self.modelo or {}).get('_id'),
                               'diagrama_actual': d and {'id': d['id'], 'nombre': d['name'], 'tipo': d['type']}})
        if 'app.commands.execute("project:open"' in codigo:
            self.selector_abierto = True  # como StarUML 8.1: ignora la ruta y abre su selector
            return True
        if 'app.project.filename = p' in codigo:
            if self.filename_asignable:
                self.archivo = json.loads(re.search(r'var p = (".*?");', codigo).group(1))
            return True
        if 'app.project.loadFromJson(' in codigo:
            datos = codigo[codigo.index('loadFromJson(') + len('loadFromJson('):codigo.rindex('); true')]
            self.modelo = json.loads(datos)
            self.archivo = None  # como un proyecto nuevo: sin archivo
            self.modificado = False
            return True
        if 'faltan' in codigo:
            pedidos = json.loads(re.search(r'var ids = (\[.*?\]);', codigo).group(1))
            hay = _ids(self.modelo or {}, set()) - self.perder_ids
            faltan = [i for i in pedidos if i not in hay]
            return json.dumps({'archivo': self.archivo, 'modificado': self.modificado, 'faltan': len(faltan),
                               'ejemplos': faltan[:5]})
        if self.scripts:
            return self.scripts(codigo)
        raise RuntimeError('ReferenceError: script no simulado')

    def _manejador(self):
        falso = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _responder(self, estado, cuerpo):
                b = json.dumps(cuerpo).encode('utf-8')
                self.send_response(estado)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_POST(self):
                datos = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                falso.llamadas.append(self.path)
                if self.path == '/request_api_token':
                    if falso.version7:
                        return self._responder(404, {'success': False})
                    falso.tokens_dados += 1
                    falso.token = f'tok{falso.tokens_dados}'
                    return self._responder(200, {'success': True, 'data': falso.token})
                if not falso.version7 and self.headers.get('Authorization') != f'Bearer {falso.token}':
                    return self._responder(401, {'success': False, 'error': 'Unauthorized'})
                if self.path == '/execute_script':
                    if falso.version7:
                        return self._responder(404, {'success': False})
                    try:
                        v = falso._ejecutar(datos['code'])
                        return self._responder(200, {'success': True, 'data': {
                            'result': json.dumps(v), 'error': None, 'output': [{'level': 'log', 'message': 'hola'}]}})
                    except Exception as e:  # como una excepcion del script en StarUML
                        return self._responder(200, {'success': True, 'data': {'result': None, 'error': str(e), 'output': []}})
                if self.path == '/get_all_diagrams_info':
                    return self._responder(200, {'success': True, 'data': _diagramas(falso.modelo or {}, [])})
                if self.path == '/get_diagram_image_by_id':
                    if datos.get('diagramId') not in {d['id'] for d in _diagramas(falso.modelo or {}, [])}:
                        return self._responder(200, {'success': False, 'error': 'Diagram not found'})
                    return self._responder(200, {'success': True, 'data': base64.b64encode(png()).decode()})
                return self._responder(404, {'success': False, 'error': 'Not found'})
        return H
