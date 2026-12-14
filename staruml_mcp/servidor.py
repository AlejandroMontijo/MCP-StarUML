#!/usr/bin/env python3
# Servidor MCP para StarUML (.mdj). Sin dependencias: JSON-RPC 2.0 por stdio.
# El cliente MCP lo arranca con: python3 "/ruta/a/MCP StarUML/server.py"
import base64
import json
import logging
import math
import os
import shutil
import sys
import tempfile
import time

from . import mdj as M          # noqa: E402
from . import proyecto as PR     # noqa: E402
from . import render as R       # noqa: E402
from . import codigo as C      # noqa: E402
from . import programa as P     # noqa: E402
from . import uml as U          # noqa: E402
from . import robustez as RB    # noqa: E402
from . import coherencia as CO  # noqa: E402
from . import vivo as V         # noqa: E402

VERSION = '2.3.0'
PROTOCOLOS = ('2025-06-18', '2025-03-26', '2024-11-05')
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # carpeta del repositorio
NIVELES_LOG = ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL')
log = logging.getLogger('staruml_mcp')

INSTRUCCIONES = (
    'Herramientas para leer, validar, editar, exportar, visualizar en tiempo real y sincronizar con codigo '
    'archivos .mdj de StarUML sin abrir la aplicacion. '
    'Las de edicion respaldan antes de escribir y validan al terminar. Con StarUML cerrado escriben directo; con '
    'StarUML abierto con ese mismo archivo, sin cambios sin guardar y con su API encendida (8.1+), escriben y StarUML '
    'lo recarga solo (staruml_en_vivo en la respuesta); en otro caso no escriben. '
    'StarUML abierto: staruml_vivo_info (que diagrama tiene en pantalla), staruml_vivo_imagen y staruml_vivo_script. '
    'Llama a staruml_reglas para ver las convenciones (UML, OOSE, secuencias, lineas y codigo). '
    'Flujo tipico: mdj_resumen -> mdj_modelo / mdj_secuencia -> staruml_ver_visual -> staruml_comparar_codigo -> editar -> mdj_validar. '
    'Diagrama de analisis (robustez) de un caso de uso: mdj_robustez_generar. '
    'Cualquier tipo de diagrama de StarUML (componentes, despliegue, estados, actividades, BPMN, ERD, C4, SysML...): '
    'mdj_catalogo -> mdj_diagrama_crear -> mdj_diagrama_generar o mdj_dibujar -> staruml_ver_visual -> mdj_validar.')


S = lambda **kw: {'type': 'string', **kw}
N = lambda **kw: {'type': 'number', **kw}
B = lambda **kw: {'type': 'boolean', **kw}
ARCHIVO = S(description='Ruta del archivo .mdj')
SALIDA = S(description='Opcional: escribir en este otro archivo en lugar de sobrescribir el original')
FORZAR = B(description='Escribir aunque StarUML este abierto (solo si no tiene este archivo cargado)')
PUNTOS = {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 2, 'maxItems': 2},
          'description': 'Puntos intermedios [[x,y],...]. Los extremos se calculan como StarUML.'}


def obj(props, req=()):
    return {'type': 'object', 'properties': props, 'required': list(req), 'additionalProperties': False}


def ro(title):
    return {'title': title, 'readOnlyHint': True, 'openWorldHint': False}


def rw(title, destructive=False):
    return {'title': title, 'readOnlyHint': False, 'destructiveHint': destructive, 'idempotentHint': False, 'openWorldHint': False}


TOOLS = []


def tool(name, desc, schema, ann):
    def deco(fn):
        TOOLS.append({'name': name, 'description': desc, 'inputSchema': schema, 'annotations': ann, 'fn': fn})
        return fn
    return deco


CLAVES_RUTA = ('archivo', 'archivo_a', 'archivo_b', 'svg', 'salida', 'carpeta', 'carpeta_salida', 'ruta_codigo')


def _dentro(ruta, carpeta):
    try:
        return os.path.commonpath([ruta, carpeta]) == carpeta
    except ValueError:  # otra unidad en Windows
        return False


def resolver_rutas(args):
    """Rutas absolutas. Las relativas de salida, carpetas y codigo se toman desde la carpeta del .mdj (o del SVG), porque
    el directorio de trabajo del servidor depende del cliente. Si STARUML_MCP_ALLOWED_DIRS esta definida (carpetas
    separadas por os.pathsep), ninguna ruta puede quedar fuera de ellas."""
    a = dict(args)
    for k in ('archivo', 'archivo_a', 'archivo_b', 'svg'):
        if isinstance(a.get(k), str) and a[k]:
            a[k] = os.path.abspath(os.path.expanduser(a[k]))
            if os.path.isdir(a[k]):
                raise M.MdjError(f'"{k}" es una carpeta, no un archivo: {a[k]}')
    base = next((os.path.dirname(a[k]) for k in ('archivo', 'svg') if isinstance(a.get(k), str) and a[k]), None)
    for k in ('salida', 'carpeta', 'carpeta_salida', 'ruta_codigo'):
        v = a.get(k)
        if isinstance(v, str) and v:
            v = os.path.expanduser(v)
            a[k] = os.path.abspath(v if os.path.isabs(v) or base is None else os.path.join(base, v))
    permitidas = [os.path.realpath(os.path.expanduser(d.strip()))
                  for d in os.environ.get('STARUML_MCP_ALLOWED_DIRS', '').split(os.pathsep) if d.strip()]
    if permitidas:
        for k in CLAVES_RUTA:
            if isinstance(a.get(k), str) and a[k] and not any(_dentro(os.path.realpath(a[k]), d) for d in permitidas):
                raise M.MdjError(f'"{k}" queda fuera de las carpetas permitidas (STARUML_MCP_ALLOWED_DIRS): {a[k]}')
    return a


def escribir(doc, a, extra=None):
    bk = doc.save(a.get('salida'), backup=True, force=bool(a.get('forzar')))
    log.info('guardado %s (respaldo: %s)', doc.path, bk)
    v = M.validar(doc, oose=False)
    res = {'guardado_en': doc.path, 'respaldo': bk,
           'validacion': {k: v[k] for k in ('ids', 'n_duplicados', 'n_colgantes', 'n_parent_mismatch')}}
    if getattr(doc, 'vivo', None):
        res['staruml_en_vivo'] = doc.vivo
    if extra:
        res.update(extra)
    return res


# ---------------------------------------------------------------------------
# Estado y reglas
# ---------------------------------------------------------------------------

@tool('staruml_estado', 'Dice si la aplicacion de StarUML esta abierta y, si su API esta encendida, que archivo '
      'tiene abierto y si tiene cambios sin guardar (en_vivo); donde estan el CLI de StarUML (con su version), Chrome '
      'y la carpeta de respaldos.', obj({}), ro('Estado de StarUML'))
def t_estado(a):
    cli = M.staruml_cli()
    abierto = M.staruml_gui_abierto()
    return {'staruml_abierto': abierto, 'en_vivo': _en_vivo() if abierto is not False else None,
            'cli_staruml': cli, 'version_staruml': M.version_staruml(cli),
            'chrome': M.chrome_bin(), 'carpeta_respaldos': M.BACKUP_DIR, 'version_mcp': VERSION}


def _en_vivo():
    try:
        return dict(V.estado(), api=f'127.0.0.1:{V.puerto()}')
    except V.VivoError as e:
        return {'api': None, 'motivo': str(e)}


# ---------------------------------------------------------------------------
# StarUML abierto (modo en vivo, por la API local de StarUML 8.1 o mas nueva)
# ---------------------------------------------------------------------------

def _vivo(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except V.VivoError as e:
        raise M.MdjError(str(e)) from None


@tool('staruml_vivo_info', 'StarUML abierto: archivo del proyecto, si tiene cambios sin guardar, version, el diagrama '
      'que el usuario tiene en pantalla (diagrama_actual) y todos los diagramas con su id, tipo y nombre. Sirve para '
      '"revisa el diagrama que tengo abierto" sin pedir ruta ni nombre. Pide StarUML 8.1+ con Preferencias > API Server; '
      'la primera vez StarUML pregunta si permite el acceso (Allow).', obj({}), ro('StarUML abierto'))
def t_vivo_info(a):
    e = _vivo(V.estado)
    return dict(e, diagramas=_vivo(V.diagramas))


@tool('staruml_vivo_imagen', 'PNG de un diagrama tal como lo dibuja StarUML abierto ahora, incluidos los cambios sin '
      'guardar. Sin diagrama, el que el usuario tiene en pantalla. Para un .mdj en disco usa staruml_ver_visual.',
      obj({'diagrama': S(description='Id o nombre del diagrama en StarUML (default: el que esta en pantalla)'),
           'salida': S(description='Ruta opcional para guardar el PNG (termina en .png)'),
           'max_lado': N(description='Lado maximo en pixeles (default 1600; se reduce con Chrome si esta)')}),
      rw('Imagen desde StarUML abierto', destructive=True))
def t_vivo_imagen(a):
    dg = a.get('diagrama')
    if dg:
        todos = [{'id': d.get('id') or d.get('_id'), 'name': d.get('name'), 'type': d.get('type') or d.get('_type')}
                 for d in _vivo(V.diagramas) if isinstance(d, dict)]
        elegido = [d for d in todos if d['id'] == dg] or [d for d in todos if d['name'] == dg]
        if not elegido:
            raise M.MdjError(f'StarUML no tiene un diagrama con id o nombre {dg!r}')
        if len(elegido) > 1:
            raise M.MdjError(f'Hay {len(elegido)} diagramas llamados {dg!r}; pide uno por id: '
                             + ', '.join(d.get('id', '?') for d in elegido))
        info = elegido[0]
    else:
        actual = _vivo(V.estado).get('diagrama_actual')
        if not actual:
            raise M.MdjError('StarUML no tiene ningun diagrama en pantalla')
        info = {'id': actual['id'], 'name': actual.get('nombre'), 'type': actual.get('tipo')}
    datos = _vivo(V.imagen, info['id']) or ''
    destino = R._validar_salida_png(a.get('salida'))
    png, tam = R.reducir_png(base64.b64decode(datos), a.get('max_lado', 1600))
    if destino:
        with open(destino, 'wb') as f:
            f.write(png)
    texto = {'diagrama': info.get('name'), 'id': info['id'], 'tipo': info.get('type'), 'tamano_px': tam,
             'tamano_entregado_px': R._png_tamano(png), 'guardado_en': destino}
    return {'__content__': [{'type': 'text', 'text': json.dumps(texto, ensure_ascii=False, indent=2)},
                            {'type': 'image', 'mimeType': 'image/png', 'data': base64.b64encode(png).decode()}]}


@tool('staruml_vivo_script', 'Ejecuta JavaScript en StarUML abierto (su Script Console, QuickJS) y devuelve el valor '
      'de la ultima expresion y lo que se imprimio con console. Globales: app (app.repository, app.project, app.engine, '
      'app.factory, app.diagrams, app.commands...), type y console. Sin require, timers, await ni archivos; se corta a '
      'los 30 s. Para modificar usa app.engine o app.factory (se puede deshacer con Edit > Undo); asignar campos '
      'directo no entra al Undo. Usa JSON.stringify(...) para datos. Los cambios quedan sin guardar en StarUML hasta que '
      'el usuario guarde. Referencia: https://docs.staruml.io/developing-extensions/scripting-api/',
      obj({'codigo': S(description='Codigo JavaScript')}, ['codigo']),
      rw('Script en StarUML abierto', destructive=True))
def t_vivo_script(a):
    return _vivo(V.script, a['codigo'])


@tool('staruml_reglas', 'Devuelve las convenciones de trabajo: formato del archivo, respaldo, lineas en diagramas de clases, '
      'reglas de robustez (OOSE), de secuencia, de estados y actividades y de los demas diagramas (componentes, '
      'despliegue...). Leer antes de editar.', obj({}), ro('Reglas de trabajo'))
def t_reglas(a):
    with open(os.path.join(RAIZ, 'docs', 'reglas.md'), encoding='utf-8') as f:
        return f.read()


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------

@tool('mdj_resumen', 'Lista los diagramas del .mdj (tipo, nombre, id, ruta, cuantas vistas, cual abre por defecto) '
      'y cuenta las clases por estereotipo.', obj({'archivo': ARCHIVO}, ['archivo']), ro('Resumen del .mdj'))
def t_resumen(a):
    return M.resumen(M.Doc(a['archivo']))


@tool('mdj_modelo', 'Clases y actores con estereotipo, atributos, metodos y documentacion; asociaciones con '
      'multiplicidades, roles y navegabilidad; generalizaciones y dependencias. Se puede filtrar por texto o paquete.',
      obj({'archivo': ARCHIVO, 'filtro': S(description='Texto que debe aparecer en el nombre'),
           'paquete': S(description='Nombre o id del paquete'),
           'limite': N(description='Maximo de elementos por lista (default 300); siguiente_desde indica si hay mas'),
           'desde': N(description='Posicion inicial para paginar (default 0)')}, ['archivo']), ro('Modelo'))
def t_modelo(a):
    return M.modelo(M.Doc(a['archivo']), a.get('filtro'), a.get('paquete'), int(a.get('limite') or 300), int(a.get('desde') or 0))


@tool('mdj_secuencia', 'Mensajes numerados de un diagrama de secuencia (origen, destino, tipo de cada lado, reply) y el orden '
      'de las lifelines.', obj({'archivo': ARCHIVO, 'diagrama': S(description='Nombre o id del diagrama de secuencia')},
                               ['archivo', 'diagrama']), ro('Secuencia'))
def t_secuencia(a):
    return M.secuencia(M.Doc(a['archivo']), a['diagrama'])


@tool('mdj_comportamiento', 'Estados (con su estado compuesto y actividades entry/do/exit) y transiciones (disparadores, '
      'guarda y efectos) de un diagrama de estados, o nodos (acciones, decisiones, bifurcaciones, particiones) y flujos '
      'con su guarda de un diagrama de actividades.',
      obj({'archivo': ARCHIVO, 'diagrama': S(description='Nombre o id del diagrama de estados o de actividades')},
          ['archivo', 'diagrama']), ro('Estados y actividades'))
def t_comportamiento(a):
    return M.comportamiento(M.Doc(a['archivo']), a['diagrama'])


@tool('mdj_catalogo', 'Tipos de diagrama que soporta StarUML (UML 2.5 y extensiones: BPMN, SysML, C4, ERD, flowchart, DFD, '
      'wireframe, mindmap, AWS, GCP) con su nombre corto. Con diagrama: la paleta de ese tipo, simbolo por simbolo, '
      'con su forma (caja o linea), que conecta cada linea y sobre que va cada simbolo que se pone encima de otro. '
      'Los nombres de simbolo sirven para mdj_dibujar.',
      obj({'diagrama': S(description='Opcional: tipo de diagrama (nombre corto como despliegue o tipo de StarUML)')}),
      ro('Catalogo de diagramas y simbolos'))
def t_catalogo(a):
    return U.catalogo(a.get('diagrama'))


@tool('mdj_geometria', 'Cajas (posicion y tamano) y lineas (puntos) de un diagrama, con el id de cada vista.',
      obj({'archivo': ARCHIVO, 'diagrama': S()}, ['archivo', 'diagrama']), ro('Geometria'))
def t_geometria(a):
    return M.geometria(M.Doc(a['archivo']), a['diagrama'])


@tool('mdj_buscar', 'Busca elementos del modelo por texto en el nombre y/o por tipo (UMLClass, UMLAssociation, UMLActor...). '
      'Devuelve ids para usarlos en otras herramientas.',
      obj({'archivo': ARCHIVO, 'texto': S(), 'tipo': S(), 'limite': N()}, ['archivo']), ro('Buscar'))
def t_buscar(a):
    return M.buscar(M.Doc(a['archivo']), a.get('texto'), a.get('tipo'), int(a.get('limite') or 60))


@tool('mdj_validar', 'Integridad (ids duplicados, referencias colgantes, _parent que no coincide) y del modelo (nombres '
      'repetidos en un mismo contenedor, que StarUML marca como UML002; carpeta de analisis de un caso de uso sin su '
      'carpeta en diseno; vistas que esconden los parametros de las operaciones) y, si oose=true, reglas de '
      'robustez: metodos o atributos donde no van (que metodos se admiten lo dice metodos; las clases de una carpeta '
      'de diseno no siguen estas reglas), mas de un control, asociaciones prohibidas o con flecha en los dos sentidos, '
      'fragmentos que no son loop en una secuencia de analisis (cada una es un solo camino), mensajes no validos, '
      'entity->entity sin asociacion, consultas sin reply, vistas de mensaje incompletas y llamadas sin activacion; '
      'ademas, reglas de diagramas de estados (inicial unico, finales sin salida, estados inalcanzables o sin salida, '
      'decisiones sin guarda, transiciones ambiguas) y de actividades (uniones y bifurcaciones implicitas, nodos '
      'inalcanzables, decisiones sin guarda). Siempre revisa tambien el metamodelo de StarUML: tipos desconocidos, '
      'elementos en campos que no los admiten, vistas que el diagrama no admite y lineas sin extremos validos; y lineas '
      'que salen de un elemento anidado hacia afuera de su contenedor (lo atraviesan).',
      obj({'archivo': ARCHIVO, 'oose': B(description='Revisar tambien reglas OOSE (default true)'),
           'metodos': S(enum=list(M.METODOS_OOSE),
                        description='Que metodos admite la regla OOSE. ninguno (default): ni boundary, ni control, ni '
                                    'entity, ni actores llevan metodos. control_getset: el control puede tener metodos, '
                                    'cada entity solo get/set/is de sus propios atributos (getX, setX, isX; se mira el '
                                    'nombre, no los parametros) y las boundary y los actores ninguno. control_entidad: '
                                    'el control y las entity pueden tener metodos (p. ej. los de persistencia que el '
                                    'control le pide a cada entity: guardarX, consultarX, actualizarX), sin exigir que '
                                    'sean get/set, y las boundary y los actores ninguno; que cada mensaje a una entity '
                                    'sea una operacion suya lo revisa mdj_secuencia_revisar con metodos=todos')},
          ['archivo']),
      ro('Validar'))
def t_validar(a):
    doc = M.Doc(a['archivo'])
    res = M.validar(doc, oose=a.get('oose', True) is not False, metodos=a.get('metodos') or 'ninguno')
    res['metamodelo'] = U.validar_metamodelo(doc)
    res['lineas_que_atraviesan_contenedores'] = U.lineas_que_salen(doc)
    return res


@tool('mdj_secuencia_revisar', 'Revisa que las secuencias cuadren con el modelo de clases: tipo de cada lifeline, '
      'relacion en el modelo (y su navegacion, salvo del control a una boundary y de una pantalla a su actor) para '
      'cada mensaje, mensajes al control que no son operaciones suyas o no llevan sus parametros (si el control no '
      'tiene operaciones, solo da un aviso), operaciones que nadie llama, argumentos que no salen de ningun lado y '
      'replies que no regresan a quien llamo o llegan cuando esa llamada ya termino. En las de analisis, ademas, el '
      'flujo: el actor solo le habla a la pantalla que esta a la vista (la de entrada, con una nota que diga desde '
      'donde se abre, o la ultima que mostro el control; cada vuelta de un loop termina donde empieza la siguiente), y '
      'cada flujo alterno empieza en el paso donde se desvia del flujo basico de su paquete, sin repetir los pasos de '
      'antes ni saltarse mensajes hasta desviarse. Con clases, tambien contra lo dibujado en ese diagrama. No repite '
      'lo que ya revisa mdj_validar.',
      obj({'archivo': ARCHIVO,
           'secuencias': {'type': 'array', 'items': S(),
                          'description': 'Nombres o ids de los diagramas de secuencia (default: todos los que tienen '
                                         'mensajes)'},
           'clases': S(description='Opcional: nombre o id de un diagrama de clases para revisar tambien contra lo '
                                   'dibujado en el'),
           'metodos': S(enum=list(CO.METODOS),
                        description='Que mensajes deben ser operaciones del receptor. control (default): los que '
                                    'recibe el control. todos: los que recibe cualquier clase que tenga operaciones. '
                                    'no: no se revisa. Los mostrarX a una boundary nunca se exigen'),
           'parametros': B(description='Avisar de argumentos que no salen de ningun lado (default true)')},
          ['archivo']),
      ro('Revisar secuencias contra el modelo'))
def t_secuencia_revisar(a):
    return CO.revisar_secuencias(M.Doc(a['archivo']), a.get('secuencias'), a.get('clases'),
                                 a.get('metodos') or 'control', a.get('parametros', True) is not False)


@tool('mdj_diff', 'Diferencias a nivel modelo entre dos .mdj: elementos quitados y agregados, cambios de nombre, '
      'multiplicidad, navegabilidad, documentacion y extremos de asociaciones, y cambios en el numero de vistas.',
      obj({'archivo_a': S(), 'archivo_b': S()}, ['archivo_a', 'archivo_b']), ro('Comparar'))
def t_diff(a):
    return M.diff(M.Doc(a['archivo_a']), M.Doc(a['archivo_b']))


# ---------------------------------------------------------------------------
# Exportar y revisar
# ---------------------------------------------------------------------------

@tool('staruml_exportar', 'Exporta diagramas con el CLI de StarUML (svg por defecto). diagrama = nombre o id; omitido o '
      '"todos" exporta todos. Tiene limite de tiempo.',
      obj({'archivo': ARCHIVO, 'carpeta': S(description='Carpeta de salida'), 'diagrama': S(),
           'formato': S(enum=['svg', 'png', 'jpeg', 'pdf'])}, ['archivo', 'carpeta']), rw('Exportar', destructive=True))
def t_exportar(a):
    return R.exportar(a['archivo'], a['carpeta'], a.get('diagrama'), a.get('formato') or 'svg')


@tool('svg_revisar', 'Revisa un SVG exportado contra el .mdj: lineas que cruzan notas o cajas, lineas sobre etiquetas, '
      'etiquetas encimadas, texto fuera de las notas y etiquetas sobre activaciones (secuencias).',
      obj({'svg': S(), 'archivo': ARCHIVO, 'diagrama': S()}, ['svg', 'archivo', 'diagrama']), ro('Revisar SVG'))
def t_svg_revisar(a):
    return R.revisar_svg(a['svg'], a['archivo'], a['diagrama'])


@tool('svg_recortar', 'Recorta una zona de un SVG a PNG con Chrome headless y devuelve la imagen para verla. '
      'x, y, ancho y alto en pixeles del SVG; sin ancho/alto toma todo. max_lado reduce la imagen (default 1600).',
      obj({'svg': S(), 'x': N(), 'y': N(), 'ancho': N(), 'alto': N(),
           'salida': S(description='Guardar el PNG aqui (termina en .png; reemplaza un PNG que ya exista, '
                                   'nunca otro tipo de archivo)'),
           'max_lado': N(), 'devolver_imagen': B(description='default true')}, ['svg']),
      rw('Recortar SVG', destructive=True))
def t_svg_recortar(a):
    r = R.recortar(a['svg'], a.get('x') or 0, a.get('y') or 0, a.get('ancho'), a.get('alto'), a.get('salida'),
                   a.get('max_lado', 1600))
    info = {'salida': r['salida'], 'region': r['region'], 'tamano_svg': r['tamano_svg']}
    content = [{'type': 'text', 'text': json.dumps(info, ensure_ascii=False)}]
    if a.get('devolver_imagen', True) is not False:
        content.append({'type': 'image', 'mimeType': 'image/png', 'data': base64.b64encode(r['png']).decode()})
    return {'__content__': content}


# ---------------------------------------------------------------------------
# Visualizacion e integracion con codigo
# ---------------------------------------------------------------------------

@tool('staruml_ver_visual', 'Visualiza un diagrama como imagen PNG. Si StarUML esta abierto con este archivo, sin '
      'cambios sin guardar y con su API encendida, la dibuja StarUML mismo (rapido, sin CLI ni Chrome, tamano real); si '
      'no, se exporta con el CLI de StarUML y se reduce a max_lado. Devuelve la imagen y sus metadatos (fuente: vivo o '
      'cli) para revisar el diseno a simple vista.',
      obj({'archivo': ARCHIVO, 'diagrama': S(description='Nombre o id del diagrama a visualizar'),
           'salida': S(description='Ruta opcional para guardar el PNG (termina en .png; reemplaza un PNG que ya '
                                   'exista, nunca otro tipo de archivo)'),
           'max_lado': N(description='Lado maximo en pixeles (default 1600)'),
           'forzar': B(description='Volver a exportar aunque el SVG de ese diagrama ya este en la cache'),
           'fuente': S(enum=['auto', 'vivo', 'cli'], description='auto (default): StarUML abierto si se puede, si no el '
                       'CLI; vivo: solo StarUML abierto; cli: siempre el CLI')},
          ['archivo', 'diagrama']), rw('Ver diagrama visual', destructive=True))
def t_ver_visual(a):
    r = R.ver_visual(a['archivo'], a['diagrama'], salida=a.get('salida'),
                     max_lado=a.get('max_lado', 1600), forzar=bool(a.get('forzar')), fuente=a.get('fuente', 'auto'))
    info = {
        'diagrama': r['diagrama'],
        'fuente': r['fuente'],
        'tipo': r['tipo'],
        'tamano_original_px': r['tamano_original'],
        'vistas_totales': r['vistas'],
        'elementos_destacados': r['elementos'],
        'guardado_en': r['salida']
    }
    content = [
        {'type': 'text', 'text': json.dumps(info, ensure_ascii=False, indent=2)},
        {'type': 'image', 'mimeType': 'image/png', 'data': base64.b64encode(r['png']).decode()}
    ]
    return {'__content__': content}


@tool('staruml_comparar_codigo', 'Compara un diagrama UML (de clases o de secuencia) contra codigo fuente '
      '(Java, Python, TypeScript/JavaScript, C#, Kotlin, Go): clases, atributos, metodos y constructores con su firma '
      '(parametros y retorno, con sobrecargas), tipos, asociaciones y llamadas de secuencia. Devuelve las diferencias '
      '(discrepancias_firma en los metodos) y que porcentaje coincide (porcentaje_sincronizacion).',
      obj({'archivo': ARCHIVO, 'diagrama': S(description='Nombre o id del diagrama de clases o secuencia'),
           'ruta_codigo': S(description='Carpeta o archivo de codigo fuente a comparar'),
           'lenguaje': S(enum=['auto', 'java', 'python', 'typescript', 'csharp', 'kotlin', 'go'], description='Lenguaje (default auto)')},
          ['archivo', 'diagrama', 'ruta_codigo']), ro('Comparar con codigo'))
def t_comparar_codigo(a):
    doc = M.Doc(a['archivo'])
    return C.comparar_diagrama_con_codigo(doc, a['diagrama'], a['ruta_codigo'], a.get('lenguaje', 'auto'))


@tool('staruml_diagrama_a_codigo', 'Genera esqueletos de codigo (Java, Python, TypeScript, C#) a partir de las clases, '
      'atributos, metodos y asociaciones de un diagrama de clases del .mdj. '
      'No reemplaza archivos que ya existen en carpeta_salida salvo con sobrescribir=true.',
      obj({'archivo': ARCHIVO, 'diagrama': S(description='Nombre o id del diagrama de clases'),
           'lenguaje': S(enum=['java', 'python', 'typescript', 'csharp'], description='Lenguaje de destino (default java)'),
           'carpeta_salida': S(description='Carpeta donde se guardaran los archivos de codigo generados'),
           'sobrescribir': B(description='Reemplazar los archivos que ya existan (default false: se omiten y se reportan)'),
           'paquete_codigo': S(description='Paquete Java o namespace C# de los archivos generados (default "modelo", en C# '
                                           '"Modelo"; vacio = sin paquete)')},
          ['archivo', 'diagrama']), rw('Generar codigo', destructive=True))
def t_diagrama_a_codigo(a):
    doc = M.Doc(a['archivo'])
    return C.generar_codigo_desde_diagrama(doc, a['diagrama'], a.get('lenguaje', 'java'), a.get('carpeta_salida'),
                                           bool(a.get('sobrescribir')), a.get('paquete_codigo', 'modelo'))


@tool('staruml_codigo_a_diagrama', 'Importa clases e interfaces, atributos con su tipo y metodos desde codigo fuente (Java, '
      'Python, TypeScript/JavaScript, C#, Kotlin, Go) hacia un paquete del .mdj y, si se da diagrama, las dibuja sin encimarlas. '
      'Solo agrega lo que falta: nunca quita clases, atributos ni metodos. Cada clase se busca solo en el paquete pedido; '
      'si corresponde a mas de una, no se toca y se avisa. '
      'A boundary, control y entity no se les agregan metodos (analisis de robustez).',
      obj({'archivo': ARCHIVO, 'ruta_codigo': S(description='Carpeta o archivo de codigo fuente a importar'),
           'paquete': S(description='Nombre o id del paquete destino en el .mdj'),
           'diagrama': S(description='Opcional: nombre del diagrama de clases donde agregarlas visualmente'),
           'lenguaje': S(enum=['auto', 'java', 'python', 'typescript', 'csharp', 'kotlin', 'go']),
           'modo': S(enum=['agregar', 'sincronizar'],
                     description='agregar (default): agrega lo que falte y completa los tipos vacios; sincronizar: '
                                 'ademas reemplaza el tipo de los atributos que ya tienen otro y reporta, sin quitarlo, '
                                 'lo que el codigo ya no tiene'),
           'metodos': B(description='Importar tambien los metodos (default true)'),
           'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'ruta_codigo', 'paquete']), rw('Importar codigo a diagrama', destructive=True))
def t_codigo_a_diagrama(a):
    doc = M.Doc(a['archivo'])
    info = C.importar_codigo_a_diagrama(doc, a['ruta_codigo'], a['paquete'], a.get('diagrama'), a.get('lenguaje', 'auto'),
                                        a.get('modo') or 'agregar', a.get('metodos', True) is not False)
    return escribir(doc, a, info)


@tool('staruml_programa_a_diagrama', 'Dibuja el diagrama de clases de un programa ya hecho (Java por defecto; tambien Python, '
      'TypeScript/JavaScript, C#, Kotlin y Go). Crea un paquete con los paquetes del programa y sus clases, interfaces y '
      'enumeraciones, con atributos y metodos (visibilidad, static, abstract), herencia, interfaces implementadas y las '
      'asociaciones que salen de los campos (rol y multiplicidad; una sola asociacion navegable en ambos sentidos cuando '
      'las dos clases se referencian). Acomoda las cajas por niveles (la clase base arriba) sin encimarlas y rutea las '
      'lineas por los canales libres para no cruzar otras cajas; las que aun asi cruzan alguna salen en '
      'lineas_que_cruzan_cajas de cada diagrama. Si el .mdj no existe, lo crea.',
      obj({'archivo': S(description='Proyecto .mdj donde se dibuja; si no existe se crea uno nuevo'),
           'ruta_codigo': S(description='Carpeta (o archivo) del programa'),
           'lenguaje': S(enum=['java', 'auto', 'python', 'typescript', 'csharp', 'kotlin', 'go'],
                         description='Lenguaje del programa (default java)'),
           'paquete': S(description='Nombre del paquete del modelo donde se crea todo (default: nombre de la carpeta)'),
           'diagrama': S(description='Nombre del diagrama (default "Diagrama de clases")'),
           'diagrama_por': S(enum=['programa', 'paquete'],
                             description='programa: un diagrama con todo; paquete: uno por paquete del programa, cada uno con '
                                         'las clases de otros paquetes con que se relaciona. Si se omite: por paquete cuando '
                                         'hay mas de 60 clases en varios paquetes, si no uno solo'),
           'atributos': B(description='Mostrar atributos (default true)'),
           'metodos': B(description='Mostrar metodos (default true)'),
           'solo_publicos': B(description='Solo atributos y metodos publicos (default false)'),
           'omitir_accesores': B(description='Ocultar getters y setters de los campos (default false)'),
           'asociaciones': B(description='Los campos cuyo tipo es otra clase del programa se dibujan como asociaciones '
                                         '(default true); con false quedan como atributos'),
           'dependencias': B(description='Dependencias por los tipos de parametros y retornos (default false)'),
           'incluir_pruebas': B(description='Incluir carpetas y clases de pruebas (default false)'),
           'reemplazar': B(description='Si el paquete ya existe, borrarlo y rehacerlo (default false)'),
           'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'ruta_codigo']), rw('Programa a diagrama', destructive=True))
def t_programa_a_diagrama(a):
    archivo = a['archivo']
    nuevo = not os.path.exists(archivo)
    tmp = None
    try:
        if nuevo:
            if not archivo.lower().endswith('.mdj'):
                raise M.MdjError(f'"archivo" debe terminar en .mdj: {archivo}')
            tmp = tempfile.mkdtemp(prefix='staruml_mcp_nuevo_')
            base = os.path.join(tmp, 'nuevo.mdj')
            with open(base, 'w', encoding='utf-8', newline='\n') as f:
                json.dump(P.proyecto_nuevo(os.path.splitext(os.path.basename(archivo))[0]), f, ensure_ascii=False, indent='\t')
            doc = M.Doc(base)
        else:
            doc = M.Doc(archivo)
        opciones = {k: a[k] for k in ('lenguaje', 'paquete', 'diagrama', 'diagrama_por') if a.get(k)}
        opciones.update({k: a[k] is not False for k in ('atributos', 'metodos', 'asociaciones') if k in a})
        opciones.update({k: bool(a[k]) for k in ('solo_publicos', 'omitir_accesores', 'dependencias', 'incluir_pruebas',
                                                  'reemplazar') if k in a})
        info = P.programa_a_diagrama(doc, a['ruta_codigo'], por_defecto=nuevo, **opciones)
        info['archivo_nuevo'] = nuevo
        if info['diagrama_por'] == 'programa' and info['diagramas'][0]['cajas'] > P.LIMITE_UN_DIAGRAMA:
            # partir por paquete solo sirve si las clases estan en varios paquetes; si no, saldria el mismo diagrama
            if len(info.get('paquetes_con_clases') or ()) > 1:
                info['aviso'] = ('El programa es grande para un solo diagrama; con diagrama_por="paquete" queda uno '
                                 'por paquete.')
            else:
                info['aviso'] = ('El programa es grande para un solo diagrama, pero sus clases no estan repartidas en '
                                 'varios paquetes: diagrama_por="paquete" no lo partiria.')
        return escribir(doc, dict(a, salida=a.get('salida') or archivo) if nuevo else a, info)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# Edicion
# ---------------------------------------------------------------------------

@tool('mdj_respaldar', 'Copia el .mdj a la carpeta de respaldos (o a la indicada) y confirma que quedo identico. '
      'En la carpeta de respaldos se guardan los ultimos STARUML_MCP_BACKUP_KEEP de cada archivo (100 por omision); '
      'en una carpeta indicada no se borra nada.',
      obj({'archivo': ARCHIVO, 'carpeta': S()}, ['archivo']), rw('Respaldar'))
def t_respaldar(a):
    return {'respaldo': M.backup_file(os.path.abspath(os.path.expanduser(a['archivo'])), a.get('carpeta'))}


@tool('mdj_proyecto_crear', 'Crea un archivo .mdj nuevo como File > New de StarUML: el proyecto con un modelo "Model" y '
      'su diagrama de clases "Main" y, con perfil (default true), el perfil estandar de UML que StarUML agrega para '
      'boundary, control y entity. Con vistas_4_1 en lugar de "Model" crea los modelos Use Case View, Logical View, '
      'Component View y Deployment View (con sus diagramas, salvo Logical View). No '
      'sobrescribe un archivo que ya existe.',
      obj({'archivo': ARCHIVO, 'nombre': S(description='Nombre del proyecto (default: el del archivo)'),
           'perfil': B(description='Agregar el perfil estandar (default true)'),
           'vistas_4_1': B(description='Modelos de las vistas 4+1 en lugar de "Model" (default false)')}, ['archivo']),
      rw('Crear proyecto'))
def t_proyecto_crear(a):
    archivo = os.path.abspath(os.path.expanduser(a['archivo']))
    if not archivo.lower().endswith('.mdj'):
        raise M.MdjError('El archivo debe terminar en .mdj')
    if os.path.exists(archivo):
        raise M.MdjError(f'{archivo} ya existe: no se sobrescribe')
    os.makedirs(os.path.dirname(archivo) or '.', exist_ok=True)
    nombre = a.get('nombre') or os.path.splitext(os.path.basename(archivo))[0]
    nid = P._nuevo_id
    p = PR.proyecto_nuevo(nombre, nid, perfil=a.get('perfil') is not False)
    if a.get('vistas_4_1'):
        modelos = []
        for vista, tipo in (('Use Case View', 'UMLUseCaseDiagram'), ('Logical View', None),
                            ('Component View', 'UMLComponentDiagram'), ('Deployment View', 'UMLDeploymentDiagram')):
            mid = nid()
            modelos.append({'_type': 'UMLModel', '_id': mid, '_parent': M.ref(p['_id']), 'name': vista,
                            'ownedElements': [{'_type': tipo, '_id': nid(), '_parent': M.ref(mid), 'name': vista,
                                               **({} if modelos else {'defaultDiagram': True})}] if tipo else []})
        p['ownedElements'] = [o for o in p['ownedElements'] if o['_type'] != 'UMLModel'] + modelos
    with open(archivo, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(p, f, ensure_ascii=False, indent='\t')
    doc = M.Doc(archivo)
    return {'archivo': archivo, 'proyecto': p['_id'], 'perfil': a.get('perfil') is not False,
            'diagramas': [{'nombre': d.get('name'), 'id': d['_id'], 'tipo': d['_type']} for d in doc.diagrams()
                          if d['_type'] != 'UMLProfileDiagram'],
            'integridad': {k: v for k, v in M.validar(doc, oose=False).items() if k.startswith('n_')}}


@tool('mdj_clase_crear', 'Crea una clase (estereotipo boundary, control, entity o ninguno) o un actor (estereotipo actor) '
      'en un paquete, con atributos (no para boundary, control ni actores) y documentacion. Falla si en ese paquete ya '
      'hay una clase con ese nombre (o un actor, si se crea un actor). Para dibujarla usa mdj_vista_agregar.',
      obj({'archivo': ARCHIVO, 'paquete': S(), 'nombre': S(),
           'estereotipo': S(enum=['boundary', 'control', 'entity', 'ninguno', 'actor']),
           'atributos': {'type': 'array', 'items': {'type': 'string'}}, 'documentacion': S(), 'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'paquete', 'nombre']), rw('Crear clase'))
def t_clase_crear(a):
    doc = M.Doc(a['archivo'])
    pk = doc.find(a['paquete'], types=('UMLPackage', 'UMLModel', 'UMLSubsystem'))
    est = a.get('estereotipo') or 'ninguno'
    if est in ('boundary', 'control', 'actor') and a.get('atributos'):
        raise M.MdjError('Boundary, control y actores van sin atributos')
    tipo = 'UMLActor' if est == 'actor' else 'UMLClass'
    M.nombre_libre(pk, a['nombre'], tipo)
    c = {'_type': tipo, '_id': doc.new_id(), '_parent': M.ref(pk['_id']), 'name': a['nombre']}
    if a.get('documentacion'):
        c['documentation'] = a['documentacion']
    if est not in ('ninguno', 'actor'):
        c['stereotype'] = M.ref(doc.stereotype_id(est))
    pk.setdefault('ownedElements', []).append(c)
    doc.reindex()
    if a.get('atributos'):
        M.set_atributos(doc, c, a['atributos'])
    extra = {'clase': c['_id']}
    if getattr(doc, 'perfil_agregado', False):
        extra['perfil_agregado'] = 'El proyecto no tenia el perfil estandar de UML: se agrego, como lo hace StarUML'
    return escribir(doc, a, extra)


@tool('mdj_paquete_crear', 'Crea un paquete dentro del modelo raiz (o dentro del modelo o paquete indicado). Falla si '
      'ahi ya hay un paquete (o un modelo) con ese nombre.',
      obj({'archivo': ARCHIVO, 'nombre': S(), 'dentro_de': S(description='Nombre o id del modelo o paquete padre (default: el modelo raiz)'),
           'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'nombre']), rw('Crear paquete'))
def t_paquete_crear(a):
    doc = M.Doc(a['archivo'])
    pk = M.crear_paquete(doc, a['nombre'], a.get('dentro_de'))
    return escribir(doc, a, {'paquete': pk['_id']})


@tool('mdj_diagrama_crear', 'Crea un diagrama vacio de cualquier tipo, con lo que StarUML crea junto con el: colaboracion, '
      'interaccion y marco en secuencia, comunicacion, tiempos y vista general; maquina de estados y region en estados; '
      'actividad en actividades; modelo de datos en ERD, etc. tipo = nombre corto (clases, casos_de_uso, secuencia, paquetes, '
      'objetos, estructura_compuesta, componentes, despliegue, comunicacion, tiempos, vista_general_interaccion, estados, '
      'actividades, flujo_informacion, perfil, erd, flowchart, dfd, bpmn, c4, wireframe, mindmap, aws, gcp, sysml_requisitos, '
      'sysml_bloques, sysml_bloque_interno, sysml_parametrico) o el tipo de StarUML (mdj_catalogo los lista). '
      'Con por_defecto=true queda como el que abre StarUML.',
      obj({'archivo': ARCHIVO, 'tipo': S(), 'nombre': S(),
           'dentro_de': S(description='Nombre o id del modelo, paquete u otro contenedor padre (default: el modelo raiz). '
                                      'Secuencia: en un paquete crea colaboracion e interaccion; en una colaboracion, '
                                      'otra interaccion que comparte sus roles; en un subsistema o clase, la interaccion '
                                      'va directo en el y los roles son atributos suyos'),
           'por_defecto': B(description='Abrirlo por defecto al cargar el archivo (el que abria antes deja de hacerlo)'),
           'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'tipo', 'nombre']), rw('Crear diagrama', destructive=True))
def t_diagrama_crear(a):
    doc = M.Doc(a['archivo'])
    dg, avisos = U.crear_diagrama(doc, a['tipo'], a['nombre'], a.get('dentro_de'), bool(a.get('por_defecto')))
    extra = {'diagrama': dg['_id'], 'tipo': dg['_type']}
    if avisos:
        extra['avisos'] = avisos
    return escribir(doc, a, extra)


@tool('mdj_dibujar', 'Dibuja un simbolo de la paleta de StarUML en un diagrama de cualquier tipo, exactamente como lo crea '
      'StarUML: el elemento de modelo y su vista (nodo, componente, artefacto, puerto, estado, accion, decision, lifeline, '
      'tarea BPMN, entidad ERD...; o una linea: dependencia, despliegue, manifestacion, ruta de comunicacion, conector, '
      'transicion, flujo, mensaje...). simbolo = nombre de la paleta (mdj_catalogo con el diagrama los lista). '
      'Cajas en x,y (o en el primer lugar libre). Solo los simbolos que en mdj_catalogo traen va_sobre se pegan a otra '
      'vista y llevan sobre: puerto, parte, pin, nodo de expansion, referencia a punto de conexion, auto-transicion, '
      'auto-mensaje, auto-conector, invariante de estado, restriccion de tiempo, evento de borde BPMN y, en tiempos, '
      'lifeline, estado, segmento y marca de tiempo. Los demas (carriles, estados, acciones...) van en x,y: con sobre '
      'dan error. Las lineas llevan desde y hasta (vista o elemento ya dibujado). Note (nombre = su texto) y Note Link '
      '(desde la nota hasta lo que comenta) son de la paleta comun y van en cualquier diagrama.',
      obj({'archivo': ARCHIVO, 'diagrama': S(), 'simbolo': S(), 'nombre': S(), 'x': N(), 'y': N(), 'ancho': N(), 'alto': N(),
           'sobre': S(description='Vista o elemento sobre el que va el simbolo (solo los que traen va_sobre en '
                                  'mdj_catalogo)'),
           'desde': S(description='Linea: vista o elemento de origen'), 'hasta': S(description='Linea: vista o elemento destino'),
           'puntos': PUNTOS, 'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'diagrama', 'simbolo']), rw('Dibujar simbolo'))
def t_dibujar(a):
    doc = M.Doc(a['archivo'])
    if a.get('sobre') is not None:
        # dibujar no usa sobre en un simbolo sin va_sobre: lo pondria en otro lugar sin decir nada
        clave, p = U.plantilla_simbolo(doc.diagram(a['diagrama'])['_type'], a['simbolo'])
        if p['forma'] == 'line':
            raise M.MdjError(f'{clave.split("|")[0]} es una linea: lleva desde y hasta, no sobre')
        if not any(U.necesita(p)):
            raise M.MdjError(f'{clave.split("|")[0]} no va sobre otra vista (en mdj_catalogo no trae va_sobre): '
                             'quita sobre e indica x, y')
    r = U.dibujar(doc, a['diagrama'], a['simbolo'], a.get('nombre'), a.get('x'), a.get('y'), a.get('ancho'), a.get('alto'),
                  a.get('desde'), a.get('hasta'), a.get('sobre'), a.get('puntos') or ())
    return escribir(doc, a, r)


@tool('mdj_diagrama_generar', 'Dibuja de una vez un diagrama completo de cualquier tipo (despliegue, componentes, estados, '
      'actividades, BPMN, ERD, C4...) a partir de listas de elementos y relaciones. Acomoda por capas siguiendo las '
      'relaciones sin encimar cajas, anida (nodo dentro de nodo, artefacto en su nodo, subestado en su estado compuesto, '
      'accion en su particion) moviendo tambien el elemento de modelo, dimensiona cada contenedor segun lo que lleva y '
      'rutea las lineas de primer nivel para que no crucen otras cajas. Lo nuevo va debajo de lo que ya tenga el diagrama. '
      'Avisa (avisos) cuando una linea sale de un elemento anidado hacia afuera de su contenedor y lista las lineas que '
      'aun asi cruzan cajas (lineas_que_cruzan_cajas). '
      'Los simbolos son los de la paleta del diagrama (mdj_catalogo).',
      obj({'archivo': ARCHIVO, 'diagrama': S(),
           'elementos': {'type': 'array', 'items': obj({
               'simbolo': S(), 'nombre': S(), 'clave': S(description='Para distinguir dos elementos con el mismo nombre'),
               'dentro': S(description='Clave o nombre del elemento de la lista que lo contiene'),
               'sobre': S(description='Clave del elemento o de la relacion sobre la que va (puerto, pin, restriccion '
                                      'de tiempo sobre un mensaje...), o algo ya dibujado en el diagrama'),
               'x': N(description='Posicion fija (si no, la del acomodo)'), 'y': N(), 'ancho': N(), 'alto': N()},
               ['simbolo'])},
           'relaciones': {'type': 'array', 'items': obj({'simbolo': S(), 'desde': S(), 'hasta': S(), 'nombre': S(),
                                                         'clave': S(description='Para poner algo sobre esta linea')},
                                                        ['simbolo'])},
           'disposicion': S(enum=['capas', 'secuencia'],
                            description='capas (default) o secuencia: elementos de primer nivel en fila y relaciones '
                                        'en orden hacia abajo (lifelines y mensajes)'),
           'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'diagrama', 'elementos']), rw('Generar diagrama'))
def t_diagrama_generar(a):
    doc = M.Doc(a['archivo'])
    r = U.generar_diagrama(doc, a['diagrama'], a['elementos'], a.get('relaciones') or [], a.get('disposicion') or 'capas')
    return escribir(doc, a, r)


@tool('mdj_robustez_generar', 'Dibuja el diagrama de analisis (robustez, OOSE) de un caso de uso con la disposicion '
      'clasica: actores a la izquierda, pantallas (boundary) en columna, cada una con su nota opcional debajo, un '
      'control y a la derecha el modelo de dominio (entidades por capas segun la navegabilidad y la herencia; las '
      'lineas se rutean para no cruzar cajas y las que aun asi cruzan alguna salen en lineas_que_cruzan_cajas). Crea en '
      'el paquete los elementos que falten y reusa los que ya existen con el mismo nombre (un actor, tambien de otro '
      'paquete si es el unico con ese nombre). Ojo, en uno reusado: si la entidad trae atributos, quedan exactamente '
      'esos (los demas se quitan del modelo y de sus vistas en cualquier diagrama) y la documentacion que se pase '
      'reemplaza la anterior. Atributos solo en las entidades. Dibuja con flecha actor-pantalla (con secundario, de la '
      'pantalla al actor) y pantalla-control, rectas o con un codo si la recta tocaria otra caja o una nota; las '
      'asociaciones entre entidades con flecha, multiplicidad y rol, y las generalizaciones. Si entre los mismos dos '
      'elementos ya hay una asociacion (o esa generalizacion), la reusa en vez de crear otra: en la asociacion reusada '
      'solo cambia lo que se pide y es distinto (multiplicidad o rol no vacios, navegable) y lo demas queda como estaba; '
      'las lineas actor-pantalla, pantalla-control y control-entidad no piden nada (secundario solo da el sentido de una '
      'linea nueva). reusadas dice que se le cambio a cada asociacion reusada y, si cambio algo, en que otros '
      'diagramas ya se veia. Control-entidad solo con lineas_control (no a las que tienen depende_de). Falla si alguno '
      'de los elementos ya esta dibujado en ese diagrama. Devuelve tambien la revision OOSE del modelo. Para boundary, '
      'control y entity usa esta herramienta en lugar de mdj_diagrama_generar.',
      obj({'archivo': ARCHIVO, 'diagrama': S(description='Diagrama de clases (vacio) donde se dibuja'),
           'paquete': S(description='Paquete donde quedan los elementos'),
           'actores': {'type': 'array', 'items': obj({'nombre': S(), 'documentacion': S(),
                                                      'pantallas': {'type': 'array', 'items': S(),
                                                                    'description': 'Las que usa (default: todas)'},
                                                      'secundario': B(description='Actor externo al que el sistema le '
                                                                                  'avisa (un servicio de correo, por '
                                                                                  'ejemplo): la flecha va de la pantalla '
                                                                                  'hacia el (default false)')},
                                                     ['nombre'])},
           'pantallas': {'type': 'array', 'description': 'Boundaries, de arriba abajo',
                         'items': obj({'nombre': S(), 'documentacion': S(),
                                       'nota': S(description='Texto de una nota debajo de la pantalla')},
                                      ['nombre'])},
           'control': obj({'nombre': S(), 'documentacion': S()}, ['nombre']),
           'entidades': {'type': 'array', 'description': 'Las que usa el control, en el orden del flujo; las que solo se '
                                                         'alcanzan desde otra, con depende_de',
                         'items': obj({'nombre': S(),
                                       'atributos': {'type': 'array', 'items': S(),
                                                     'description': 'Lista completa: en una entidad que ya existe '
                                                                    'reemplaza sus atributos (sin la lista se quedan '
                                                                    'los que tiene)'},
                                       'documentacion': S(),
                                       'depende_de': S(description='Entidad de la que depende; la asociacion entre '
                                                                   'las dos va en asociaciones o ya existe en el '
                                                                   'modelo')}, ['nombre'])},
           'asociaciones': {'type': 'array', 'description': 'Entre entidades. En una que ya existe solo se cambia lo '
                                                            'que se da (multiplicidad o rol no vacios, navegable)',
                            'items': obj({'desde': S(), 'hasta': S(), 'mult_desde': S(), 'mult_hacia': S(),
                                          'rol_desde': S(), 'rol_hacia': S(),
                                          'navegable': S(enum=['hacia', 'ambos', 'ninguno', 'desde'])},
                                         ['desde', 'hasta'])},
           'generalizaciones': {'type': 'array', 'description': 'Herencia entre entidades de la lista: el hijo hereda '
                                                                'del padre, que queda arriba',
                                'items': obj({'hijo': S(), 'padre': S()}, ['hijo', 'padre'])},
           'lineas_control': B(description='Dibujar tambien control -> entidad (default false)'),
           'metodos': S(enum=list(M.METODOS_OOSE), description='Que metodos admite la revision OOSE de la respuesta: '
                                                              'ninguno (default), control_getset o control_entidad, '
                                                              'como en mdj_validar'),
           'mostrar_operaciones': B(description='El control y las entidades con metodos los muestran; las cajas se '
                                                 'miden y se acomodan con ellos'),
           'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'diagrama', 'paquete', 'actores', 'pantallas', 'control', 'entidades']),
      rw('Generar robustez', destructive=True))  # reemplaza atributos y documentacion de lo que reusa
def t_robustez_generar(a):
    doc = M.Doc(a['archivo'])
    r = RB.generar_robustez(doc, a['diagrama'], a['paquete'], a['actores'], a['pantallas'], a['control'],
                            a['entidades'], a.get('asociaciones') or [], bool(a.get('lineas_control')),
                            a.get('generalizaciones') or [], bool(a.get('mostrar_operaciones')))
    r['oose'] = M.reglas_oose(doc, a.get('metodos') or 'ninguno')
    return escribir(doc, a, r)


@tool('mdj_elemento_crear', 'Crea un elemento de modelo de cualquier tipo de StarUML sin dibujarlo (nodo, componente, '
      'artefacto, interfaz, senal, estado, accion, requisito SysML, entidad ERD...), validado contra el metamodelo: el '
      'contenedor debe admitirlo y las propiedades deben existir y tener el tipo correcto.',
      obj({'archivo': ARCHIVO, 'tipo': S(description='Tipo de StarUML, p. ej. UMLNode, UMLComponent, UMLArtifact'),
           'nombre': S(), 'dentro_de': S(description='Contenedor (default: el modelo raiz)'),
           'campo': S(description='Campo del contenedor (default: ownedElements o el unico que lo admite)'),
           'propiedades': {'type': 'object', 'description': 'Atributos del metamodelo, p. ej. {"isAbstract": true}'},
           'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'tipo']), rw('Crear elemento'))
def t_elemento_crear(a):
    doc = M.Doc(a['archivo'])
    el = U.crear_elemento(doc, a['tipo'], a.get('nombre'), a.get('dentro_de'), a.get('campo'), a.get('propiedades'))
    return escribir(doc, a, {'elemento': el['_id'], 'tipo': el['_type']})


@tool('mdj_relacion_crear', 'Crea una relacion de cualquier tipo entre dos elementos sin dibujarla: dirigidas (dependencia, '
      'despliegue, manifestacion, realizacion, transicion, flujo de control u objeto, mensaje, flujo de informacion, '
      'extension, include/extend...) o con extremos (asociacion, ruta de comunicacion, conector, enlace, relacion ERD). '
      'Queda en el contenedor indicado o en el primero, desde el origen hacia arriba, que pueda guardarla.',
      obj({'archivo': ARCHIVO, 'tipo': S(description='Tipo de StarUML, p. ej. UMLDeployment, UMLCommunicationPath'),
           'origen': S(), 'destino': S(), 'nombre': S(), 'dueno': S(),
           'propiedades': {'type': 'object', 'description': 'Atributos del metamodelo de la relacion'},
           'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'tipo', 'origen', 'destino']), rw('Crear relacion'))
def t_relacion_crear(a):
    doc = M.Doc(a['archivo'])
    el = U.crear_relacion(doc, a['tipo'], a['origen'], a['destino'], a.get('nombre'), a.get('dueno'), a.get('propiedades'))
    return escribir(doc, a, {'relacion': el['_id'], 'tipo': el['_type']})


@tool('mdj_renombrar', 'Cambia el nombre de un elemento (id, nombre o Tipo:Nombre) y el texto de su nombre en todas sus vistas.',
      obj({'archivo': ARCHIVO, 'elemento': S(), 'nuevo_nombre': S(), 'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'elemento', 'nuevo_nombre']), rw('Renombrar', destructive=True))
def t_renombrar(a):
    doc = M.Doc(a['archivo'])
    el = doc.find(a['elemento'])
    viejo, nuevo = el.get('name') or '', a['nuevo_nombre']
    el['name'] = nuevo
    n = 0
    for _, v in doc.views_of(el['_id']):
        lab = M._name_label(v)
        texto = lab.get('text', '') if lab is not None else None
        if texto is None:
            continue
        if viejo and texto.endswith(viejo):
            lab['text'] = texto[:len(texto) - len(viejo)] + nuevo
        elif not viejo and texto.startswith(':'):  # lifeline sin nombre (": Tipo") -> "nombre: Tipo"
            lab['text'] = nuevo + texto
        elif not texto:
            lab['text'] = nuevo
        else:
            continue
        n += 1
    # las lifelines que representan a esta clase muestran ": Nombre"
    if viejo and el['_type'] in ('UMLClass', 'UMLActor', 'UMLInterface'):
        roles = {o['_id'] for o in doc.ids.values() if o and o['_type'] == 'UMLAttribute'
                 and isinstance(o.get('type'), dict) and o['type'].get('$ref') == el['_id']}
        for o in [o for o in doc.ids.values() if o and o['_type'] == 'UMLLifeline']:
            if isinstance(o.get('represent'), dict) and o['represent'].get('$ref') in roles:
                for _, v in doc.views_of(o['_id']):
                    lab = M._name_label(v)
                    if lab is not None and lab.get('text', '').endswith(': ' + viejo):
                        lab['text'] = lab['text'][:len(lab['text']) - len(viejo)] + nuevo
                        n += 1
    return escribir(doc, a, {'antes': viejo, 'despues': nuevo, 'vistas_actualizadas': n})


@tool('mdj_documentacion', 'Pone el texto de Documentation de un elemento (responsabilidad de la clase, por ejemplo).',
      obj({'archivo': ARCHIVO, 'elemento': S(), 'texto': S(), 'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'elemento', 'texto']), rw('Documentacion', destructive=True))
def t_documentacion(a):
    doc = M.Doc(a['archivo'])
    el = doc.find(a['elemento'])
    el['documentation'] = a['texto']
    return escribir(doc, a)


MIEMBRO_ATRIBUTO = ('Cada atributo es su nombre o su texto UML: visibilidad (+ - # ~), nombre, ": Tipo", '
                    '"[multiplicidad]", "= valor" y {static} o {readOnly}; p. ej. "-idUnidad: Long" o '
                    '"-instance: EquipoBO {static}". Un tipo que es una clase, interfaz o enumeracion del modelo (una '
                    'sola con ese nombre) queda como referencia a ella; lo que no se escriba de uno que ya existe se '
                    'queda como estaba.')


@tool('mdj_atributos', 'Deja la lista de atributos de una clase exactamente como se indica (conserva los ids de los que ya '
      'existian, crea los nuevos, quita los que sobran) y rehace el compartimento de atributos en todas sus vistas. '
      + MIEMBRO_ATRIBUTO,
      obj({'archivo': ARCHIVO, 'clase': S(), 'atributos': {'type': 'array', 'items': {'type': 'string'}},
           'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'clase', 'atributos']), rw('Atributos', destructive=True))
def t_atributos(a):
    doc = M.Doc(a['archivo'])
    c = doc.find(a['clase'], types=('UMLClass',))
    if doc.kind(c) in ('boundary', 'control') and a['atributos']:
        raise M.MdjError('Boundary y control van sin atributos')
    quitados = M.set_atributos(doc, c, a['atributos'])
    return escribir(doc, a, {'quitados': quitados})


@tool('mdj_vista_opciones', 'Cambia como se ven clases, interfaces o actores en un diagrama, como el menu Format de '
      'StarUML: mostrar_atributos / mostrar_operaciones (suppressAttributes / suppressOperations), firma de las '
      'operaciones (showOperationSignature) y notacion (icon, label, decoration, none). dentro pone la vista dentro de '
      'otra en el dibujo (containerView; "" la saca) sin mover el elemento en el modelo. Rehace los compartimentos y, '
      'si la caja tenia el alto justo, la ajusta. Sin diagrama cambia sus vistas en todos los diagramas.',
      obj({'archivo': ARCHIVO, 'elementos': {'type': 'array', 'items': S(), 'description': 'Ids, nombres o Tipo:Nombre'},
           'diagrama': S(description='Diagrama (opcional: si no, todos donde esta dibujado)'),
           'mostrar_atributos': B(), 'mostrar_operaciones': B(), 'firma': B(),
           'notacion': S(enum=list(M.NOTACIONES)),
           'dentro': S(description='Elemento o vista que la contiene en ese diagrama ("" para sacarla); requiere diagrama'),
           'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'elementos']), rw('Opciones de vista', destructive=True))
def t_vista_opciones(a):
    doc = M.Doc(a['archivo'])
    dg = doc.diagram(a['diagrama']) if a.get('diagrama') else None
    dentro = None
    if a.get('dentro') is not None:
        if dg is None:
            raise M.MdjError('dentro requiere diagrama')
        dentro = doc.view_in(dg, a['dentro']) if a['dentro'] else False
    res = []
    for e in a['elementos']:
        if dg is not None:
            vistas = [doc.view_in(dg, e)]
        else:
            el = doc.find(e)
            vistas = [v for _, v in doc.views_of(el['_id'])]
            if not vistas:
                raise M.MdjError(f'"{e}" no esta dibujado en ningun diagrama')
        for v in vistas:
            if dentro and dentro is v:
                raise M.MdjError(f'"{e}" no puede ir dentro de si misma')
            res.append({'elemento': e, 'vista': v['_id'],
                        'cambios': M.opciones_vista(doc, v, a.get('mostrar_atributos'), a.get('mostrar_operaciones'),
                                                    a.get('firma'), a.get('notacion'), dentro)})
    return escribir(doc, a, {'vistas': res})


@tool('mdj_operaciones', 'Pone las operaciones (metodos) de una clase o interfaz desde su texto UML: visibilidad '
      '(+ - # ~), nombre, parametros "(nombre: Tipo, otro: Tipo[*])", ": Retorno" y {static}, {abstract} o {query}; '
      'p. ej. "+buscarUnidades(estado: String, nombreEquipo: String): List<UnidadDTO>" o "+getInstance(): EquipoBO '
      '{static}". "throws A, B" al final (antes de las {propiedades}) pone las excepciones que lanza (clases del '
      'modelo). modo exacto (default) deja solo esas; agregar solo agrega las que falten. Una que ya existe (mismo '
      'nombre y tipos) conserva su id. Rehace el compartimento de operaciones en todas sus vistas. En analisis, '
      'boundary y actores no llevan metodos.',
      obj({'archivo': ARCHIVO, 'clase': S(description='Clase o interfaz (id, nombre, Tipo:Nombre o ruta)'),
           'operaciones': {'type': 'array', 'items': {'type': 'string'}},
           'modo': S(enum=['exacto', 'agregar'], description='exacto (default) o agregar'),
           'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'clase', 'operaciones']),
      rw('Operaciones', destructive=True))
def t_operaciones(a):
    doc = M.Doc(a['archivo'])
    c = doc.find(a['clase'], types=('UMLClass', 'UMLInterface', 'UMLEnumeration', 'UMLDataType', 'UMLComponent'))
    if doc.kind(c) in ('boundary', 'actor') and a['operaciones'] and not M.en_diseno(doc, c['_id']):
        raise M.MdjError('En analisis las boundary y los actores van sin metodos')
    agregadas, quitadas = M.set_operaciones(doc, c, a['operaciones'], exacto=(a.get('modo') or 'exacto') == 'exacto')
    return escribir(doc, a, {'agregadas': agregadas, 'quitadas': quitadas})


EXTREMOS_ASOCIACION = ('UMLClass', 'UMLActor', 'UMLInterface', 'UMLUseCase')


def _extremo_asociacion(doc, spec, campo):
    try:
        return doc.find(spec, types=EXTREMOS_ASOCIACION)
    except M.MdjError as e:
        raise M.MdjError(f'"{campo}": {e}. Los extremos de una asociacion son clases, actores, interfaces o casos de uso '
                         '(para otros elementos usa mdj_relacion_crear o mdj_dibujar)') from None


def _duenio_asociacion(doc, spec):
    """Paquete (modelo, subsistema...) o clasificador donde se guarda la asociacion; nunca un diagrama, un atributo..."""
    tipos = {t for t in M.tipos_staruml() if M.es_subtipo(t, 'UMLPackage') or M.es_subtipo(t, 'UMLClassifier')}
    tipos.update(('UMLModel', 'UMLPackage', 'UMLSubsystem') + EXTREMOS_ASOCIACION)
    try:
        return doc.find(spec, types=tuple(sorted(tipos)))
    except M.MdjError:
        el = doc.find(spec)  # si no existe o es ambiguo, ese es el error
        raise M.MdjError(f'"duenio": {el.get("name") or spec} es {el["_type"]}; una asociacion solo puede guardarse '
                         'en un paquete o en un clasificador (clase, actor, interfaz...)') from None


@tool('mdj_asociacion_crear', 'Crea una asociacion entre dos clases, actores, interfaces o casos de uso (actor con su '
      'caso de uso), con nombre, multiplicidades, roles y navegabilidad ("hacia" = flecha al segundo, "ambos", '
      '"ninguno", "desde"). Si se da diagrama, tambien la dibuja entre sus vistas con los puntos intermedios indicados.',
      obj({'archivo': ARCHIVO, 'desde': S(), 'hacia': S(), 'nombre': S(), 'mult_desde': S(), 'mult_hacia': S(), 'rol_desde': S(),
           'rol_hacia': S(), 'navegable': S(enum=['hacia', 'ambos', 'ninguno', 'desde']), 'duenio': S(),
           'diagrama': S(), 'puntos': PUNTOS, 'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'desde', 'hacia']),
      rw('Crear asociacion'))
def t_asoc_crear(a):
    doc = M.Doc(a['archivo'])
    x, y = _extremo_asociacion(doc, a['desde'], 'desde'), _extremo_asociacion(doc, a['hacia'], 'hacia')
    ka, kb = doc.kind(x), doc.kind(y)
    avisos = []
    if {ka, kb} == {'boundary', 'entity'} or ka == kb == 'boundary' or {ka, kb} == {'control', 'actor'}:
        avisos.append(f'Ojo: {ka}--{kb} no es valido en OOSE')
    du = _duenio_asociacion(doc, a['duenio']) if a.get('duenio') else x
    asoc = M.asociacion_crear(doc, x, y, a.get('mult_desde', ''), a.get('mult_hacia', ''), a.get('rol_desde', ''),
                              a.get('rol_hacia', ''), a.get('navegable') or 'hacia', du)
    if a.get('nombre'):
        asoc['name'] = a['nombre']
    extra = {'asociacion': asoc['_id'], 'avisos': avisos}
    if a.get('diagrama'):
        dg = doc.diagram(a['diagrama'])
        av = M.vista_asociacion(doc, dg, asoc, doc.view_in(dg, x['_id']), doc.view_in(dg, y['_id']), a.get('puntos') or ())
        extra.update({'vista': av['_id'], 'puntos': av['points']})
    return escribir(doc, a, extra)


@tool('mdj_asociacion_editar', 'Cambia multiplicidad, rol, navegabilidad o la clase de un extremo (1 o 2) de una asociacion '
      'existente, y actualiza las etiquetas en sus vistas. Cadena vacia borra la multiplicidad o el rol.',
      obj({'archivo': ARCHIVO, 'asociacion': S(description='id de la asociacion'), 'extremo': N(enum=[1, 2]),
           'mult': S(), 'rol': S(), 'navegable': B(),
           'clase': S(description='mover el extremo a esta clase, actor o interfaz'),
           'duenio': S(description='mover la asociacion a este dueno'), 'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'asociacion', 'extremo']), rw('Editar asociacion', destructive=True))
def t_asoc_editar(a):
    doc = M.Doc(a['archivo'])
    asoc = doc.get(a['asociacion'])
    if asoc['_type'] != 'UMLAssociation':
        raise M.MdjError('Ese id no es una asociacion')
    quitadas = M.asociacion_editar(doc, asoc, int(a['extremo']), a.get('mult'), a.get('rol'), a.get('navegable'),
                                   _extremo_asociacion(doc, a['clase'], 'clase') if a.get('clase') else None)
    if a.get('duenio'):
        nuevo = _duenio_asociacion(doc, a['duenio'])
        viejo = doc.get(doc.parent[asoc['_id']])
        viejo['ownedElements'] = [e for e in viejo.get('ownedElements', []) if e['_id'] != asoc['_id']]
        if not viejo['ownedElements']:
            del viejo['ownedElements']
        nuevo.setdefault('ownedElements', []).append(asoc)
        asoc['_parent'] = M.ref(nuevo['_id'])
        doc.reindex()
    return escribir(doc, a, {'vistas_quitadas_en': quitadas} if quitadas else None)


@tool('mdj_borrar', 'Borra un elemento con todo lo que contiene, las relaciones que lo tocan y todas sus vistas en todos los '
      'diagramas (asi no quedan relaciones fantasma).',
      obj({'archivo': ARCHIVO, 'elemento': S(), 'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'elemento']),
      rw('Borrar', destructive=True))
def t_borrar(a):
    doc = M.Doc(a['archivo'])
    el = doc.find(a['elemento'])
    info = M.borrar(doc, el)
    return escribir(doc, a, info)


@tool('mdj_vista_agregar', 'Dibuja un elemento que ya existe en un diagrama. Clases y actores en diagramas de clases o de '
      'casos de uso: notacion de iconos, copiando el estilo de otra vista del mismo estereotipo si la hay (si esa '
      'esconde la firma de las operaciones y las de este reciben datos, la nueva la muestra). Cualquier otro '
      'elemento (nodo, componente, estado, relacion...) se dibuja con el simbolo de su tipo en la paleta del diagrama; '
      'las relaciones llevan desde y hasta (vistas o elementos ya dibujados).',
      obj({'archivo': ARCHIVO, 'diagrama': S(), 'elemento': S(), 'x': N(), 'y': N(), 'ancho': N(), 'alto': N(),
           'desde': S(), 'hasta': S(), 'puntos': PUNTOS, 'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'diagrama', 'elemento']), rw('Agregar vista'))
def t_vista_agregar(a):
    doc = M.Doc(a['archivo'])
    dg = doc.diagram(a['diagrama'])
    el = doc.find(a['elemento'])
    if doc.views_of(el['_id'], dg):
        raise M.MdjError(f'{el.get("name")} ya tiene vista en {dg.get("name")}')
    if dg['_type'] in ('UMLClassDiagram', 'UMLUseCaseDiagram') and el['_type'] in ('UMLClass', 'UMLActor', 'UMLInterface'):
        if a.get('x') is None or a.get('y') is None:
            raise M.MdjError('Indica x e y')
        v = M.vista_nueva(doc, dg, el, a['x'], a['y'], a.get('ancho'), a.get('alto'))
        return escribir(doc, a, {'vista': v['_id']})
    r = U.vista_de(doc, dg['_id'], el['_id'], a.get('x'), a.get('y'), a.get('ancho'), a.get('alto'),
                   a.get('desde'), a.get('hasta'), a.get('puntos') or ())
    return escribir(doc, a, r)


@tool('mdj_vista_mover', 'Mueve y/o cambia el tamano de la vista de un elemento (o de una vista por su id) dentro de un '
      'diagrama; lo que no se indica queda igual. En una entity el alto no baja de lo que piden sus atributos (si el '
      'pedido no alcanza, avisa). Las lineas se reacomodan solas en StarUML; si tienen puntos intermedios, revisalas '
      'con mdj_linea_ruta.',
      obj({'archivo': ARCHIVO, 'diagrama': S(), 'elemento': S(description='id de vista, id o nombre del elemento'),
           'x': N(), 'y': N(), 'ancho': N(), 'alto': N(), 'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'diagrama', 'elemento']), rw('Mover vista', destructive=True))
def t_vista_mover(a):
    doc = M.Doc(a['archivo'])
    dg = doc.diagram(a['diagrama'])
    v = doc.view_in(dg, a['elemento'])
    M.mover_vista(v, a.get('x'), a.get('y'), a.get('ancho'), a.get('alto'))
    m = v.get('model')
    extra = {}
    if isinstance(m, dict) and doc.ids.get(m['$ref']) and doc.kind(doc.ids[m['$ref']]) == 'entity':
        # el alto que tenia (o el pedido) se conserva; solo crece si no le caben los atributos
        M.rehacer_atributos_vista(doc, v, doc.ids[m['$ref']], conservar_alto=True)
        if a.get('alto') is not None and v['height'] != a['alto']:
            extra['aviso'] = (f'El alto pedido ({a["alto"]}) no alcanza para los atributos de la clase; '
                              f'quedo en {v["height"]}')
    extra.update({'vista': v['_id'], 'x': v['left'], 'y': v['top'], 'ancho': v['width'], 'alto': v['height']})
    return escribir(doc, a, extra)


@tool('mdj_linea_ruta', 'Pone los puntos intermedios de una linea (vista de asociacion u otra) y calcula sus extremos igual que '
      'StarUML. Para tramos rectos, el primer/ultimo punto intermedio debe alinearse con el centro de su caja.',
      obj({'archivo': ARCHIVO, 'diagrama': S(), 'linea': S(description='id de la vista de la linea o id del modelo'),
           'puntos': PUNTOS, 'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'diagrama', 'linea']),
      rw('Ruta de linea', destructive=True))
def t_linea_ruta(a):
    doc = M.Doc(a['archivo'])
    dg = doc.diagram(a['diagrama'])
    v = [x for x in dg.get('ownedViews', []) if x['_id'] == a['linea']
         or (isinstance(x.get('model'), dict) and x['model'].get('$ref') == a['linea'])]
    if not v:
        raise M.MdjError('No encontre esa linea en el diagrama')
    pts = M.linea_ruta(doc, dg, v[0], a.get('puntos') or ())
    return escribir(doc, a, {'puntos': pts})


@tool('mdj_linea_etiqueta', 'Mueve una etiqueta de una linea (multiplicidad, rol o nombre) cambiando su alpha (angulo en '
      'radianes respecto a la linea) y distance, sin tocar los puntos de la linea. Util cuando la etiqueta cae sobre la linea.',
      obj({'archivo': ARCHIVO, 'linea': S(description='id de la vista de la linea'),
           'etiqueta': S(enum=['tailMultiplicityLabel', 'headMultiplicityLabel', 'tailRoleNameLabel', 'headRoleNameLabel', 'nameLabel']),
           'alpha': N(), 'distancia': N(), 'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'linea', 'etiqueta']),
      rw('Mover etiqueta', destructive=True))
def t_linea_etiqueta(a):
    doc = M.Doc(a['archivo'])
    v = doc.get(a['linea'])
    if a['etiqueta'] not in v:
        raise M.MdjError('Esa linea no tiene esa etiqueta')
    l = doc.get(v[a['etiqueta']]['$ref'])
    if a.get('alpha') is not None:
        l['alpha'] = a['alpha']
    if a.get('distancia') is not None:
        l['distance'] = a['distancia']
    return escribir(doc, a, {'alpha': l.get('alpha'), 'distance': l.get('distance')})


@tool('mdj_nota', 'Crea una nota en un diagrama o edita una existente (vista). Si no se da alto, se calcula con el texto '
      '(cada renglon de Arial 11 ocupa 11 px).',
      obj({'archivo': ARCHIVO, 'diagrama': S(), 'texto': S(), 'x': N(), 'y': N(), 'ancho': N(), 'alto': N(),
           'vista': S(description='id de una nota existente para editarla'), 'salida': SALIDA, 'forzar': FORZAR},
          ['archivo', 'diagrama', 'texto', 'x', 'y', 'ancho']), rw('Nota', destructive=True))
def t_nota(a):
    doc = M.Doc(a['archivo'])
    dg = doc.diagram(a['diagrama'])
    nv = M.nota(doc, dg, a['texto'], a['x'], a['y'], a['ancho'], a.get('alto'), a.get('vista'))
    return escribir(doc, a, {'vista': nv['_id'], 'alto': nv['height']})


OPERANDOS = {'type': 'array', 'description': 'Operandos en orden: el primero empieza en desde y cada otro en su '
                                            'mensaje, p. ej. [{"guarda": "hay danios", "desde": 4}, {"guarda": "else", '
                                            '"desde": 9}]',
             'items': obj({'guarda': S(), 'desde': N(description='Numero del primer mensaje del operando')})}


@tool('mdj_fragmento', 'Encierra mensajes de un diagrama de secuencia en un fragmento combinado (loop, opt, alt, break, '
      'par...) con su guarda: desde y hasta son los numeros de los mensajes (los de mdj_secuencia). Un operando por '
      'guarda; con alt, la segunda suele ser "else". Con operandos cada uno encierra sus mensajes (alt con mensajes '
      'en la rama else). En analisis el curso solo usa loop (los demas los marca mdj_validar); en diseno se permiten '
      'todos. No mueve los mensajes: para que cada fragmento tenga su espacio (cabecera, guardas, anidados) pasalos '
      'en fragmentos de mdj_secuencia_generar.',
      obj({'archivo': ARCHIVO, 'diagrama': S(), 'operador': S(enum=list(U.OPERADORES)),
           'desde': N(description='Numero del primer mensaje que encierra'),
           'hasta': N(description='Numero del ultimo mensaje que encierra'),
           'nombre': S(description='Nombre del fragmento (opcional)'),
           'guardas': {'type': 'array', 'items': S(), 'description': 'Una por operando, p. ej. ["por cada unidad"] o '
                                                                     '["hay danios", "else"]'},
           'operandos': OPERANDOS,
           'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'diagrama', 'operador', 'desde', 'hasta']),
      rw('Fragmento'))
def t_fragmento(a):
    doc = M.Doc(a['archivo'])
    for k in ('desde', 'hasta'):
        if not float(a[k]).is_integer():
            raise M.MdjError(f'"{k}" es el numero de un mensaje')
    r = U.fragmento(doc, a['diagrama'], a['operador'], int(a['desde']), int(a['hasta']), a.get('nombre') or '',
                    a.get('guardas') or [], a.get('operandos'))
    r['fragmentos_marcados'] = [x for x in M.reglas_oose(doc, 'control_entidad')['problemas'] if 'fragmento' in x]
    return escribir(doc, a, r)


@tool('mdj_secuencia_generar', 'Rehace por completo un diagrama de secuencia a partir de la lista de lifelines y mensajes, '
      'con las reglas de trabajo: vistas completas, espaciado 29-36 / 50-56 / extra entre flujos (por omision), '
      'activaciones con pila de llamadas y separacion de lifelines segun el ancho de las etiquetas. Baja los mensajes '
      'cuya etiqueta caeria sobre una activacion; si aun asi queda alguna, lo avisa en ajustes. Un mensaje '
      'con de == a es un auto-mensaje (lazo a la derecha con activacion anidada). Reusa roles y lifelines existentes del '
      'mismo tipo y conserva el marco. En una secuencia de analisis la respuesta trae tambien la revision del flujo '
      '(flujo: pantallas a la vista y alterno desde el desvio, como mdj_secuencia_revisar). Cada mensaje que no es '
      'respuesta se liga a la operacion de su destino con ese nombre y numero de argumentos (signature y arguments). '
      'Las lifelines de analisis (actor, boundary, control, entity) van con icono y las de diseno con el nombre en '
      'una caja.',
      obj({'archivo': ARCHIVO, 'diagrama': S(),
           'lifelines': {'type': 'array', 'description': 'En orden de izquierda a derecha',
                         'items': obj({'clave': S(), 'tipo': S(description='Nombre o id de la clase/actor')}, ['clave', 'tipo'])},
           'mensajes': {'type': 'array', 'items': obj({'de': S(), 'a': S(), 'nombre': S(), 'reply': B(),
                                                       'flujo': S(description='Etiqueta del flujo (F1, F2...): al cambiar se deja espacio extra')},
                                                      ['de', 'a', 'nombre'])},
           'opciones': {'type': 'object', 'description': 'y_inicio, espaciado [a,b], espaciado_izq_der [a,b], extra_flujo [a,b], '
                                                         'semilla, margen_etiqueta, separacion_minima'},
           'fragmentos': {'type': 'array', 'description': 'Fragmentos combinados (loop, opt, alt...) por numero de '
                                                         'mensaje; pueden ir uno dentro de otro. Se deja el espacio de su '
                                                         'cabecera y de cada guarda, y en cada operando la activacion de '
                                                         'quien llama sigue abierta. Si se pasa (aunque sea []), los '
                                                         'fragmentos que ya tenia el diagrama se quitan',
                          'items': obj({'operador': S(enum=list(U.OPERADORES)), 'desde': N(), 'hasta': N(),
                                        'nombre': S(), 'guarda': S(description='Guarda del unico operando'),
                                        'operandos': OPERANDOS}, ['operador', 'desde', 'hasta'])},
           'notas': {'type': 'array', 'description': 'Notas junto a un mensaje: se deja su hueco antes (o despues) de '
                                                    'ese mensaje y se ponen a su izquierda. Una nota con el mismo texto '
                                                    'que ya estaba se reemplaza',
                     'items': obj({'texto': S(), 'antes': N(description='Numero de mensaje'),
                                   'despues': N(description='Numero de mensaje'), 'ancho': N()}, ['texto'])},
           'metodos': S(enum=list(M.METODOS_OOSE), description='Que metodos admite la revision OOSE de la respuesta: '
                                                              'ninguno (default), control_getset o control_entidad, '
                                                              'como en mdj_validar'),
           'salida': SALIDA, 'forzar': FORZAR}, ['archivo', 'diagrama', 'lifelines', 'mensajes']),
      rw('Generar secuencia', destructive=True))
def t_sec_generar(a):
    doc = M.Doc(a['archivo'])
    info = M.generar_secuencia(doc, a['diagrama'], a['lifelines'], a['mensajes'], a.get('opciones'),
                               a.get('fragmentos'), a.get('notas'))
    dg = doc.diagram(a['diagrama'])
    info['fragmentos'] = [U.dibujar_fragmento(doc, dg, g['operador'], g['nombre'], g['izq'], g['arriba'], g['der'],
                                              g['abajo'], g['operandos'])['fragmento'] for g in info.pop('_fragmentos')]
    oose = M.reglas_oose(doc, a.get('metodos') or 'ninguno')  # antes de guardar: si fallara, no debe quedar un archivo escrito con respuesta de error
    try:
        flujo = CO.revisar_flujo(doc, a['diagrama'])
    except M.MdjError as e:  # la revision no debe impedir guardar lo generado
        flujo = {'error': str(e)}
    res = escribir(doc, a, info)
    res['oose'] = oose
    res['flujo'] = flujo
    return res


# ---------------------------------------------------------------------------
# Revision de argumentos contra el esquema
# ---------------------------------------------------------------------------

_TIPOS = {'string': lambda v: isinstance(v, str),
          'number': lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and (isinstance(v, int) or math.isfinite(v)),
          'boolean': lambda v: isinstance(v, bool),
          'array': lambda v: isinstance(v, list),
          'object': lambda v: isinstance(v, dict)}


def revisar_args(schema, args, ruta='argumentos'):
    if not isinstance(args, dict):
        return f'{ruta} debe ser un objeto'
    props = schema.get('properties', {})
    for r in schema.get('required', []):
        if r not in args or args[r] is None:
            return f'Falta el argumento "{r}"'
    if schema.get('additionalProperties') is False:
        extra = [k for k in args if k not in props]
        if extra:
            return f'Argumentos que no existen: {extra}. Validos: {list(props)}'
    for k, v in args.items():
        sc = props.get(k)
        if not sc or v is None:
            continue
        t = sc.get('type')
        if t and not _TIPOS[t](v):
            return f'"{k}" debe ser {t}'
        if 'enum' in sc and v not in sc['enum']:
            return f'"{k}" debe ser uno de {sc["enum"]}'
        if t == 'array' and 'items' in sc:
            it = sc['items']
            for i, x in enumerate(v):
                if it.get('type') == 'object':
                    e = revisar_args(it, x, f'{k}[{i}]')
                    if e:
                        return f'{k}[{i}]: {e}'
                elif it.get('type') and not _TIPOS[it['type']](x):
                    return f'{k}[{i}] debe ser {it["type"]}'
                elif it.get('type') == 'array' and 'items' in it:
                    if any(not _TIPOS[it['items'].get('type', 'number')](y) for y in x) or \
                            ('minItems' in it and len(x) < it['minItems']) or ('maxItems' in it and len(x) > it['maxItems']):
                        return f'{k}[{i}] no tiene la forma esperada'
    return None


# ---------------------------------------------------------------------------
# JSON-RPC por stdio
# ---------------------------------------------------------------------------

def send(msg):
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + '\n')
    sys.stdout.flush()


def _error(mid, code, message):
    return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': code, 'message': message}}


def _texto_json(out):
    text = json.dumps(out, ensure_ascii=False, indent=1)
    # respuestas grandes en JSON compacto: la sangria las infla ~40 % y el cliente las tiene que leer completas
    return text if len(text) <= 20000 else json.dumps(out, ensure_ascii=False, separators=(',', ':'))


def _resumen_args(args, limite=500):
    texto = json.dumps(args, ensure_ascii=False, default=str)
    return texto if len(texto) <= limite else texto[:limite] + f'... ({len(texto)} caracteres)'


def llamar_herramienta(p):
    """Resultado MCP de tools/call. None si la herramienta no existe (lo reporta handle como error JSON-RPC)."""
    t = next((t for t in TOOLS if t['name'] == p.get('name')), None)
    if t is None:
        log.warning('herramienta desconocida: %s', p.get('name'))
        return None
    args = p.get('arguments') or {}
    if log.isEnabledFor(logging.DEBUG):
        log.debug('%s %s', t['name'], _resumen_args(args))
    problema = revisar_args(t['inputSchema'], args)
    if problema:
        log.info('%s: argumentos invalidos: %s', t['name'], problema)
        return {'content': [{'type': 'text', 'text': f'Error: {problema}'}], 'isError': True}
    inicio = time.monotonic()
    try:
        out = t['fn'](resolver_rutas(args))
        log.info('%s: ok en %.2f s', t['name'], time.monotonic() - inicio)
        if isinstance(out, dict) and '__content__' in out:
            return {'content': out['__content__'], 'isError': False}
        text = out if isinstance(out, str) else _texto_json(out)
        return {'content': [{'type': 'text', 'text': text}], 'isError': False}
    except M.MdjError as e:
        log.info('%s: %s', t['name'], e)
        return {'content': [{'type': 'text', 'text': f'Error: {e}'}], 'isError': True}
    except Exception as e:
        log.exception('%s: error inesperado con %s', t['name'], _resumen_args(args))
        return {'content': [{'type': 'text', 'text': f'Error inesperado: {type(e).__name__}: {e}'}], 'isError': True}


def handle(msg):
    """Procesa un mensaje JSON-RPC y devuelve la respuesta, o None cuando no corresponde responder
    (notificaciones, que no traen "id", y respuestas a algo que no pedimos)."""
    if not isinstance(msg, dict):
        return _error(None, -32600, 'Solicitud invalida: se esperaba un objeto')
    notificacion = 'id' not in msg
    mid = msg.get('id')
    if 'method' not in msg:
        if 'result' in msg or 'error' in msg:
            return None
        return None if notificacion else _error(mid, -32600, 'Solicitud invalida: falta "method"')
    method = msg['method']
    if not isinstance(method, str):
        return None if notificacion else _error(mid, -32600, 'Solicitud invalida: "method" debe ser texto')
    try:
        params = msg.get('params') or {}
        if not isinstance(params, dict):
            return None if notificacion else _error(mid, -32602, '"params" debe ser un objeto')
        if method == 'initialize':
            pv = params.get('protocolVersion')
            result = {'protocolVersion': pv if pv in PROTOCOLOS else PROTOCOLOS[0],
                      'capabilities': {'tools': {'listChanged': False}},
                      'serverInfo': {'name': 'staruml', 'title': 'StarUML (.mdj)', 'version': VERSION},
                      'instructions': INSTRUCCIONES}
        elif method == 'ping':
            result = {}
        elif method == 'tools/list':
            result = {'tools': [{k: t[k] for k in ('name', 'description', 'inputSchema', 'annotations')} for t in TOOLS]}
        elif method == 'tools/call':
            result = llamar_herramienta(params)
            if result is None:
                return None if notificacion else _error(mid, -32602, f'Herramienta desconocida: {params.get("name")}')
        elif method.startswith('notifications/'):
            return None
        elif method in ('resources/list', 'prompts/list'):
            result = {'resources': []} if method == 'resources/list' else {'prompts': []}
        else:
            return None if notificacion else _error(mid, -32601, f'Metodo no soportado: {method}')
        return None if notificacion else {'jsonrpc': '2.0', 'id': mid, 'result': result}
    except Exception as e:
        log.exception('error interno en %s', method)
        return None if notificacion else _error(mid, -32603, str(e))


def _constante_no_json(c):
    raise ValueError(f'{c} no es JSON valido')


def configurar_log():
    """Bitacora solo por stderr (stdout es el canal JSON-RPC). Nivel en STARUML_MCP_LOG_LEVEL; WARNING por omision."""
    pedido = os.environ.get('STARUML_MCP_LOG_LEVEL', '').strip().upper()
    nivel = pedido if pedido in NIVELES_LOG else 'WARNING'
    manejador = logging.StreamHandler(sys.stderr)
    manejador.setFormatter(logging.Formatter('%(asctime)s staruml-mcp %(levelname)s %(message)s'))
    log.handlers[:] = [manejador]
    log.setLevel(nivel)
    log.propagate = False
    if pedido and pedido != nivel:
        log.warning('STARUML_MCP_LOG_LEVEL=%r no es un nivel valido (%s); se usa WARNING', pedido, ', '.join(NIVELES_LOG))
    log.info('staruml-mcp %s con Python %s', VERSION, sys.version.split()[0])


def _lineas_de_entrada():
    """Lineas de stdin como texto. Se leen en bytes y se decodifican como UTF-8 una por una (MCP habla UTF-8; en
    Windows las tuberias usarian cp1252 y los acentos llegarian como mojibake). Una linea que no es UTF-8 valido
    sale como None, para contestarla con un error y seguir con la siguiente."""
    for crudo in getattr(sys.stdin, 'buffer', sys.stdin):  # sin buffer si stdin fue reemplazado (p. ej. en pruebas)
        if isinstance(crudo, bytes):
            try:
                crudo = crudo.decode('utf-8')
            except UnicodeDecodeError:
                log.warning('linea que no es UTF-8 valido: %r', crudo[:200])
                yield None
                continue
        yield crudo


def main():
    # MCP habla UTF-8 (en Windows la tuberia usaria cp1252). Un surrogate suelto (llega escapado como \udxxx en el
    # JSON y vuelve en la respuesta) sale como el mismo escape, que sigue siendo JSON valido; en modo estricto
    # tumbaria el servidor
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='backslashreplace', newline='\n')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='backslashreplace')
    configurar_log()
    for line in _lineas_de_entrada():
        if line is None:
            send(_error(None, -32700, 'La linea no es UTF-8 valido'))
            continue
        line = line.strip()
        if not line:
            continue
        try:
            # NaN e Infinity no son JSON: si pasaran, terminarian escritos en el .mdj y StarUML ya no lo abriria
            msg = json.loads(line, parse_constant=_constante_no_json)
        except ValueError:
            log.warning('linea que no es JSON: %s', line[:200])
            send({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'JSON invalido'}})
            continue
        if isinstance(msg, list):  # lote JSON-RPC: una sola respuesta con el arreglo de respuestas
            if not msg:
                send(_error(None, -32600, 'Solicitud invalida: lote vacio'))
                continue
            respuestas = [r for r in (handle(m) for m in msg) if r is not None]
            if respuestas:
                send(respuestas)
        else:
            r = handle(msg)
            if r is not None:
                send(r)


if __name__ == '__main__':
    main()
