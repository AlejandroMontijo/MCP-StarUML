# Biblioteca para leer, validar y editar archivos .mdj de StarUML sin abrir la aplicacion.
# Reglas de trabajo que respeta (ver docs/reglas.md):
#  - Guarda siempre con json.dump(d, f, ensure_ascii=False, indent='\t'), igual que StarUML.
#  - Respalda antes de escribir y no escribe si la aplicacion de StarUML esta abierta (o si no se puede saber).
#  - No escribe un cambio que deje el archivo peor de lo que estaba: ids duplicados, referencias colgantes,
#    _parent incoherente o numeros NaN/infinito (StarUML ya no lo abriria).
#  - IDs con el mismo formato de StarUML: 4 bytes cero + 6 bytes de timestamp en ms + 4 aleatorios, en base64.
#  - StarUML recalcula el primer y ultimo punto de cada linea: queda donde la recta del centro de la caja
#    hacia el punto vecino cruza el borde. Aqui se calcula igual (junction) para que el archivo quede limpio.
import base64
import copy
import datetime
import glob
import json
import math
import os
import plistlib
import random
import re
import shutil
import subprocess
import time
import unicodedata
from collections import Counter

from . import vivo as V

HERE = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(HERE)  # carpeta del repositorio
BACKUP_DIR = os.environ.get('STARUML_MCP_BACKUP_DIR', os.path.join(RAIZ, 'respaldos'))

_TIPOS = {}


def tipos_staruml():
    """Tipos del metamodelo de StarUML (datos/metamodelo.json): {tipo: {'super': ...}}. Vacio si no esta."""
    if 'tipos' not in _TIPOS:
        try:
            with open(os.path.join(HERE, 'datos', 'metamodelo.json'), encoding='utf-8') as f:
                _TIPOS['tipos'] = json.load(f)['tipos']
        except (OSError, ValueError, KeyError):
            _TIPOS['tipos'] = {}
    return _TIPOS['tipos']


def es_subtipo(t, base):
    tipos = tipos_staruml()
    while t:
        if t == base:
            return True
        t = tipos.get(t, {}).get('super')
    return False


class MdjError(Exception):
    pass


def ref(i):
    return {'$ref': i}


# ---------------------------------------------------------------------------
# Estado de la aplicacion
# ---------------------------------------------------------------------------

def _programas_windows(*partes):
    bases = [os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)')]
    if os.environ.get('LOCALAPPDATA'):
        bases += [os.environ['LOCALAPPDATA'], os.path.join(os.environ['LOCALAPPDATA'], 'Programs')]
    return [os.path.join(b, *partes) for b in bases if b]


def _buscar_ejecutable(variable, rutas, nombres):
    """La variable de entorno manda (si apunta a algo que no existe, no se adivina otra cosa); luego las rutas tipicas
    de cada sistema y al final el PATH."""
    env = os.environ.get(variable)
    if env:
        return env if os.path.exists(env) else None
    for p in rutas:
        if os.path.exists(p):
            return p
    return next((w for w in map(shutil.which, nombres) if w), None)


# donde se busca la app en macOS: instalada, y en un .dmg montado (StarUML 8 se puede usar sin instalar)
# (patrones: macOS nombra "StarUML 2.app" a una segunda copia instalada junto a otra version)
_STARUML_MAC = ('~/Applications/StarUML*.app/Contents/MacOS/StarUML', '/Applications/StarUML*.app/Contents/MacOS/StarUML')
_STARUML_DMG = '/Volumes/*/StarUML*.app/Contents/MacOS/StarUML'


def version_staruml(cli=None):
    """Version de la aplicacion de StarUML del ejecutable (o del que se encuentre), leida del Info.plist de su .app en
    macOS: '8.1.0'. None si no se sabe (otros sistemas o sin Info.plist)."""
    cli = cli or staruml_cli()
    if not cli:
        return None
    plist = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(cli))), 'Info.plist')
    try:
        with open(plist, 'rb') as f:
            v = plistlib.load(f).get('CFBundleShortVersionString')
    except Exception:
        return None
    return v if isinstance(v, str) and v.strip() else None


def _clave_version(cli):
    return tuple(int(x) for x in re.findall(r'\d+', version_staruml(cli) or '')[:3])


def staruml_cli():
    """El CLI de StarUML. La variable de entorno manda; en macOS se buscan la app instalada (~/Applications y
    /Applications) y la de un .dmg montado (/Volumes/StarUML 8.1.0/StarUML.app) y, si hay varias, gana la version mas
    nueva (a la par, la del orden de busqueda); luego Linux, Windows y el PATH."""
    if not os.environ.get('STARUML_MCP_STARUML_BIN'):
        mac = [x for p in _STARUML_MAC for x in sorted(glob.glob(os.path.expanduser(p)))] + sorted(glob.glob(_STARUML_DMG))
        hay = [p for p in mac if os.path.exists(p)]
        if hay:
            return max(hay, key=_clave_version)
    return _buscar_ejecutable('STARUML_MCP_STARUML_BIN',
                              ['/opt/StarUML/staruml', '/usr/lib/staruml/staruml'] + _programas_windows('StarUML', 'StarUML.exe'),
                              ('staruml', 'StarUML'))


def chrome_bin():
    return _buscar_ejecutable('STARUML_MCP_CHROME_BIN',
                              ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                               os.path.expanduser('~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
                               '/Applications/Chromium.app/Contents/MacOS/Chromium',
                               '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge']
                              + _programas_windows('Google', 'Chrome', 'Application', 'chrome.exe')
                              + _programas_windows('Microsoft', 'Edge', 'Application', 'msedge.exe'),
                              ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome',
                               'msedge', 'microsoft-edge'))


# el ejecutable de la aplicacion: dentro del .app en macOS; staruml o la AppImage en Linux
_EXE_MAC = re.compile(r'StarUML\.app/Contents/MacOS/StarUML(?=\s|$)', re.I)
_EXE_LINUX = re.compile(r'(?:^|/)(?:staruml|StarUML[^/]*?\.AppImage)(?=\s|$)', re.I)


def _es_carpeta_del_ejecutable(previo):
    """True si lo que hay antes del nombre del ejecutable es solo su carpeta, y no otro programa con argumentos
    (python3 /x/StarUML MCP/server.py, vim /x/staruml notas.txt). La carpeta puede tener espacios
    (/Volumes/StarUML 6.2.2/StarUML.app/...): se acepta si es una ruta absoluta sin opciones ni separadores de la
    shell y ningun tramo inicial hasta un espacio es un archivo (ese seria el programa que de verdad corre)."""
    if not re.search(r'\s', previo):
        return True
    if not previo.startswith('/') or re.search(r'\s(?:-\S|~)|[;|&`$]', previo):
        return False
    # el ejecutable de otra aplicacion de macOS seguido de argumentos (.../Python.app/Contents/MacOS/Python /x/...)
    if re.search(r'\.app/Contents/MacOS/[^/\s]+\s', previo):
        return False
    return not any(os.path.isfile(previo[:m.start()]) for m in re.finditer(r'\s', previo))


def es_gui_staruml(cmd):
    """True si la linea de comando es la aplicacion de StarUML: macOS (StarUML.app), Linux (/opt/StarUML/staruml,
    AppImage). El ejecutable tiene que ir al inicio de la linea: no cuenta otro programa que solo lo menciona en sus
    argumentos. Tampoco las exportaciones por CLI (staruml image ...) ni los procesos auxiliares de Electron."""
    cmd = cmd.strip()
    m = _EXE_MAC.search(cmd) or _EXE_LINUX.search(cmd)
    if not m or not _es_carpeta_del_ejecutable(cmd[:m.start()]):
        return False
    args = cmd[m.end():].split()
    return not args or (args[0].lower() not in ('image', 'html', 'ejs', 'exec', 'pdf')
                        and not any(a.startswith('--type=') for a in args))


def staruml_gui_abierto():
    """True si la aplicacion de StarUML (no una exportacion por CLI) esta corriendo, False si no, y None si no se
    pudo averiguar (sin ps ni tasklist). Quien escribe trata None como abierto."""
    try:
        if os.name == 'nt':  # tasklist no da la linea de comando: cualquier StarUML.exe cuenta como abierto
            r = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True, timeout=10)
            if r.returncode:
                return None
            return any(l.lower().startswith('"staruml.exe"') for l in r.stdout.splitlines())
        # -ww: sin eso ps recorta la linea al ancho de la terminal (80 columnas sin terminal) y una ruta larga
        # (~/Applications con un usuario de nombre largo) deja de reconocerse
        r = subprocess.run(['ps', '-Aww', '-o', 'pid=,command='], capture_output=True, text=True, timeout=10)
    except Exception:
        return None
    if r.returncode:
        return None
    for line in r.stdout.splitlines():
        partes = line.strip().split(None, 1)
        if len(partes) > 1 and es_gui_staruml(partes[1]):
            return True
    return False


# ---------------------------------------------------------------------------
# Documento
# ---------------------------------------------------------------------------

class Doc:
    def __init__(self, path):
        self.path = os.path.abspath(os.path.expanduser(path))
        if not os.path.exists(self.path):
            raise MdjError(f'No existe el archivo: {self.path}')
        with open(self.path, encoding='utf-8') as f:
            self._texto = f.read()  # estado al cargar: al guardar se compara contra el para no empeorar el archivo
        try:
            self.d = json.loads(self._texto)
        except ValueError as e:
            raise MdjError(f'{self.path} no es un .mdj valido (JSON mal formado: {e})') from None
        if not isinstance(self.d, dict):
            raise MdjError(f'{self.path} no es un .mdj valido (la raiz no es un objeto)')
        self.reindex()
        self._ts = int(time.time() * 1000) - 600000
        self._rnd = random.Random()

    # --- indices ---
    def reindex(self):
        self.ids, self.parent = {}, {}

        def walk(o, p=None):
            if isinstance(o, dict):
                if '_id' in o:
                    self.ids[o['_id']] = o
                    if p is not None:
                        self.parent[o['_id']] = p
                    p = o['_id']
                for v in o.values():
                    walk(v, p)
            elif isinstance(o, list):
                for v in o:
                    walk(v, p)
        walk(self.d)

    def new_id(self):
        while True:
            self._ts += self._rnd.randint(1, 5)
            s = base64.b64encode(b'\x00' * 4 + self._ts.to_bytes(6, 'big') + os.urandom(4)).decode()
            if s not in self.ids:
                self.ids[s] = None
                return s

    def get(self, i):
        o = self.ids.get(i)
        if o is None:
            raise MdjError(f'No existe el id {i}')
        return o

    def name_of(self, i):
        o = self.ids.get(i)
        return (o.get('name') or o.get('_type')) if o else '?'

    # --- busqueda ---
    def find(self, spec, types=None, sin_diagramas=False):
        """Busca un elemento por id o por nombre. 'Tipo:Nombre' limita el tipo (p. ej. UMLClass:Cliente); types limita
        los tipos aceptados, tambien cuando se da un id."""
        if isinstance(spec, dict):
            spec = spec.get('$ref')
        if spec in self.ids and self.ids[spec] is not None:
            o = self.ids[spec]
            if types is not None and o['_type'] not in types:
                raise MdjError(f'{spec} es {o["_type"]} ({o.get("name") or "sin nombre"}); se esperaba {" o ".join(types)}')
            return o
        tipo = None
        if isinstance(spec, str) and ':' in spec and (spec.split(':', 1)[0].startswith('UML')
                                                      or spec.split(':', 1)[0] in tipos_staruml()):
            tipo, spec = spec.split(':', 1)
        def acepta(o):
            return (tipo is None or o['_type'] == tipo) and (types is None or o['_type'] in types) \
                and not o['_type'].endswith('View') and not (sin_diagramas and 'Diagram' in o['_type'])
        cands = [o for o in self.ids.values() if o and o.get('name') == spec and acepta(o)]
        if not cands:
            cands = self._por_ruta(spec, acepta)
        if not cands:
            raise MdjError(f'No encontre "{spec}"' + (f' de tipo {tipo or types}' if (tipo or types) else ''))
        if len(cands) > 1:
            raise MdjError(f'"{spec}" es ambiguo ({self.opciones(cands)}). Usa el id, Tipo:Nombre o la ruta con '
                           f'sus carpetas ({self.ruta_corta(cands[0])}).')
        return cands[0]

    def _por_ruta(self, spec, acepta):
        """Los elementos que acepta cuya ruta termina en spec ('Diseño/CU-01' o 'Diseño / CU-01'): las carpetas de
        analisis y de diseno de un caso de uso se llaman igual."""
        partes = [x.strip() for x in spec.split('/')] if isinstance(spec, str) and '/' in spec else []
        if len(partes) < 2 or not all(partes):
            return []
        seguidos, saltando = [], []
        for o in self.ids.values():
            if not o or o.get('name') != partes[-1] or not acepta(o):
                continue
            i, k, contiguo = self.parent.get(o['_id']), len(partes) - 2, True
            while k >= 0 and i:
                if (self.ids.get(i) or {}).get('name') == partes[k]:
                    k -= 1
                else:
                    contiguo = False
                i = self.parent.get(i)
            if k < 0:
                (seguidos if contiguo else saltando).append(o)
        # 'BO/EquipoBO' es la clase dentro de BO, no su constructor EquipoBO (dentro de la clase, que esta en BO)
        return seguidos or saltando

    def ruta_corta(self, o):
        """'Diseño/CU-01': el elemento con su contenedor, como lo acepta find."""
        dueno = self.ids.get(self.parent.get(o['_id'])) or {}
        return f"{dueno.get('name')}/{o.get('name')}" if dueno.get('name') and dueno.get('_type') != 'Project' \
            else o.get('name')

    def opciones(self, cands):
        return ', '.join(f"{c['_type']}:{c['_id']} en {ruta_de(self, self.parent.get(c['_id']))}" for c in cands[:6])

    def diagram(self, spec):
        if spec in self.ids and self.ids[spec] and 'Diagram' in self.ids[spec]['_type']:
            return self.ids[spec]
        tipo = None
        if isinstance(spec, str) and re.match(r'^[A-Za-z]*Diagram:', spec):
            tipo, spec = spec.split(':', 1)
        cands = [o for o in self.ids.values() if o and 'Diagram' in o.get('_type', '') and o.get('name') == spec
                 and (tipo is None or o['_type'] == tipo)]
        if not cands:
            cands = self._por_ruta(spec, lambda o: 'Diagram' in o.get('_type', '') and (tipo is None or o['_type'] == tipo))
        if not cands:
            raise MdjError(f'No encontre el diagrama "{spec}"')
        if len(cands) > 1:
            raise MdjError(f'Hay {len(cands)} diagramas "{spec}": ' + self.opciones(cands) +
                           f'. Usa el id o la ruta con sus carpetas ({self.ruta_corta(cands[0])}).')
        return cands[0]

    def diagrams(self):
        return [o for o in self.ids.values() if o and 'Diagram' in o.get('_type', '')]

    def views_of(self, model_id, diagram=None):
        res = []
        for dg in ([diagram] if diagram else self.diagrams()):
            for v in dg.get('ownedViews', []):
                m = v.get('model')
                if isinstance(m, dict) and m.get('$ref') == model_id:
                    res.append((dg, v))
        return res

    def view_in(self, dg, spec):
        """Vista dentro de un diagrama: por id de vista, o por el elemento que representa."""
        for v in dg.get('ownedViews', []):
            if v['_id'] == spec:
                return v
        el = self.find(spec)
        vs = self.views_of(el['_id'], dg)
        if not vs:
            raise MdjError(f'"{self.name_of(el["_id"])}" no tiene vista en {dg.get("name")}')
        return vs[0][1]

    # --- estereotipos ---
    def stereotype_id(self, name):
        """Id del estereotipo. Si es de robustez y el proyecto no tiene el perfil estandar, se lo agrega como StarUML
        (self.perfil_agregado queda en True)."""
        for _ in range(2):
            for o in self.ids.values():
                if o and o.get('_type') == 'UMLStereotype' and o.get('name') == name:
                    return o['_id']
            if name not in ('boundary', 'control', 'entity'):
                break
            from . import proyecto
            if not proyecto.asegurar_perfil(self):
                break
            self.perfil_agregado = True
        raise MdjError(f'No hay estereotipo "{name}" en el perfil del archivo')

    def kind(self, el):
        """'actor', 'boundary', 'control', 'entity' o el tipo."""
        if el is None:
            return '?'
        if el['_type'] == 'UMLActor':
            return 'actor'
        st = el.get('stereotype')
        if isinstance(st, dict):
            s = self.ids.get(st.get('$ref'))
            if s:
                return s.get('name', '?')
        elif isinstance(st, str) and st:
            return st
        return el['_type']

    # --- guardado ---
    def save(self, out=None, backup=True, force=False):
        """Escribe el .mdj (validado y con respaldo). Si StarUML esta abierto con este mismo archivo, sin cambios sin
        guardar y con su API encendida, escribe y luego le pide a StarUML que lo recargue (self.vivo dice como le fue).
        Si StarUML esta abierto de otra forma, no escribe salvo con force."""
        target = os.path.abspath(os.path.expanduser(out)) if out else self.path
        self.vivo = None
        recargar = descartar = False
        abierto = staruml_gui_abierto()
        if abierto is not False:
            e = V.abierto_en_vivo(target)
            if e and not e.get('otro_archivo'):
                if e.get('modificado') and not force:
                    raise MdjError('StarUML tiene abierto este archivo con cambios sin guardar (StarUML 8.1 los sigue '
                                   'marcando aunque se deshagan). Guardalos en StarUML (Cmd+S / Ctrl+S) y vuelve a '
                                   'intentarlo, o usa forzar=true: el MCP respalda lo que StarUML tiene en memoria, '
                                   'escribe y vuelve a cargar el archivo en StarUML, descartando esos cambios.')
                recargar = True
                descartar = bool(e.get('modificado'))
            elif not force:
                if e and e.get('otro_archivo') and not e.get('archivo'):
                    raise MdjError('StarUML esta abierto con un modelo sin archivo asociado (uno nuevo sin guardar, o '
                                   'uno que cargo el MCP y del que ya no queda registro) y no se puede saber si es este. '
                                   'En StarUML usa File > Save As sobre este .mdj (o cierralo sin guardar y abre este '
                                   'archivo), o usa forzar=true si sabes que no hay nada que perder en StarUML.')
                if e and e.get('otro_archivo'):
                    raise MdjError(f'StarUML esta abierto con otro archivo ({e.get("archivo") or "sin guardar"}). Abre en '
                                   'StarUML este .mdj (el MCP lo escribe y StarUML lo recarga solo), cierralo, o usa '
                                   'forzar=true si sabes que no tiene este archivo cargado en otra ventana.')
                if abierto:
                    raise MdjError('StarUML esta abierto. Cierralo (sin guardar) antes de escribir el .mdj, o enciende '
                                   'su API (Preferencias > API Server, StarUML 8.1 o mas nueva) para que lo recargue '
                                   'solo, o usa forzar=true si sabes que no tiene este archivo cargado.')
                raise MdjError('No se pudo saber si StarUML esta abierto (no hay ps ni tasklist). '
                               'Usa forzar=true si sabes que no tiene este archivo cargado.')
        # se valida en memoria antes de tocar el disco: si el cambio empeora el archivo, no se escribe nada
        nuevos = self.problemas_nuevos()
        if nuevos:
            raise MdjError('No se escribio nada: el cambio dejaria el .mdj inconsistente (' + '; '.join(nuevos) + ')')
        try:
            texto = json.dumps(self.d, ensure_ascii=False, indent='\t', allow_nan=False)
        except ValueError:
            raise MdjError('No se escribio nada: el modelo tiene numeros NaN o infinitos, que StarUML no puede leer') from None
        bk = None
        if backup and os.path.exists(target):
            bk = backup_file(target)
        # las entradas None del indice de ids nuevos no se guardan: solo sirven para no repetir ids
        tmp = target + '.tmp_mcp'
        try:
            with open(tmp, 'w', encoding='utf-8', newline='\n') as f:  # saltos \n como StarUML, tambien en Windows
                f.write(texto)
            os.replace(tmp, target)
        except Exception:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        self.path = target
        self._texto = texto
        self.reindex()
        if recargar:
            respaldo_memoria = None
            if descartar:  # forzar con cambios sin guardar en StarUML: se guardan aparte antes de reemplazarlos
                try:
                    respaldo_memoria = backup_texto(V.modelo_en_memoria(), target, 'staruml_sin_guardar')
                except (V.VivoError, OSError, ValueError) as err:
                    respaldo_memoria = f'no se pudo respaldar: {err}'
            try:
                self.vivo = V.recargar(target, self.d)
                if descartar:
                    self.vivo['descartado_en_staruml'] = ('Se reemplazaron los cambios sin guardar que tenia StarUML; '
                                                         f'respaldo: {respaldo_memoria}')
            except V.VivoError as err:  # el archivo ya quedo escrito: solo se avisa
                self.vivo = {'recargado': False, 'problema': str(err),
                             'que_hacer': 'El .mdj si se guardo. En StarUML usa File > Open para volver a abrirlo '
                                          '(no guardes antes: pisarias el cambio).'}
        return bk

    def problemas_nuevos(self):
        """Problemas de integridad del modelo en memoria que no estaban al cargarlo. Se comparan por id y no por
        conteo, para que un archivo que ya venia con problemas se pueda seguir editando sin sumarle otros."""
        _, dup, colg, mism = integridad(self.d)
        if not (dup or colg or mism):
            return []
        _, dup0, colg0, mism0 = integridad(json.loads(self._texto))
        res = []
        for nombre, ahora, antes in (('ids duplicados', dup, dup0),
                                     ('referencias colgantes', [r for r, _ in colg], [r for r, _ in colg0]),
                                     ('_parent incoherente', [i for i, _ in mism], [i for i, _ in mism0])):
            n = sorted(set((Counter(ahora) - Counter(antes)).elements()))
            if n:
                res.append(f'{nombre}: ' + ', '.join(n[:5]) + (f' y {len(n) - 5} mas' if len(n) > 5 else ''))
        return res


def backup_texto(texto, path, sufijo):
    """Guarda texto en la carpeta de respaldos con el nombre del .mdj y un sufijo (no rota los respaldos normales)."""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    dst = os.path.join(BACKUP_DIR, f'{base}_{sufijo}_{stamp}.mdj')
    n = 1
    while os.path.exists(dst):
        dst = os.path.join(BACKUP_DIR, f'{base}_{sufijo}_{stamp}_{n}.mdj'); n += 1
    with open(dst, 'w', encoding='utf-8', newline='\n') as f:
        f.write(texto)
    return dst


def backup_file(path, folder=None):
    """Copia el archivo a la carpeta de respaldos (o a la indicada) y revisa que quede identico. Los respaldos viejos
    solo se rotan en la carpeta de respaldos del servidor: en una carpeta indicada no se borra nada."""
    rotar = folder is None
    folder = folder or BACKUP_DIR
    os.makedirs(folder, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    dst = os.path.join(folder, f'{base}_{stamp}.mdj')
    n = 1
    while os.path.exists(dst):
        dst = os.path.join(folder, f'{base}_{stamp}_{n}.mdj'); n += 1
    shutil.copy2(path, dst)
    with open(path, 'rb') as a, open(dst, 'rb') as b:
        if a.read() != b.read():
            raise MdjError('El respaldo no quedo identico al original')
    # rotacion: se conservan los ultimos STARUML_MCP_BACKUP_KEEP respaldos de este archivo (0 = todos)
    try:
        keep = int(os.environ.get('STARUML_MCP_BACKUP_KEEP', '100'))
    except ValueError:
        keep = 100
    if keep > 0 and rotar:
        patron = re.compile(re.escape(base) + r'_\d{8}_\d{6}(_\d+)?\.mdj$')
        propios = sorted((f for f in os.listdir(folder) if patron.match(f)),
                         key=lambda f: os.path.getmtime(os.path.join(folder, f)))
        for f in propios[:-keep]:
            if os.path.join(folder, f) != dst:
                os.remove(os.path.join(folder, f))
    return dst


# ---------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------

def resumen(doc):
    out = {'proyecto': doc.d.get('name'), 'archivo': doc.path, 'ids': sum(1 for v in doc.ids.values() if v), 'diagramas': []}
    for dg in doc.diagrams():
        path = []
        p = doc.parent.get(dg['_id'])
        while p:
            path.append(doc.name_of(p)); p = doc.parent.get(p)
        out['diagramas'].append({'id': dg['_id'], 'tipo': dg['_type'], 'nombre': dg.get('name'),
                                 'vistas': len(dg.get('ownedViews', [])), 'abre_por_defecto': bool(dg.get('defaultDiagram')),
                                 'ruta': ' / '.join(reversed(path))})
    cnt = {}
    for o in doc.ids.values():
        if o and o['_type'] in ('UMLClass', 'UMLActor'):
            k = doc.kind(o); cnt[k] = cnt.get(k, 0) + 1
    out['clases_por_estereotipo'] = cnt
    return out


def modelo(doc, filtro=None, paquete=None, limite=None, desde=0):
    clases, asoc, gen = [], [], []
    pk = doc.find(paquete)['_id'] if paquete else None
    vistas_de = {}
    for dg in doc.diagrams():
        for v in dg.get('ownedViews', []):
            m = v.get('model')
            if isinstance(m, dict):
                vistas_de.setdefault(m.get('$ref'), []).append(dg.get('name'))
    for o in doc.ids.values():
        if not o:
            continue
        if o['_type'] in ('UMLClass', 'UMLActor', 'UMLInterface'):
            if pk and doc.parent.get(o['_id']) != pk:
                continue
            if filtro and filtro.lower() not in (o.get('name') or '').lower():
                continue
            clases.append({'id': o['_id'], 'nombre': o.get('name'), 'estereotipo': doc.kind(o),
                           'paquete': doc.name_of(doc.parent.get(o['_id'])),
                           'atributos': [a.get('name') for a in o.get('attributes', [])],
                           'operaciones': [a.get('name') for a in o.get('operations', [])],
                           'documentacion': o.get('documentation', '')})
    for o in doc.ids.values():
        if not o:
            continue
        if o['_type'] == 'UMLAssociation':
            e1, e2 = o['end1'], o['end2']
            n1, n2 = doc.name_of(e1['reference']['$ref']), doc.name_of(e2['reference']['$ref'])
            if filtro and filtro.lower() not in (n1 + n2).lower():
                continue
            asoc.append({'id': o['_id'], 'duenio': doc.name_of(doc.parent.get(o['_id'])), 'nombre': o.get('name', ''),
                         'extremo1': {'clase': n1, 'mult': e1.get('multiplicity', ''), 'rol': e1.get('name', ''),
                                      'navegable': e1.get('navigable') == 'navigable'},
                         'extremo2': {'clase': n2, 'mult': e2.get('multiplicity', ''), 'rol': e2.get('name', ''),
                                      'navegable': e2.get('navigable') == 'navigable'},
                         'vistas': vistas_de.get(o['_id'], [])})
        elif o['_type'] in ('UMLGeneralization', 'UMLRealization', 'UMLDependency', 'UMLInterfaceRealization'):
            s, t = doc.name_of(o['source']['$ref']), doc.name_of(o['target']['$ref'])
            if filtro and filtro.lower() not in (s + t).lower():
                continue
            gen.append({'id': o['_id'], 'tipo': o['_type'], 'de': s, 'a': t})
    res = {'clases': clases, 'asociaciones': asoc, 'otras_relaciones': gen}
    if limite:
        desde, limite = max(0, int(desde or 0)), int(limite)
        total = {k: len(v) for k, v in res.items()}
        res = {k: v[desde:desde + limite] for k, v in res.items()}
        res.update({'total': total, 'desde': desde,
                    'siguiente_desde': desde + limite if any(n > desde + limite for n in total.values()) else None})
    return res


def interaction_of(doc, dg):
    it = doc.ids.get(doc.parent.get(dg['_id']))
    if not it or it['_type'] != 'UMLInteraction':
        raise MdjError(f'El diagrama {dg.get("name")} no cuelga de una interaccion')
    return it


def lifeline_info(doc, ll_id):
    ll = doc.ids.get(ll_id)
    if not ll:
        return ('?', '?')
    role = doc.ids.get(ll.get('represent', {}).get('$ref')) if ll.get('represent') else None
    t = doc.ids.get(role['type']['$ref']) if role and isinstance(role.get('type'), dict) else None
    if t:
        return (t.get('name'), doc.kind(t))
    return (ll.get('name') or '?', '?')


def secuencia(doc, diagrama):
    dg = doc.diagram(diagrama)
    it = interaction_of(doc, dg)
    msgs = []
    for n, m in enumerate(it.get('messages', []), 1):
        s, ks = lifeline_info(doc, m['source']['$ref'])
        t, kt = lifeline_info(doc, m['target']['$ref'])
        msgs.append({'n': n, 'de': s, 'a': t, 'tipos': f'{ks}->{kt}', 'reply': m.get('messageSort') == 'reply', 'nombre': m.get('name')})
    return {'diagrama': dg.get('name'), 'interaccion': it.get('name'),
            'lifelines': [lifeline_info(doc, l['_id'])[0] for l in it.get('participants', [])], 'mensajes': msgs}


def geometria(doc, diagrama):
    dg = doc.diagram(diagrama)
    cajas, lineas = [], []
    for v in dg.get('ownedViews', []):
        t = v['_type']
        # cajas y lineas por herencia en el metamodelo de StarUML: sirve para cualquier tipo de diagrama
        if es_subtipo(t, 'NodeView') and all(isinstance(v.get(k), (int, float)) for k in ('left', 'top', 'width', 'height')):
            m = v.get('model')
            cajas.append({'vista': v['_id'], 'tipo': t, 'elemento': doc.name_of(m['$ref']) if isinstance(m, dict) else 'NOTA',
                          'x': v.get('left'), 'y': v.get('top'), 'ancho': v.get('width'), 'alto': v.get('height'),
                          **({'texto': v.get('text', '')[:80]} if t == 'UMLNoteView' else {})})
        elif es_subtipo(t, 'EdgeView'):
            tl = doc.ids.get(v.get('tail', {}).get('$ref')); hd = doc.ids.get(v.get('head', {}).get('$ref'))
            nm = lambda x: doc.name_of(x['model']['$ref']) if x and isinstance(x.get('model'), dict) else 'nota'
            lineas.append({'vista': v['_id'], 'tipo': t, 'modelo': v.get('model', {}).get('$ref'),
                           'de': nm(tl), 'a': nm(hd), 'puntos': v.get('points')})
    return {'diagrama': dg.get('name'), 'cajas': cajas, 'lineas': lineas}


def buscar(doc, texto=None, tipo=None, limite=60):
    res = []
    for o in doc.ids.values():
        if not o or o['_type'].endswith('View') or o['_type'] in ('EdgeLabelView', 'LabelView'):
            continue
        if tipo and o['_type'] != tipo:
            continue
        nm = o.get('name') or ''
        if texto and texto.lower() not in nm.lower():
            continue
        res.append({'id': o['_id'], 'tipo': o['_type'], 'nombre': nm, 'dentro_de': doc.name_of(doc.parent.get(o['_id']))})
        if len(res) >= limite:
            break
    return res


# ---------------------------------------------------------------------------
# Validacion
# ---------------------------------------------------------------------------

def integridad(d):
    """Un solo recorrido del arbol JSON: ids vistos, ids duplicados, referencias colgantes [(ref, ruta)] y
    elementos cuyo _parent no es su contenedor real [(id, descripcion)]."""
    seen, dup, refs, mism = set(), [], [], []

    def walk(o, p=None, path=''):
        if isinstance(o, dict):
            if '$ref' in o and len(o) == 1:
                refs.append((o['$ref'], path))
            if '_id' in o:
                if o['_id'] in seen:
                    dup.append(o['_id'])
                seen.add(o['_id'])
                par = o.get('_parent')
                if p is not None and isinstance(par, dict) and par.get('$ref') != p:
                    mism.append((o['_id'], f"{o.get('_type')} {o.get('name', '')} {o['_id']}"))
                p = o['_id']
            for k, v in o.items():
                if isinstance(v, (dict, list)):
                    walk(v, p, path + '/' + k)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                if isinstance(v, (dict, list)):
                    walk(v, p, path + f'[{i}]')
    walk(d)
    colg = [(r, pth[-100:]) for r, pth in refs if r not in seen]
    return seen, dup, colg, mism


def validar(doc, oose=True, metodos='ninguno'):
    """metodos: que metodos admite la regla OOSE (ver reglas_oose)."""
    seen, dup, colg, mism = integridad(doc.d)
    res = {'ids': len(seen), 'duplicados': dup[:20], 'n_duplicados': len(dup), 'colgantes': colg[:20],
           'n_colgantes': len(colg), 'parent_mismatch': [m for _, m in mism[:20]], 'n_parent_mismatch': len(mism)}
    res['modelo'] = revisar_modelo(doc)
    if oose:
        res['oose'] = reglas_oose(doc, metodos)
        res['comportamiento'] = reglas_comportamiento(doc)
    return res


def _clave_nombre(nombre):
    """Nombre comparable: sin acentos, sin distinguir mayusculas y con espacios normalizados."""
    t = unicodedata.normalize('NFKD', nombre if isinstance(nombre, str) else '')
    return ' '.join(''.join(c for c in t if not unicodedata.combining(c)).casefold().split())


# ---------------------------------------------------------------------------
# Revision del modelo: nombres repetidos, carpetas de analisis y diseno, firmas ocultas
# ---------------------------------------------------------------------------

CONTENEDORES = ('UMLModel', 'UMLPackage', 'UMLSubsystem')
# carpetas de cada fase, por su nombre sin acentos ni mayusculas: Analisis, Modelo de analisis, Diseño, Design...
_FASE_ANALISIS = re.compile(r'(?:modelo de )?(?:analisis|analysis)(?: model)?')
_FASE_DISENO = re.compile(r'(?:modelo de )?(?:diseno|design)(?: model)?')


def _es_fase(o, patron):
    return isinstance(o, dict) and o.get('_type') in CONTENEDORES and bool(patron.fullmatch(_clave_nombre(o.get('name'))))


def en_diseno(doc, i):
    """True si el elemento esta dentro de una carpeta de diseno (Diseño, Design, Modelo de diseño). Sus clases son de
    diseno aunque lleven un estereotipo de robustez (una pantalla con el icono de boundary): no siguen las reglas de
    clases del analisis."""
    p, vistos = doc.parent.get(i), set()
    while p and p not in vistos:
        vistos.add(p)
        if _es_fase(doc.ids.get(p), _FASE_DISENO):
            return True
        p = doc.parent.get(p)
    return False


def ruta_de(doc, i):
    """'Logical View / Diseño / Negocios': el elemento y sus contenedores, sin el proyecto."""
    partes, vistos = [], set()
    while i and i not in vistos:
        vistos.add(i)
        o = doc.ids.get(i)
        if not o or o.get('_type') == 'Project':
            break
        n = o.get('name')
        partes.append(n if isinstance(n, str) and n else o.get('_type', '?'))
        i = doc.parent.get(i)
    return ' / '.join(reversed(partes))


def _tiene_diagramas(o):
    """Si el contenedor tiene algun diagrama, directo o en lo que contiene."""
    pila = [o]
    while pila:
        for h in pila.pop().get('ownedElements') or []:
            if isinstance(h, dict):
                if es_subtipo(h.get('_type', ''), 'Diagram'):
                    return True
                pila.append(h)
    return False


def _con_parametros(op):
    """Si la operacion recibe algo (parametros de entrada; el de retorno no cuenta)."""
    return isinstance(op, dict) and any(isinstance(p, dict) and p.get('direction') in (None, 'in', 'inout')
                                        for p in op.get('parameters') or [])


def _carpetas_de_diseno(doc, avisos):
    """Cada carpeta de analisis con diagramas (la de un caso de uso) necesita su carpeta del mismo nombre, con
    diagramas, en la carpeta de diseno hermana. Solo si el modelo separa las fases (Analisis y Diseño juntas)."""
    for o in doc.ids.values():
        if not o or o.get('_type') not in CONTENEDORES + ('Project',):
            continue
        hijos = [h for h in o.get('ownedElements') or [] if isinstance(h, dict)]
        an = [h for h in hijos if _es_fase(h, _FASE_ANALISIS)]
        di = [h for h in hijos if _es_fase(h, _FASE_DISENO)]
        if len(an) != 1 or len(di) != 1:
            continue
        an, di = an[0], di[0]
        en_di, pila = {}, list(di.get('ownedElements') or [])
        while pila:
            x = pila.pop()
            if isinstance(x, dict) and x.get('_type') in CONTENEDORES:
                en_di.setdefault(_clave_nombre(x.get('name')), []).append(x)
                pila.extend(x.get('ownedElements') or [])
        for p in an.get('ownedElements') or []:
            if not (isinstance(p, dict) and p.get('_type') in CONTENEDORES and _tiene_diagramas(p)):
                continue
            iguales = en_di.get(_clave_nombre(p.get('name')))
            if not iguales:
                avisos.append(f'{ruta_de(doc, p["_id"])} tiene los diagramas de analisis del caso de uso, pero '
                              f'{di.get("name")} no tiene una carpeta "{p.get("name")}": el diseno del caso de uso va en '
                              'una carpeta con el mismo nombre que la de analisis')
            elif not any(_tiene_diagramas(x) for x in iguales):
                avisos.append(f'La carpeta "{p.get("name")}" de {di.get("name")} no tiene diagramas: ahi van los de '
                              f'diseno del caso de uso, como los de analisis en {ruta_de(doc, p["_id"])}')


def _firmas_ocultas(doc, avisos):
    """Vistas de clase que muestran sus operaciones sin los parametros (showOperationSignature en false) cuando
    alguna recibe datos: buscarUnidades() en vez de buscarUnidades(estado, nombreEquipo)."""
    for dg in doc.diagrams():
        ocultas, pila = [], list(reversed(dg.get('ownedViews') or []))
        while pila:
            v = pila.pop()
            if not isinstance(v, dict):
                continue
            pila.extend(reversed(v.get('subViews') or []))
            if v.get('showOperationSignature') is not False or not muestra_compartimentos(v)[1]:
                continue
            m = doc.ids.get(v['model'].get('$ref')) if isinstance(v.get('model'), dict) else None
            if m and any(_con_parametros(op) for op in m.get('operations') or []):
                ocultas.append(m.get('name') or '(sin nombre)')
        if len(ocultas) == 1:
            avisos.append(f'{dg.get("name")}: la vista de {ocultas[0]} esconde los parametros de sus operaciones '
                          '(showOperationSignature en false): se ven sin lo que reciben')
        elif ocultas:
            avisos.append(f'{dg.get("name")}: las vistas de {", ".join(ocultas)} esconden los parametros de sus '
                          'operaciones (showOperationSignature en false): se ven sin lo que reciben')


def revisar_modelo(doc):
    """Revisiones del modelo que no dependen de OOSE. problemas: nombres repetidos en un mismo contenedor (StarUML
    los marca como error: UML002, el nombre ya esta definido). avisos: carpetas de analisis de un caso de uso sin su
    carpeta en diseno y vistas que esconden los parametros de las operaciones."""
    prob, avisos = [], []
    roles = {o['represent']['$ref'] for o in doc.ids.values()
             if o and o.get('_type') == 'UMLLifeline' and isinstance(o.get('represent'), dict)}
    for o in doc.ids.values():
        if not o:
            continue
        for campo in ('ownedElements', 'attributes', 'literals'):
            if campo == 'attributes' and o.get('_type') == 'UMLCollaboration':
                continue  # los roles de las lifelines de sus interacciones
            grupos = {}
            for h in o.get(campo) or []:
                n = h.get('name') if isinstance(h, dict) else None
                if isinstance(n, str) and n.strip() and not es_subtipo(h.get('_type', ''), 'Relationship') \
                        and h.get('_id') not in roles:  # el rol de una lifeline en un clasificador tampoco
                    grupos.setdefault((n, h.get('_type', '')), []).append(h)
            for (n, t), hs in grupos.items():
                if len(hs) > 1:
                    prob.append(f'{ruta_de(doc, o["_id"])}: hay {len(hs)} {t} que se llaman "{n}"; StarUML lo marca '
                                'como error (UML002, el nombre ya esta definido). Deja uno solo (si los dos tienen '
                                'contenido, junta lo de ambos antes de borrar el otro)')
    _carpetas_de_diseno(doc, avisos)
    _firmas_ocultas(doc, avisos)
    return {'problemas': prob, 'avisos': avisos}


def _consistencia_casos_de_uso(doc, kinds):
    """Avisos de coherencia entre cada caso de uso y el paquete de analisis homonimo (su diagrama de robustez):
    que el paquete tenga control y boundaries, que cada actor del caso de uso tenga una boundary del paquete y que
    las boundaries no atiendan a actores ajenos al caso de uso. Solo aplica si el modelo sigue esa convencion
    (al menos un caso de uso con paquete del mismo nombre)."""
    casos = [o for o in doc.ids.values() if o and o['_type'] == 'UMLUseCase']
    paquetes = {}
    for o in doc.ids.values():
        # la carpeta del mismo nombre en diseno no es la de analisis
        if o and o['_type'] == 'UMLPackage' and not en_diseno(doc, o['_id']):
            paquetes.setdefault(_clave_nombre(o.get('name')), []).append(o)
    if not casos or not any(_clave_nombre(u.get('name')) in paquetes for u in casos):
        return []

    def clases_de(pk):
        pila, out = list(pk.get('ownedElements', [])), []
        while pila:
            e = pila.pop()
            if e['_type'] == 'UMLPackage':
                pila.extend(e.get('ownedElements', []))
            elif e['_type'] in ('UMLClass', 'UMLActor'):
                out.append(e['_id'])
        return out

    vecinos = {}  # id -> ids asociados
    padres = {}  # actor -> actores generales
    for o in doc.ids.values():
        if not o:
            continue
        if o['_type'] == 'UMLAssociation':
            a, b = o['end1']['reference'].get('$ref'), o['end2']['reference'].get('$ref')
            vecinos.setdefault(a, set()).add(b)
            vecinos.setdefault(b, set()).add(a)
        elif o['_type'] == 'UMLGeneralization' and isinstance(o.get('source'), dict) and isinstance(o.get('target'), dict):
            padres.setdefault(o['source'].get('$ref'), set()).add(o['target'].get('$ref'))

    def linaje(i):
        # el actor, sus generalizaciones y sus especializaciones; los actores duplicados se reconocen por nombre
        vistos, pila = set(), [i]
        while pila:
            x = pila.pop()
            if x not in vistos:
                vistos.add(x)
                pila.extend(padres.get(x, ()))
                pila.extend(h for h, ps in padres.items() if x in ps)
        return {_clave_nombre(doc.name_of(x)) for x in vistos}

    avisos, sin_paquete = [], []
    for u in casos:
        pks = paquetes.get(_clave_nombre(u.get('name')))
        if not pks:
            sin_paquete.append(u.get('name', '(sin nombre)'))
            continue
        ids = [i for pk in pks for i in clases_de(pk)]
        tag = f'Caso de uso "{u.get("name")}"'
        if not any(kinds.get(i) == 'control' for i in ids):
            avisos.append(f'{tag}: su paquete de analisis no tiene clase control')
        boundaries = [i for i in ids if kinds.get(i) == 'boundary']
        if not boundaries:
            avisos.append(f'{tag}: su paquete de analisis no tiene boundaries')
            continue
        actores_cu = [i for i in vecinos.get(u['_id'], ()) if kinds.get(i) == 'actor']
        claves_cu = set().union(*(linaje(a) for a in actores_cu)) if actores_cu else set()
        atendidos = {}
        for b in boundaries:
            for a in vecinos.get(b, ()):
                if kinds.get(a) == 'actor':
                    atendidos.setdefault(a, []).append(doc.name_of(b))
        claves_atendidas = set().union(*(linaje(a) for a in atendidos)) if atendidos else set()
        for a in actores_cu:
            if not linaje(a) & claves_atendidas:
                avisos.append(f'{tag}: el actor {doc.name_of(a)} participa en el caso de uso pero ninguna boundary de su paquete se asocia con el')
        for a, bs in atendidos.items():
            if not linaje(a) & claves_cu:
                avisos.append(f'{tag}: el actor {doc.name_of(a)} se asocia con {", ".join(sorted(bs))} pero no participa en el caso de uso')
    if sin_paquete:
        avisos.append(f'{len(sin_paquete)} caso(s) de uso sin paquete de analisis del mismo nombre: {sorted(sin_paquete)}')
    return avisos


METODOS_OOSE = ('ninguno', 'control_getset', 'control_entidad')


def _no_accesores(o):
    """Nombres de las operaciones de la clase que no son get/set/is de uno de sus propios atributos (getX, setX, isX con
    X = el nombre del atributo con la primera letra en mayuscula). Solo se mira el nombre, no los parametros."""
    propios = set()
    for a in o.get('attributes') or []:
        n = (a.get('name') or '') if isinstance(a, dict) else ''
        if n:
            propios.add(n[:1].upper() + n[1:])
    res = []
    for op in o.get('operations') or []:
        n = (op.get('name') or '') if isinstance(op, dict) else ''
        m = re.match(r'(?:get|set|is)(.+)$', n)
        if not m or m.group(1) not in propios:
            res.append(n or '(sin nombre)')
    return res


ROBUSTEZ = ('boundary', 'control', 'entity')


def secuencia_de_analisis(doc, dg):
    """True si todas las lifelines del diagrama de secuencia son actores o clases de robustez (boundary, control,
    entity). Una secuencia de diseno (interfaces, fachadas, objetos de negocio...) no sigue las reglas de OOSE."""
    it = interaction_of(doc, dg)
    tipos = []
    for l in it.get('participants', []):
        rol = doc.ids.get(l.get('represent', {}).get('$ref')) if l.get('represent') else None
        t = doc.ids.get(rol['type']['$ref']) if rol and isinstance(rol.get('type'), dict) else None
        tipos.append(t)
    return bool(tipos) and all(t is not None and (t['_type'] == 'UMLActor' or (t['_type'] == 'UMLClass' and doc.kind(t) in ROBUSTEZ))
                               for t in tipos)


def fragmentos_combinados(it):
    """Fragmentos combinados (alt, opt, loop...) de una interaccion, tambien los que cuelgan de un operando. StarUML
    los guarda todos en fragments de la interaccion; el anidamiento solo se ve en el dibujo."""
    out, pila = [], list(reversed(it.get('fragments') or []))
    while pila:
        f = pila.pop()
        if not isinstance(f, dict):
            continue
        if 'CombinedFragment' in (f.get('_type') or ''):
            out.append(f)
        for o in reversed(f.get('operands') or []):
            if isinstance(o, dict):
                pila.extend(reversed(o.get('fragments') or []))
    return out


def _navegable(extremo):
    """Si el extremo de una asociacion lleva flecha (navigable explicito)."""
    return isinstance(extremo, dict) and extremo.get('navigable') in (True, 'navigable')


def reglas_oose(doc, metodos='ninguno'):
    """Reglas de robustez. metodos: 'ninguno' (default): ninguna clase de analisis (boundary, control, entity) ni actor
    lleva metodos; 'control_getset': el control puede tener metodos, cada entity solo get/set/is de sus propios
    atributos y las boundary y los actores ninguno; 'control_entidad': el control y las entity pueden tener metodos
    (p. ej. los de persistencia que el control le pide a cada entity: guardarX, consultarX, actualizarX), sin exigir
    que sean get/set, y las boundary y los actores ninguno."""
    if metodos not in METODOS_OOSE:
        raise MdjError(f'metodos debe ser uno de {list(METODOS_OOSE)}, no {metodos!r}')
    prob, avisos = [], []
    kinds = {}
    for o in doc.ids.values():
        if o and o['_type'] in ('UMLClass', 'UMLActor'):
            kinds[o['_id']] = doc.kind(o)
    # las reglas de clases son del analisis: las de una carpeta de diseno (Diseño) no las siguen aunque lleven un
    # estereotipo de robustez (las pantallas de diseno con el icono de boundary si llevan metodos)
    clases_analisis = {i: k for i, k in kinds.items() if not en_diseno(doc, i)}
    # atributos y metodos: la regla es de las clases de analisis; las de diseno (sin estereotipo de robustez, p. ej.
    # las que dibuja staruml_programa_a_diagrama desde un programa) si llevan metodos
    for i, k in clases_analisis.items():
        o = doc.ids[i]
        nombre = o.get('name', '(sin nombre)')
        if o.get('operations') and k in ('boundary', 'control', 'entity', 'actor'):
            if metodos == 'ninguno':
                prob.append(f'{nombre} ({k}) tiene metodos; en analisis no se ponen metodos')
            elif k in ('boundary', 'actor'):
                quienes = ('solo el control lleva metodos y las entity get/set de sus atributos'
                           if metodos == 'control_getset' else 'solo el control y las entity llevan metodos')
                prob.append(f'{nombre} ({k}) tiene metodos; {quienes}')
            elif k == 'entity' and metodos == 'control_getset':
                otros = _no_accesores(o)
                if otros:
                    prob.append(f'{nombre} (entity) tiene metodos que no son get/set/is de sus propios atributos: '
                                f'{otros}')
        if k in ('boundary', 'control') and o.get('attributes'):
            prob.append(f'{o.get("name", "(sin nombre)")} ({k}) tiene atributos; boundary y control van sin atributos')
    # un control por paquete
    por_pk = {}
    for i, k in clases_analisis.items():
        if k == 'control':
            por_pk.setdefault(doc.parent.get(i), []).append(doc.ids[i].get('name', '(sin nombre)'))
    for pk, cs in por_pk.items():
        if len(cs) > 1:
            prob.append(f'El paquete {doc.name_of(pk)} tiene {len(cs)} controles: {cs}')
    # asociaciones
    pares = set()
    for o in doc.ids.values():
        if o and o['_type'] == 'UMLAssociation':
            a, b = o['end1']['reference']['$ref'], o['end2']['reference']['$ref']
            ka, kb = clases_analisis.get(a), clases_analisis.get(b)
            pares.add(frozenset((a, b)))
            par = {ka, kb}
            nm = f'{doc.name_of(a)} -- {doc.name_of(b)}'
            if par == {'boundary', 'entity'}:
                prob.append(f'Asociacion boundary--entity: {nm}')
            elif ka == kb == 'boundary':
                prob.append(f'Asociacion boundary--boundary: {nm}')
            elif par == {'control', 'actor'}:
                prob.append(f'Asociacion control--actor: {nm} (debe pasar por una boundary)')
            elif par == {'entity', 'actor'}:
                prob.append(f'Asociacion entity--actor: {nm}')
            # flecha en los dos extremos: la navegacion de robustez va en un solo sentido; el control abre pantallas
            # y les regresa datos sin necesitar la flecha de regreso (en las secuencias eso no se marca)
            if par & {'boundary', 'control'} and _navegable(o['end1']) and _navegable(o['end2']):
                avisos.append(f'Asociacion con flecha en los dos sentidos: {nm}; en robustez la flecha va solo en el '
                              'sentido en que se navega (actor -> boundary -> control -> entity). Que el control '
                              'muestre una pantalla o le regrese datos no necesita la flecha de regreso')
    avisos.extend(_consistencia_casos_de_uso(doc, clases_analisis))
    # estereotipos como texto (StarUML dibuja una caja tachada) y una sola notacion (iconos) para robustez
    for o in doc.ids.values():
        if o and o['_type'] == 'UMLClass' and isinstance(o.get('stereotype'), str) and o['stereotype'] in ('boundary', 'control', 'entity'):
            prob.append(f'{o.get("name", "(sin nombre)")}: el estereotipo {o["stereotype"]} esta como texto; debe ser referencia al perfil')
    cajas_tipos = ('UMLClassView', 'UMLActorView', 'UMLInterfaceView', 'UMLNoteView', 'UMLUseCaseView')
    for dg in doc.diagrams():
        if dg['_type'] not in ('UMLClassDiagram', 'UMLUseCaseDiagram'):
            continue
        cajas = []
        de_diseno = any(v['_type'] == 'UMLClassView' and isinstance(v.get('model'), dict)
                        and kinds.get(v['model'].get('$ref')) not in ROBUSTEZ for v in dg.get('ownedViews', []))
        for v in dg.get('ownedViews', []):
            m = v.get('model')
            if v['_type'] == 'UMLClassView' and isinstance(m, dict) and kinds.get(m.get('$ref')) in ROBUSTEZ \
                    and not de_diseno and v.get('stereotypeDisplay', 'label') != 'icon':
                avisos.append(f'{dg.get("name")}: {doc.name_of(m["$ref"])} no usa la notacion de iconos')
            if v['_type'] in cajas_tipos and v.get('visible', True) is not False and all(isinstance(v.get(k), (int, float)) for k in ('left', 'top', 'width', 'height')):
                cajas.append((doc.name_of(m['$ref']) if isinstance(m, dict) else 'nota', v['left'], v['top'], v['left'] + v['width'], v['top'] + v['height']))
        for i, x in enumerate(cajas):
            for y in cajas[i + 1:]:
                if x[1] < y[3] and y[1] < x[3] and x[2] < y[4] and y[2] < x[4]:
                    avisos.append(f'{dg.get("name")}: cajas encimadas {x[0]} / {y[0]}')
    # secuencias
    fragmentos_vistos = set()
    for dg in doc.diagrams():
        if dg['_type'] != 'UMLSequenceDiagram' or not dg.get('ownedViews'):
            continue
        try:
            it = interaction_of(doc, dg)
        except MdjError:
            continue
        msgs = it.get('messages', [])
        if not msgs:
            continue
        tipo_ll = {}
        for l in it.get('participants', []):
            role = doc.ids.get(l.get('represent', {}).get('$ref')) if l.get('represent') else None
            t = role.get('type', {}).get('$ref') if role and isinstance(role.get('type'), dict) else None
            tipo_ll[l['_id']] = t
        analisis = secuencia_de_analisis(doc, dg)
        # en analisis cada secuencia es un solo camino: el flujo basico es el camino feliz y cada flujo alterno va en
        # su diagrama desde donde se desvia; alt, opt, break... reparten caminos en un diagrama. El loop si se usa
        for f in (fragmentos_combinados(it) if analisis and it['_id'] not in fragmentos_vistos else []):
            if f.get('interactionOperator') != 'loop':
                guardas = [o.get('guard') for o in f.get('operands') or [] if isinstance(o, dict) and o.get('guard')]
                prob.append(f'{dg.get("name")}: fragmento {f.get("interactionOperator") or "(sin operador)"} '
                            f'"{f.get("name") or ""}"' + (f' [{"] [".join(guardas)}]' if guardas else '') +
                            '; una secuencia de analisis muestra un solo camino (el flujo basico es el camino feliz y '
                            'cada flujo alterno va en su propio diagrama, desde el paso donde se desvia): solo se usa '
                            'loop. Lo que cambia segun una condicion se explica con una nota')
        fragmentos_vistos.add(it['_id'])
        for n, m in enumerate(msgs if analisis else [], 1):
            s, t = tipo_ll.get(m['source']['$ref']), tipo_ll.get(m['target']['$ref'])
            ks, kt = kinds.get(s, '?'), kinds.get(t, '?')
            rep = m.get('messageSort') == 'reply'
            tag = f'{dg.get("name")} #{n} {m.get("name")} ({ks}->{kt})'
            if m['source']['$ref'] == m['target']['$ref']:  # auto-mensaje: procesamiento interno de un objeto
                if ks == 'actor':
                    prob.append(f'Auto-mensaje en un actor (queda fuera del sistema): {tag}')
                elif ks == 'boundary':
                    avisos.append(f'Auto-mensaje en una boundary; la logica va en el control: {tag}')
                elif rep:
                    prob.append(f'Reply de una lifeline a si misma: {tag}')
                continue
            ok = {('actor', 'boundary'), ('boundary', 'control'), ('control', 'entity'), ('entity', 'control'),
                  ('control', 'boundary'), ('boundary', 'actor'), ('entity', 'entity')}
            if (ks, kt) not in ok:
                prob.append(f'Mensaje no valido en OOSE: {tag}')
            if rep and ks == 'boundary' and kt == 'actor':
                prob.append(f'Reply de boundary a actor: {tag}')
            if (ks, kt) == ('entity', 'entity') and frozenset((s, t)) not in pares:
                prob.append(f'Mensaje entity->entity sin asociacion en el modelo: {tag}')
            if not rep and ks == 'control' and kt == 'entity' and re.match(r'(consultar|buscar|obtener)', m.get('name') or '', re.I):
                sig = msgs[n] if n < len(msgs) else None
                if not (sig and sig.get('messageSort') == 'reply'):
                    avisos.append(f'Consulta sin reply inmediato: {tag}')
        # estructura de las vistas de mensaje y activaciones
        acts = {}
        for v in dg['ownedViews']:
            if v['_type'] == 'UMLSeqMessageView':
                tipos = [s['_type'] for s in v.get('subViews', [])]
                if tipos.count('EdgeLabelView') != 3 or tipos.count('UMLActivationView') != 1:
                    prob.append(f'{dg.get("name")}: vista de mensaje incompleta {v["_id"]} ({tipos.count("EdgeLabelView")} etiquetas)')
                act = [s for s in v.get('subViews', []) if s['_type'] == 'UMLActivationView']
                m = doc.ids.get(v['model']['$ref'])
                if act and m and act[0].get('visible', True) is not False:
                    acts.setdefault(m['target']['$ref'], []).append((act[0]['top'], act[0]['top'] + act[0]['height']))
        # quien empieza la interaccion (el control de una secuencia de diseno, como en el actor del analisis) llama
        # sin activacion mientras nadie le haya hecho una llamada: StarUML solo pone activaciones a quien las recibe
        inicia, llamados = set(), set()
        for m in msgs:
            if m.get('messageSort') != 'reply':
                if m['source']['$ref'] not in llamados:
                    inicia.add(m['_id'])
                if m['target']['$ref'] != m['source']['$ref']:  # un auto-mensaje no le da una llamada que atender
                    llamados.add(m['target']['$ref'])
        fuera = 0
        for v in dg['ownedViews']:
            if v['_type'] != 'UMLSeqMessageView':
                continue
            m = doc.ids.get(v['model']['$ref'])
            if not m or m.get('messageSort') == 'reply' or m['_id'] in inicia:
                continue
            src = m['source']['$ref']
            if kinds.get(tipo_ll.get(src)) == 'actor':
                continue
            y = float(v['points'].split(';')[0].split(':')[1])
            if not any(a - 1 <= y <= b + 1 for a, b in acts.get(src, [])):
                fuera += 1
        if fuera:
            avisos.append(f'{dg.get("name")}: {fuera} llamadas salen de una lifeline sin activacion')
    return {'problemas': prob, 'avisos': avisos}


# ---------------------------------------------------------------------------
# Diagramas de estados y de actividades
# ---------------------------------------------------------------------------

COMPORTAMIENTOS = ('UMLStateMachine', 'UMLActivity')
_NO_BAJAR = COMPORTAMIENTOS + ('UMLOpaqueBehavior', 'UMLInteraction', 'UMLCollaboration')
NODOS_ACTIVIDAD = {'UMLInitialNode': 'inicial', 'UMLActivityFinalNode': 'final', 'UMLFlowFinalNode': 'fin_de_flujo',
                   'UMLDecisionNode': 'decision', 'UMLMergeNode': 'fusion', 'UMLForkNode': 'bifurcacion',
                   'UMLJoinNode': 'union', 'UMLAction': 'accion', 'UMLObjectNode': 'objeto',
                   'UMLCentralBufferNode': 'objeto', 'UMLDataStoreNode': 'objeto'}
PINES = ('UMLPin', 'UMLInputPin', 'UMLOutputPin', 'UMLValuePin', 'UMLActionInputPin', 'UMLExpansionNode')


def _internos(raiz):
    """Elementos que cuelgan de un comportamiento sin entrar en otros comportamientos anidados (p. ej. la actividad
    'do' de un estado) ni en sus diagramas."""
    pila = [v for k, v in raiz.items() if k not in ('_parent', 'ownedViews')][::-1]
    while pila:  # en profundidad y en el orden del archivo
        o = pila.pop()
        if isinstance(o, list):
            pila.extend(o[::-1])
        elif isinstance(o, dict):
            if '_id' in o:
                if o['_type'] in _NO_BAJAR or o['_type'].endswith('Diagram'):
                    continue
                yield o
            pila.extend([v for k, v in o.items() if k != '_parent'][::-1])


def _dueno_comportamiento(doc, dg):
    i = dg['_id']
    while i in doc.parent:
        i = doc.parent[i]
        if doc.ids[i]['_type'] in COMPORTAMIENTOS:
            return doc.ids[i]
    raise MdjError(f'El diagrama {dg.get("name")} no pertenece a una maquina de estados ni a una actividad')


def _etiqueta(o):
    if o.get('name'):
        return o['name']
    if o['_type'] == 'UMLPseudostate':
        return f'({o.get("kind", "initial")})'
    if o['_type'] == 'UMLFinalState':
        return '(final)'
    return f'({NODOS_ACTIVIDAD.get(o["_type"], o["_type"])})'


def _nombres(lista):
    return [x.get('name') or x.get('body') or x['_type'] for x in (lista or []) if isinstance(x, dict)]


def _maquina(doc, sm):
    vert, trans, regiones = {}, [], {}
    for o in _internos(sm):
        if o['_type'] in ('UMLPseudostate', 'UMLState', 'UMLFinalState', 'UMLConnectionPointReference'):
            vert[o['_id']] = o
            regiones.setdefault(doc.parent.get(o['_id']), []).append(o['_id'])
        elif o['_type'] == 'UMLTransition':
            trans.append(o)

    def ancestros(i):  # estados compuestos que contienen al vertice, del mas cercano al mas lejano
        out, j = [], doc.parent.get(i)
        while j and j != sm['_id']:
            if j in vert:
                out.append(j)
            j = doc.parent.get(j)
        return out
    return vert, trans, regiones, ancestros


def _actividad(doc, act):
    nodos, flujos, particion = {}, [], {}
    duenio_pin = {}
    for o in _internos(act):
        if o['_type'] in NODOS_ACTIVIDAD or (o['_type'].endswith(('Action', 'Node')) and o['_type'] not in PINES):
            nodos[o['_id']] = o
        elif o['_type'] in PINES:
            duenio_pin[o['_id']] = doc.parent.get(o['_id'])
        elif o['_type'] in ('UMLControlFlow', 'UMLObjectFlow'):
            flujos.append(o)
    for o in _internos(act):
        if o['_type'] == 'UMLActivityPartition':
            for r in o.get('nodes', []) or []:
                if isinstance(r, dict) and r.get('$ref') in nodos:
                    particion[r['$ref']] = o.get('name')
    for i in nodos:  # nodos guardados dentro de la particion
        j = doc.parent.get(i)
        while j and j != act['_id'] and i not in particion:
            if doc.ids[j]['_type'] == 'UMLActivityPartition':
                particion[i] = doc.ids[j].get('name')
            j = doc.parent.get(j)

    def extremo(f, k):
        r = (f.get(k) or {}).get('$ref')
        return duenio_pin.get(r, r)
    return nodos, flujos, particion, extremo


def comportamiento(doc, diagrama):
    """Estados y transiciones de un diagrama de estados, o nodos y flujos de un diagrama de actividades (de la
    maquina de estados o actividad a la que pertenece el diagrama)."""
    dg = doc.diagram(diagrama)
    b = _dueno_comportamiento(doc, dg)
    en_diagrama = {v.get('model', {}).get('$ref') for v in _ids_y_refs_vistas(dg)}
    if b['_type'] == 'UMLStateMachine':
        vert, trans, _, ancestros = _maquina(doc, b)
        estados = []
        for i, v in vert.items():
            e = {'id': i, 'nombre': _etiqueta(v), 'tipo': {'UMLState': 'estado', 'UMLFinalState': 'final'}.get(v['_type'], v.get('kind', 'initial')),
                 'dentro_de': _etiqueta(vert[ancestros(i)[0]]) if ancestros(i) else None, 'en_diagrama': i in en_diagrama}
            for k, nom in (('entryActivities', 'entrada'), ('doActivities', 'hacer'), ('exitActivities', 'salida')):
                if v.get(k):
                    e[nom] = _nombres(v[k])
            estados.append(e)
        transiciones = [{'id': t['_id'], 'de': _etiqueta(vert[t['source']['$ref']]) if t.get('source', {}).get('$ref') in vert else None,
                         'a': _etiqueta(vert[t['target']['$ref']]) if t.get('target', {}).get('$ref') in vert else None,
                         'disparadores': _nombres(t.get('triggers')), 'guarda': t.get('guard') or '',
                         'efectos': _nombres(t.get('effects'))} for t in trans]
        return {'diagrama': dg.get('name'), 'tipo': 'maquina_de_estados', 'nombre': b.get('name'), 'estados': estados,
                'transiciones': transiciones}
    nodos, flujos, particion, extremo = _actividad(doc, b)
    return {'diagrama': dg.get('name'), 'tipo': 'actividad', 'nombre': b.get('name'),
            'nodos': [{'id': i, 'nombre': _etiqueta(n), 'tipo': NODOS_ACTIVIDAD.get(n['_type'], n['_type']),
                       **({'particion': particion[i]} if i in particion else {}), 'en_diagrama': i in en_diagrama}
                      for i, n in nodos.items()],
            'flujos': [{'id': f['_id'], 'de': _etiqueta(nodos[extremo(f, 'source')]) if extremo(f, 'source') in nodos else None,
                        'a': _etiqueta(nodos[extremo(f, 'target')]) if extremo(f, 'target') in nodos else None,
                        'guarda': f.get('guard') or '', 'tipo': 'objeto' if f['_type'] == 'UMLObjectFlow' else 'control'}
                       for f in flujos],
            'particiones': sorted({p for p in particion.values() if p})}


def _ids_y_refs_vistas(dg):
    pila = list(dg.get('ownedViews', []))
    while pila:
        v = pila.pop()
        yield v
        pila.extend(v.get('subViews', []) or [])


def _alcanzables(inicios, siguientes):
    vistos, pila = set(), list(inicios)
    while pila:
        x = pila.pop()
        if x not in vistos:
            vistos.add(x)
            pila.extend(siguientes(x))
    return vistos


def _reglas_estados(doc, sm, prob, avisos):
    vert, trans, regiones, ancestros = _maquina(doc, sm)
    tag = f'Maquina de estados "{sm.get("name")}"'
    sal, ent = {}, {}
    for t in trans:
        s, d = t.get('source', {}).get('$ref'), t.get('target', {}).get('$ref')
        sal.setdefault(s, []).append(t)
        ent.setdefault(d, []).append(t)
    inicial = lambda i: vert[i]['_type'] == 'UMLPseudostate' and vert[i].get('kind', 'initial') == 'initial'
    iniciales_de = {r: [i for i in ids if inicial(i)] for r, ids in regiones.items()}
    # la region pertenece a un estado compuesto o a la maquina (los vertices pueden colgar directo de ella)
    dueno_de = {r: (r if r == sm['_id'] or r in vert else doc.parent.get(r)) for r in regiones}
    for r, ini in iniciales_de.items():
        compuesto = dueno_de[r] in vert
        donde = f'la region de {_etiqueta(vert[dueno_de[r]])}' if compuesto else 'la region principal'
        if len(ini) > 1:
            prob.append(f'{tag}: {donde} tiene {len(ini)} estados iniciales')
        elif not ini and not compuesto:
            avisos.append(f'{tag}: {donde} no tiene estado inicial')
    for i, v in vert.items():
        n, sa, en = _etiqueta(v), sal.get(i, []), ent.get(i, [])
        kind = v.get('kind', 'initial') if v['_type'] == 'UMLPseudostate' else None
        if kind == 'initial':
            if en:
                prob.append(f'{tag}: el estado inicial recibe transiciones')
            if len(sa) != 1:
                prob.append(f'{tag}: el estado inicial debe tener exactamente una transicion de salida (tiene {len(sa)})')
            elif sa[0].get('triggers'):
                avisos.append(f'{tag}: la transicion que sale del estado inicial no deberia tener disparador')
        elif v['_type'] == 'UMLFinalState' or kind == 'terminate':
            if sa:
                prob.append(f'{tag}: {n} es final y tiene transiciones de salida')
        elif kind in ('choice', 'junction'):
            if len(sa) < 2:
                avisos.append(f'{tag}: el punto de decision {n} tiene {len(sa)} salida(s); se esperan al menos 2')
            if sum(1 for t in sa if not t.get('guard')) > 1:
                avisos.append(f'{tag}: el punto de decision {n} tiene varias salidas sin guarda')
        elif kind == 'fork' and (len(en) != 1 or len(sa) < 2):
            avisos.append(f'{tag}: la bifurcacion {n} debe tener 1 entrada y 2 o mas salidas')
        elif kind == 'join' and (len(en) < 2 or len(sa) != 1):
            avisos.append(f'{tag}: la union {n} debe tener 2 o mas entradas y 1 salida')
        elif v['_type'] == 'UMLState':
            if not sa and not any(sal.get(a) for a in ancestros(i)):
                avisos.append(f'{tag}: el estado {n} no tiene transiciones de salida ni es final')
            vistos = {}
            for t in sa:
                clave = (tuple(sorted(_nombres(t.get('triggers')))), (t.get('guard') or '').strip())
                vistos[clave] = vistos.get(clave, 0) + 1
            for (disp, guarda), c in vistos.items():
                if c > 1:
                    avisos.append(f'{tag}: {n} tiene {c} transiciones con el mismo disparador {list(disp) or "(ninguno)"}'
                                  f'{" y la misma guarda" if guarda else " y sin guarda"}: no se sabe cual se toma')
    raiz = [i for r, ini in iniciales_de.items() for i in ini if dueno_de[r] not in vert]
    if raiz:
        def siguientes(i):
            out = [t['target']['$ref'] for x in [i] + ancestros(i) for t in sal.get(x, []) if t.get('target')]
            out += [j for r, ini in iniciales_de.items() if dueno_de[r] == i for j in ini]  # entrar al compuesto
            return out + ancestros(i)
        vistos = _alcanzables(raiz, siguientes)
        for i, v in vert.items():
            if v['_type'] in ('UMLState', 'UMLFinalState') and i not in vistos:
                avisos.append(f'{tag}: no se puede llegar a {_etiqueta(v)} desde el estado inicial')


def _reglas_actividad(doc, act, prob, avisos):
    nodos, flujos, _, extremo = _actividad(doc, act)
    tag = f'Actividad "{act.get("name")}"'
    sal, ent = {}, {}
    for f in flujos:
        sal.setdefault(extremo(f, 'source'), []).append(f)
        ent.setdefault(extremo(f, 'target'), []).append(f)
    tipo = {i: NODOS_ACTIVIDAD.get(n['_type'], 'accion' if n['_type'].endswith('Action') else 'objeto') for i, n in nodos.items()}
    iniciales = [i for i, t in tipo.items() if t == 'inicial']
    if not nodos:
        return
    if not iniciales:
        avisos.append(f'{tag}: no tiene nodo inicial')
    elif len(iniciales) > 1:
        avisos.append(f'{tag}: tiene {len(iniciales)} nodos iniciales')
    for i, n in nodos.items():
        nm, t, sa, en = _etiqueta(n), tipo[i], sal.get(i, []), ent.get(i, [])
        if t == 'inicial':
            if en:
                prob.append(f'{tag}: el nodo inicial recibe flujos')
            if not sa:
                prob.append(f'{tag}: el nodo inicial no tiene flujo de salida')
        elif t in ('final', 'fin_de_flujo'):
            if sa:
                prob.append(f'{tag}: el nodo final {nm} tiene flujos de salida')
        elif t == 'decision':
            if len(en) != 1 or len(sa) < 2:
                avisos.append(f'{tag}: la decision {nm} debe tener 1 entrada y 2 o mas salidas (tiene {len(en)} y {len(sa)})')
            guardas = [(f.get('guard') or '').strip() for f in sa]
            if guardas.count('') > 1:
                avisos.append(f'{tag}: la decision {nm} tiene varias salidas sin guarda')
            if len({g for g in guardas if g}) < len([g for g in guardas if g]):
                avisos.append(f'{tag}: la decision {nm} repite guardas')
        elif t == 'fusion' and (len(en) < 2 or len(sa) != 1):
            avisos.append(f'{tag}: la fusion {nm} debe tener 2 o mas entradas y 1 salida')
        elif t == 'bifurcacion' and (len(en) != 1 or len(sa) < 2):
            avisos.append(f'{tag}: la bifurcacion {nm} debe tener 1 entrada y 2 o mas salidas')
        elif t == 'union' and (len(en) < 2 or len(sa) != 1):
            avisos.append(f'{tag}: la union {nm} debe tener 2 o mas entradas y 1 salida')
        elif t == 'accion':
            if not n.get('name'):
                avisos.append(f'{tag}: hay una accion sin nombre')
            if len(en) > 1:
                avisos.append(f'{tag}: {nm} recibe {len(en)} flujos (union implicita: espera a todos); usa un nodo de fusion')
            if len(sa) > 1:
                avisos.append(f'{tag}: {nm} tiene {len(sa)} flujos de salida (bifurcacion implicita); usa un nodo de decision o de bifurcacion')
            if not sa:
                avisos.append(f'{tag}: {nm} no lleva a ningun otro nodo ni a un nodo final')
    if iniciales:
        vistos = _alcanzables(iniciales, lambda i: [extremo(f, 'target') for f in sal.get(i, [])])
        for i, n in nodos.items():
            if i not in vistos and tipo[i] != 'inicial':
                avisos.append(f'{tag}: no se puede llegar a {_etiqueta(n)} desde el nodo inicial')


def reglas_comportamiento(doc):
    """Reglas de los diagramas de estados y de actividades, y cajas encimadas en ellos."""
    prob, avisos = [], []
    for o in list(doc.ids.values()):
        if o and o['_type'] == 'UMLStateMachine':
            _reglas_estados(doc, o, prob, avisos)
        elif o and o['_type'] == 'UMLActivity':
            _reglas_actividad(doc, o, prob, avisos)
    for dg in doc.diagrams():
        if dg['_type'] not in ('UMLStatechartDiagram', 'UMLActivityDiagram'):
            continue
        cajas = []
        for v in dg.get('ownedViews', []):
            if 'points' in v or v['_type'] in ('UMLSwimlaneView', 'UMLFrameView') or v.get('visible', True) is False \
                    or not all(isinstance(v.get(k), (int, float)) for k in ('left', 'top', 'width', 'height')):
                continue
            m = v.get('model')
            nombre = _etiqueta(doc.ids[m['$ref']]) if isinstance(m, dict) and m.get('$ref') in doc.ids else 'nota'
            cajas.append((nombre, v['left'], v['top'], v['left'] + v['width'], v['top'] + v['height']))
        for i, x in enumerate(cajas):
            for y in cajas[i + 1:]:
                dentro = (x[1] <= y[1] and x[2] <= y[2] and y[3] <= x[3] and y[4] <= x[4]) or \
                         (y[1] <= x[1] and y[2] <= x[2] and x[3] <= y[3] and x[4] <= y[4])  # subestado dentro del compuesto
                if not dentro and x[1] < y[3] and y[1] < x[3] and x[2] < y[4] and y[2] < x[4]:
                    avisos.append(f'{dg.get("name")}: cajas encimadas {x[0]} / {y[0]}')
    return {'problemas': prob, 'avisos': avisos}


def emparejar(doc_a, doc_b):
    """{id en b: id en a} de los elementos que son el mismo. Por id si existe en los dos; si no (dos archivos hechos
    por separado, p. ej. un modelo rehecho con el MCP), por su lugar en el arbol: mismo campo del contenedor ya
    emparejado, mismo tipo y nombre, y entre iguales, en orden."""
    par = {}

    def es_ref(v):
        return isinstance(v, dict) and set(v) == {'$ref'}

    def walk(a, b):
        if isinstance(a, dict) and isinstance(b, dict):
            if isinstance(a.get('_id'), str) and isinstance(b.get('_id'), str):
                par[b['_id']] = a['_id']
            for k, vb in b.items():
                va = a.get(k)
                if k == '_parent' or es_ref(vb) or va is None:
                    continue
                if isinstance(vb, list) and isinstance(va, list):
                    usados = set()
                    for x in vb:
                        if not isinstance(x, dict):
                            continue
                        clave = (x.get('_type'), x.get('name'))
                        y = next((y for j, y in enumerate(va) if j not in usados and isinstance(y, dict)
                                  and y.get('_id') == x.get('_id')), None) or \
                            next((y for j, y in enumerate(va) if j not in usados and isinstance(y, dict)
                                  and (y.get('_type'), y.get('name')) == clave), None)
                        if y is not None:
                            usados.add(next(j for j, z in enumerate(va) if z is y))
                            walk(y, x)
                elif isinstance(vb, dict) and isinstance(va, dict):
                    walk(va, vb)
    walk(doc_a.d, doc_b.d)
    return par


_CAMPOS_DIFF = ('name', 'documentation', 'multiplicity', 'navigable', 'aggregation', 'stereotype', 'messageSort', 'type',
                'visibility', 'isStatic', 'isAbstract', 'isReadOnly', 'direction', 'defaultValue', 'signature',
                'arguments', 'assignmentTarget', 'interactionOperator', 'guard', 'reference', 'source', 'target',
                'raisedExceptions', 'represent')


def diff(doc_a, doc_b):
    """Diferencias de modelo de a a b. Los elementos se emparejan por id o, en dos archivos hechos por separado, por
    su lugar en el arbol (emparejar): asi tambien se comparan un modelo y su reconstruccion."""
    A, B = doc_a.ids, doc_b.ids
    par = emparejar(doc_a, doc_b)
    de_a = {v: k for k, v in par.items()}
    isview = lambda t: t.endswith('View') or t in ('EdgeLabelView', 'LabelView')
    gone = [i for i, o in A.items() if o and i not in de_a and not isview(o['_type'])]
    new = [i for i, o in B.items() if o and i not in par and not isview(o['_type'])]
    cuenta = lambda ids, lst: {t: sum(1 for i in lst if ids[i]['_type'] == t) for t in {ids[i]['_type'] for i in lst}}
    out = {'emparejados_por_lugar': sum(1 for b, a in par.items() if a != b and not isview(B[b]['_type'])),
           'quitados': cuenta(A, gone), 'agregados': cuenta(B, new), 'detalle_quitados': [], 'detalle_agregados': [],
           'cambios': [], 'diagramas': []}
    for lst, ids, doc, key in ((gone, A, doc_a, 'detalle_quitados'), (new, B, doc_b, 'detalle_agregados')):
        for i in lst:
            o = ids[i]; t = o['_type']
            if t in ('UMLClass', 'UMLActor', 'UMLUseCase', 'UMLNote', 'UMLPackage', 'UMLInterface', 'UMLModel',
                     'UMLSubsystem', 'UMLOperation', 'UMLInteraction', 'UMLCollaboration') or 'Diagram' in t:
                out[key].append(f"{t} {ruta_de(doc, i)}")
            elif t == 'UMLAssociation':
                out[key].append(f"Asociacion {doc.name_of(o['end1']['reference']['$ref'])} -- {doc.name_of(o['end2']['reference']['$ref'])}")
            elif t == 'UMLAttribute' and ids.get(doc.parent.get(i), {}) and ids[doc.parent[i]]['_type'] in ('UMLClass', 'UMLInterface', 'UMLSubsystem'):
                out[key].append(f"Atributo {doc.name_of(doc.parent[i])}.{o.get('name')}")
            elif t in ('UMLMessage', 'UMLDependency', 'UMLInterfaceRealization', 'UMLGeneralization'):
                out[key].append(f"{t} {doc.name_of(_ref_de(o.get('source')))} -> {doc.name_of(_ref_de(o.get('target')))}"
                                + (f": {o.get('name')}" if o.get('name') else ''))

    def valor(v, doc, traducir):
        """Para comparar: una referencia vale por el elemento al que apunta (en b, traducido a su par en a)."""
        if isinstance(v, dict) and set(v) == {'$ref'}:
            return ('ref', traducir(v['$ref']))
        if isinstance(v, list):
            return [valor(x, doc, traducir) for x in v]
        return v

    def legible(v, doc):
        if isinstance(v, dict) and set(v) == {'$ref'}:
            return '-> ' + doc.name_of(v['$ref'])
        if isinstance(v, list):
            return '[' + ', '.join(legible(x, doc) for x in v) + ']'
        return repr(v)[:60]
    for ib, ia in par.items():
        a, b = A.get(ia), B.get(ib)
        if not a or not b or isview(a['_type']):
            continue
        for k in _CAMPOS_DIFF:
            if valor(a.get(k), doc_a, lambda r: r) != valor(b.get(k), doc_b, lambda r: par.get(r, ('solo en b', r))):
                donde = ruta_de(doc_a, ia) if a.get('name') or a['_type'] not in ('UMLParameter', 'UMLAssociationEnd') \
                    else f'{ruta_de(doc_a, doc_a.parent.get(ia))} ({a["_type"]})'
                out['cambios'].append(f"{a['_type']} {donde}: {k} {legible(a.get(k), doc_a)} -> {legible(b.get(k), doc_b)}")
    for ia, a in A.items():
        if a and 'Diagram' in a['_type']:
            b = B.get(de_a.get(ia))
            na, nb = len(a.get('ownedViews', [])), len(b.get('ownedViews', [])) if b else None
            if na != nb:
                out['diagramas'].append(f"{ruta_de(doc_a, ia)}: {na} -> {nb} vistas")
    return out


def _ref_de(v):
    return v.get('$ref') if isinstance(v, dict) else None


# ---------------------------------------------------------------------------
# Geometria
# ---------------------------------------------------------------------------

def centro(v):
    return (v['left'] + v['width'] / 2, v['top'] + v['height'] / 2)


def junction(v, p):
    cx, cy = centro(v)
    dx, dy = p[0] - cx, p[1] - cy
    if dx == 0 and dy == 0:
        return (cx, cy)
    hw, hh = v['width'] / 2, v['height'] / 2
    t = min(hw / abs(dx) if dx else 1e9, hh / abs(dy) if dy else 1e9)
    return (cx + dx * t, cy + dy * t)


def ruta(tail_v, head_v, medios=()):
    medios = [tuple(m) for m in medios or ()]
    if not medios and tail_v.get('_id') == head_v.get('_id'):
        # asociacion reflexiva: un lazo por la esquina superior derecha (una recta de largo cero no se veria)
        l, t, w, h = tail_v['left'], tail_v['top'], tail_v['width'], tail_v['height']
        medios = [(l + w * 3 / 4, t - 30), (l + w + 30, t - 30), (l + w + 30, t + h / 4)]
    a = junction(tail_v, medios[0] if medios else centro(head_v))
    b = junction(head_v, medios[-1] if medios else centro(tail_v))
    return ';'.join(f'{round(x)}:{round(y)}' for x, y in [a] + medios + [b])


# ---------------------------------------------------------------------------
# Edicion: vistas de clase, atributos, notas
# ---------------------------------------------------------------------------

def _name_label(v):
    nc = [s for s in v.get('subViews', []) if s['_type'] == 'UMLNameCompartmentView']
    if not nc:
        return None
    nc = nc[0]
    for l in nc.get('subViews', []):
        if l['_id'] == nc.get('nameLabel', {}).get('$ref'):
            return l
    return None


def mover_vista(v, left=None, top=None, width=None, height=None):
    left = v['left'] if left is None else left
    top = v['top'] if top is None else top
    dx, dy = left - v['left'], top - v['top']

    def walk(o, raiz):
        if isinstance(o, dict):
            if not raiz and isinstance(o.get('left'), (int, float)) and o.get('visible') is not False:
                o['left'] = round(o['left'] + dx, 2)
                if isinstance(o.get('top'), (int, float)):
                    o['top'] = round(o['top'] + dy, 2)
            for x in o.get('subViews', []):
                walk(x, False)
    walk(v, True)
    v['left'], v['top'] = left, top
    if width is not None:
        v['width'] = width
        for s in v.get('subViews', []):
            if s['_type'] in ('UMLNameCompartmentView', 'UMLAttributeCompartmentView', 'UMLOperationCompartmentView') \
                    and s.get('visible') is not False:
                s['width'] = width + 1
                for l in s.get('subViews', []):
                    if l.get('visible') is not False and 'text' in l:
                        l['width'] = width - 9
    if height is not None:
        v['height'] = height


ICONO_INTERFAZ = 24  # alto de la bola de una interfaz en notacion de icono
ICONO, NOMBRE_ICONO = 40, 25  # notacion de iconos: alto del icono (boundary, control, entity) y del nombre debajo


def alto_compartimento(n):
    """Alto con que StarUML dibuja un compartimento de atributos u operaciones con n renglones: 5 arriba, 13 por
    renglon con 2 entre uno y otro, y 5 abajo. Vacio mide 10."""
    return 15 * n + 8 if n else 10


def alto_minimo_atributos(n):
    """Alto que necesita la vista de una clase para mostrar n atributos (sin operaciones)."""
    return ICONO + NOMBRE_ICONO + alto_compartimento(n)


def muestra_compartimentos(v):
    """(atributos, operaciones): si StarUML dibuja esos compartimentos en la vista de una clase. Lo decide con
    suppressAttributes y suppressOperations (sin la clave los muestra, salvo en interfaces y actores); el visible
    guardado en cada compartimento lo pone a partir de esos."""
    oculta = v.get('_type') in ('UMLInterfaceView', 'UMLActorView')
    return not v.get('suppressAttributes', oculta), not v.get('suppressOperations', oculta)


def alto_minimo_vista(v, cls):
    """Alto con que StarUML dibuja la vista de una clase en notacion de iconos: el icono, el nombre y los
    compartimentos de atributos y de operaciones que muestra (en la notacion de etiqueta, sin icono, sobra). Con
    menos, StarUML agranda la caja y las lineas y etiquetas que se calcularon con ella quedan en otro lugar."""
    atributos, operaciones = muestra_compartimentos(v)
    return ICONO + NOMBRE_ICONO + (alto_compartimento(len(cls.get('attributes', []))) if atributos else 0) + \
        (alto_compartimento(len(cls.get('operations', []))) if operaciones else 0)


def alto_vista(doc, v, cls):
    """Alto con que StarUML dibuja la vista de una clase en su notacion: con icono, alto_minimo_vista; sin icono, el
    nombre (25, mas un renglon de 15 si muestra el estereotipo arriba: notacion label con estereotipo o interfaz) y
    los compartimentos que muestra."""
    if v.get('stereotypeDisplay') == 'icon':
        if v.get('_type') == 'UMLInterfaceView':
            return ICONO_INTERFAZ + NOMBRE_ICONO  # la bola y el nombre; StarUML no dibuja compartimentos
        return alto_minimo_vista(v, cls)
    atributos, operaciones = muestra_compartimentos(v)
    estereotipo = v.get('stereotypeDisplay', 'label') == 'label' and (
        bool(cls.get('stereotype')) or v.get('_type') == 'UMLInterfaceView')
    return NOMBRE_ICONO + (15 if estereotipo else 0) + \
        (alto_compartimento(len(cls.get('attributes', []))) if atributos else 0) + \
        (alto_compartimento(len(cls.get('operations', []))) if operaciones else 0)


def renglones_vista(doc, v, cls):
    """Textos de los atributos y las operaciones que muestra la vista de una clase (para medir su ancho)."""
    atributos, operaciones = muestra_compartimentos(v)
    firma = v.get('showOperationSignature', True)
    return ([_texto_atributo(doc, a) for a in cls.get('attributes', [])] if atributos else []) + \
        ([_texto_operacion(doc, o, firma) for o in cls.get('operations', [])] if operaciones else [])


def rehacer_atributos_vista(doc, v, cls, conservar_alto=False):
    """Rehace el compartimento de atributos de la vista. El alto se ajusta a los atributos (cuando estos cambian);
    con conservar_alto se deja el que tenga la vista y solo crece si no le caben."""
    acv = [s for s in v.get('subViews', []) if s['_type'] == 'UMLAttributeCompartmentView']
    if not acv:
        return
    acv = acv[0]
    n = len(cls.get('attributes', []))
    if acv.get('visible') is False:
        return
    acv['top'] = v['top'] + 67; acv['left'] = v['left']; acv['height'] = 15 * n + 8
    viejos = {s['model']['$ref']: s for s in acv.get('subViews', []) if isinstance(s.get('model'), dict)}
    subs = []
    for i, a in enumerate(cls.get('attributes', [])):
        s = viejos.get(a['_id']) or {'_type': 'UMLAttributeView', '_id': doc.new_id(), '_parent': ref(acv['_id']),
                                     'model': ref(a['_id']), 'font': 'Arial;13;0', 'parentStyle': True}
        s.update({'left': v['left'] + 5, 'top': v['top'] + 72 + 15 * i, 'width': v['width'] - 9, 'height': 13,
                  'text': _texto_atributo(doc, a), 'horizontalAlignment': 0})
        subs.append(s)
    acv['subViews'] = subs
    minimo = alto_vista(doc, v, cls)
    v['height'] = max(v['height'], minimo) if (conservar_alto or n == 0) else minimo


def rehacer_operaciones_vista(doc, v, cls):
    """Rehace el compartimento de operaciones de la vista con las operaciones de la clase: un renglon por operacion
    (con su firma si la vista la muestra) si se ve, o ninguno si no, como lo guarda StarUML. Las vistas de las
    operaciones que ya tenia se conservan y las de otras clases (las de una vista copiada) se quitan."""
    opc = next((s for s in v.get('subViews', []) if s['_type'] == 'UMLOperationCompartmentView'), None)
    if opc is None:
        return
    atributos, operaciones = muestra_compartimentos(v)
    if not operaciones:
        opc['visible'] = False
        opc.pop('subViews', None)
        return
    opc.pop('visible', None)
    ops = cls.get('operations', [])
    top = v['top'] + ICONO + NOMBRE_ICONO + (alto_compartimento(len(cls.get('attributes', []))) if atributos else 0)
    opc.update({'left': v['left'], 'top': top, 'width': v['width'] + 1, 'height': alto_compartimento(len(ops))})
    viejos = {s['model']['$ref']: s for s in opc.get('subViews', []) if isinstance(s.get('model'), dict)}
    firma = v.get('showOperationSignature', True)
    subs = []
    for i, o in enumerate(ops):
        s = viejos.get(o['_id']) or {'_type': 'UMLOperationView', '_id': doc.new_id(), '_parent': ref(opc['_id']),
                                     'model': ref(o['_id']), 'font': 'Arial;13;0', 'parentStyle': True}
        s.update({'left': v['left'] + 5, 'top': top + 5 + 15 * i, 'width': v['width'] - 9, 'height': 13,
                  'text': _texto_operacion(doc, o, firma), 'horizontalAlignment': 0})
        subs.append(s)
    opc['subViews'] = subs


NOTACIONES = ('icon', 'label', 'decoration', 'none')


def opciones_vista(doc, v, mostrar_atributos=None, mostrar_operaciones=None, firma=None, notacion=None, dentro=None):
    """Cambia como se ve una clase (o interfaz, actor...) en un diagrama, como el menu Format de StarUML: mostrar u
    ocultar atributos y operaciones (suppressAttributes / suppressOperations), la firma de las operaciones
    (showOperationSignature) y la notacion (stereotypeDisplay: icon, label, decoration, none). dentro es la vista
    que la contiene en el dibujo (containerView), sin mover el elemento en el modelo. Rehace los compartimentos y,
    si la caja tenia el alto justo, la ajusta. Devuelve lo que cambio."""
    cls = doc.ids.get((v.get('model') or {}).get('$ref')) or {}
    if notacion is not None and notacion not in NOTACIONES:
        raise MdjError(f'notacion: {", ".join(NOTACIONES)}')
    # si la caja tiene el alto justo (el de StarUML o el que le daba antes el MCP con la formula de iconos) se ajusta;
    # si alguien la agrando, solo crece
    justo = bool(cls) and isinstance(v.get('height'), (int, float)) and any(
        abs(v['height'] - h) < 1 for h in (alto_vista(doc, v, cls), alto_minimo_vista(v, cls)))
    alto_antes = v.get('height')
    cambios = {}
    for clave, valor in (('suppressAttributes', None if mostrar_atributos is None else not mostrar_atributos),
                         ('suppressOperations', None if mostrar_operaciones is None else not mostrar_operaciones),
                         ('showOperationSignature', firma), ('stereotypeDisplay', notacion)):
        if valor is not None and v.get(clave) != valor:
            v[clave] = valor
            cambios[clave] = valor
    atributos, operaciones = muestra_compartimentos(v)
    for s in v.get('subViews', []):
        if s.get('_type') == 'UMLAttributeCompartmentView':
            if atributos:
                s.pop('visible', None)
            else:
                s['visible'] = False
    if any(k in cambios for k in ('suppressAttributes', 'suppressOperations', 'showOperationSignature')) and cls:
        if atributos:
            rehacer_atributos_vista(doc, v, cls, conservar_alto=True)
        rehacer_operaciones_vista(doc, v, cls)
    if cls and isinstance(alto_antes, (int, float)):
        # rehacer los compartimentos pudo cambiarlo: se decide con el alto que tenia
        minimo = alto_vista(doc, v, cls)
        nuevo = minimo if justo else max(alto_antes, minimo)
        if nuevo != alto_antes:
            cambios['height'] = nuevo
        v['height'] = nuevo
    if dentro is not None:
        viejo = doc.ids.get((v.get('containerView') or {}).get('$ref'))
        if viejo:
            viejo['containedViews'] = [r for r in viejo.get('containedViews') or [] if r.get('$ref') != v['_id']]
            if not viejo['containedViews']:
                viejo.pop('containedViews')
        if dentro is False:
            v.pop('containerView', None)
        else:
            v['containerView'] = ref(dentro['_id'])
            cont = dentro.setdefault('containedViews', [])
            if not any(r.get('$ref') == v['_id'] for r in cont):
                cont.append(ref(v['_id']))
        cambios['containerView'] = None if dentro is False else dentro['_id']
    return cambios


def _texto_atributo(doc, a):
    t = a.get('type')
    t = doc.name_of(t['$ref']) if isinstance(t, dict) and t.get('$ref') else (t if isinstance(t, str) else '')
    return VISIBILIDAD.get(a.get('visibility', 'public'), '+') + (a.get('name') or '') + (f': {t}' if t else '')


_VIS = {v: k for k, v in {'public': '+', 'private': '-', 'protected': '#', 'package': '~'}.items()}
_MIEMBRO = re.compile(r'^\s*(?P<vis>[-+#~])?\s*(?P<nombre>[^\s:(\[={}]+)\s*'
                      r'(?:\((?P<params>[^)]*)\))?\s*(?::\s*(?P<tipo>[^\[={}]*?))?\s*'
                      r'(?:\[(?P<mult>[^\]]*)\])?\s*(?:=\s*(?P<defecto>[^{}]*?))?\s*(?P<props>(?:\{[^}]*\}\s*)*)$')
_PROPS = {'static': 'isStatic', 'readonly': 'isReadOnly', 'abstract': 'isAbstract', 'leaf': 'isLeaf',
          'query': 'isQuery', 'derived': 'isDerived'}


def leer_miembro(texto, operacion=False):
    """Un atributo u operacion escrito como en UML: '-nombre: String [0..*] = "x" {static}' o
    '+buscar(estado: String, ids: Long[*]): List<UnidadDTO> {query}'. Devuelve dict con nombre, visibilidad (o None),
    tipo (o None si no se escribio), multiplicidad, defecto, propiedades ({isStatic: True...}) y, en una operacion,
    params [(nombre, tipo, multiplicidad)]."""
    if not operacion and isinstance(texto, str) and texto.strip() and not re.search(r'[:(\[={}]', texto) \
            and texto.strip()[0] not in '+-#~':  # solo el nombre (puede llevar espacios): como antes
        return {'nombre': texto, 'visibilidad': None, 'tipo': None, 'multiplicidad': None, 'defecto': None,
                'propiedades': {}}
    m = _MIEMBRO.match(texto if isinstance(texto, str) else '')
    if not m or (m.group('params') is not None) != operacion:
        que = 'operacion (nombre(param: Tipo): Retorno)' if operacion else 'atributo (nombre: Tipo)'
        raise MdjError(f'No entiendo "{texto}" como {que}')
    props = {}
    for p in re.findall(r'\{([^}]*)\}', m.group('props') or ''):
        for x in p.split(','):
            clave = _PROPS.get(x.strip().replace(' ', '').lower())
            if not clave:
                raise MdjError(f'Propiedad desconocida {{{x.strip()}}} en "{texto}": se aceptan '
                               + ', '.join('{' + k + '}' for k in _PROPS))
            props[clave] = True
    out = {'nombre': m.group('nombre'), 'visibilidad': _VIS.get(m.group('vis')) if m.group('vis') else None,
           'tipo': (m.group('tipo') or '').strip() if m.group('tipo') is not None else None,
           'multiplicidad': (m.group('mult') or '').strip() or None,
           'defecto': (m.group('defecto') or '').strip() or None, 'propiedades': props}
    if operacion:
        params = []
        for x in [x.strip() for x in _partir_params(m.group('params'))]:
            if not x:
                continue
            pm = re.match(r'^(?:(in|out|inout)\s+)?([^\s:\[]+)\s*(?::\s*([^\[]+?))?\s*(?:\[([^\]]*)\])?$', x)
            if not pm:
                raise MdjError(f'No entiendo el parametro "{x}" de "{texto}" (nombre: Tipo)')
            params.append({'nombre': pm.group(2), 'tipo': (pm.group(3) or '').strip(), 'multiplicidad': pm.group(4),
                           'direccion': pm.group(1)})
        out['params'] = params
    return out


def _partir_params(texto):
    """Parte por comas fuera de <...>: 'a: Map<String, Long>, b: int' -> 2."""
    partes, nivel, actual = [], 0, ''
    for c in texto or '':
        if c == ',' and nivel == 0:
            partes.append(actual); actual = ''
            continue
        nivel += (c == '<') - (c == '>')
        actual += c
    return partes + [actual]


def _aplicar_miembro(doc, el, info, tipo_completo=True):
    """Pone en un atributo (o parametro) lo que dice info; lo que no se escribio queda como estaba."""
    if info.get('visibilidad'):
        if info['visibilidad'] == 'public':
            el.pop('visibility', None)
        else:
            el['visibility'] = info['visibilidad']
    if info.get('tipo') is not None:
        el['type'] = tipo_de_texto(doc, info['tipo'])
    for k, campo in (('multiplicidad', 'multiplicity'), ('defecto', 'defaultValue')):
        if info.get(k):
            el[campo] = info[k]
    for k in _PROPS.values():
        if info.get('propiedades', {}).get(k):
            el[k] = True
        elif tipo_completo:
            el.pop(k, None)


def tipo_de_texto(doc, t):
    """Un tipo escrito: referencia a la clase, interfaz o enumeracion del modelo si hay exactamente una con ese
    nombre (como lo deja StarUML al elegirla); si no, el texto."""
    t = (t or '').strip()
    if re.fullmatch(r'[A-Za-z_]\w*', t):
        cands = [o for o in doc.ids.values() if o and o.get('name') == t
                 and o.get('_type') in ('UMLClass', 'UMLInterface', 'UMLEnumeration', 'UMLDataType')]
        if len(cands) == 1:
            return ref(cands[0]['_id'])
    return t


VISIBILIDAD = {'public': '+', 'private': '-', 'protected': '#', 'package': '~'}


def _texto_operacion(doc, o, firma=True):
    """Renglon de una operacion como lo escribe StarUML: visibilidad y nombre y, con firma, sus parametros y lo que
    regresa; sin firma, solo '()'."""
    def tipo(t):
        return doc.name_of(t['$ref']) if isinstance(t, dict) and t.get('$ref') else (t if isinstance(t, str) else '')
    texto = VISIBILIDAD.get(o.get('visibility', 'public'), '+') + (o.get('name') or '')
    if not firma:
        return texto + '()'
    ps = o.get('parameters', [])
    args = ', '.join((p.get('name') or '') + (f': {tipo(p.get("type"))}' if tipo(p.get('type')) else '')
                     for p in ps if p.get('direction') != 'return')
    ret = next((tipo(p.get('type')) for p in ps if p.get('direction') == 'return'), '')
    return f'{texto}({args})' + (f': {ret}' if ret else '')


def set_atributos(doc, cls, textos):
    """Deja exactamente esos atributos. Cada uno es un nombre o 'visibilidad nombre: Tipo [mult] = defecto {props}';
    de uno que ya existe (por nombre) se conserva el id y lo que no se escriba."""
    infos = [leer_miembro(t) for t in textos]
    nombres = [i['nombre'] for i in infos]
    repetidos = sorted({n for n in nombres if nombres.count(n) > 1})
    if repetidos:  # el mismo atributo quedaria dos veces en el archivo, con el mismo _id
        raise MdjError(f'Atributos repetidos: {repetidos}')
    viejos = {a.get('name'): a for a in cls.get('attributes', [])}
    nuevos = []
    for info in infos:
        n = info['nombre']
        a = viejos.get(n) or {'_type': 'UMLAttribute', '_id': doc.new_id(), '_parent': ref(cls['_id']), 'name': n, 'type': ''}
        _aplicar_miembro(doc, a, info, tipo_completo=False)
        nuevos.append(a)
    quitados = [n for n in viejos if n not in nombres]
    cls['attributes'] = nuevos
    ids_quitados = {viejos[n]['_id'] for n in quitados}
    for dg, v in doc.views_of(cls['_id']):
        acv = [s for s in v.get('subViews', []) if s['_type'] == 'UMLAttributeCompartmentView']
        if acv:
            acv[0]['subViews'] = [s for s in acv[0].get('subViews', []) if s.get('model', {}).get('$ref') not in ids_quitados]
        rehacer_atributos_vista(doc, v, cls)
    return quitados


def _firma_clave(info):
    return (info['nombre'], tuple((p['tipo'] or '').replace(' ', '') for p in info['params']))


def _firma_de_operacion(doc, o):
    def tipo(t):
        return doc.name_of(t['$ref']) if isinstance(t, dict) and t.get('$ref') else (t if isinstance(t, str) else '')
    return (o.get('name'), tuple(tipo(p.get('type')).replace(' ', '') for p in o.get('parameters', [])
                                 if p.get('direction') != 'return'))


def set_operaciones(doc, cls, textos, exacto=True):
    """Operaciones de una clase o interfaz desde su texto UML ('+buscar(estado: String): List<UnidadDTO> {static}').
    exacto: quedan solo esas (las demas se quitan); si no, solo se agregan las que falten. Una que ya existe (mismo
    nombre y tipos de parametros, o mismo nombre si es la unica) conserva su id. Rehace el compartimento en todas sus
    vistas. Devuelve (agregadas, quitadas)."""
    infos, lanza = [], []
    for t in textos:
        m = re.search(r'\s+throws\s+([^{}]+?)\s*(?=\{|$)', t) if isinstance(t, str) else None
        lanza.append([x.strip() for x in _partir_params(m.group(1)) if x.strip()] if m else None)
        infos.append(leer_miembro(t[:m.start()] + t[m.end():] if m else t, operacion=True))
    excepciones = []
    for nombres in lanza:
        refs = None
        if nombres is not None:
            refs = []
            for n in nombres:
                r = tipo_de_texto(doc, n)
                if not isinstance(r, dict):  # ruta, Tipo:Nombre, id o un nombre repetido
                    try:
                        r = ref(doc.find(n, types=('UMLClass', 'UMLInterface'))['_id'])
                    except MdjError as e:
                        raise MdjError(f'La excepcion "{n}" (throws): {e}') from None
                refs.append(r)
        excepciones.append(refs)
    claves = [_firma_clave(i) for i in infos]
    rep = sorted({f'{n}({", ".join(t)})' for n, t in claves if claves.count((n, t)) > 1})
    if rep:
        raise MdjError(f'Operaciones repetidas: {rep}')
    viejas = list(cls.get('operations') or [])
    usadas, nuevas, agregadas = set(), [], []
    for info, clave, exc in zip(infos, claves, excepciones):
        mismo = [o for o in viejas if id(o) not in usadas and _firma_de_operacion(doc, o) == clave]
        if not mismo:
            solo = [o for o in viejas if id(o) not in usadas and o.get('name') == info['nombre']]
            mismo = solo if len(solo) == 1 and sum(1 for i in infos if i['nombre'] == info['nombre']) == 1 else []
        o = mismo[0] if mismo else {'_type': 'UMLOperation', '_id': doc.new_id(), '_parent': ref(cls['_id']),
                                    'name': info['nombre']}
        if not mismo:
            agregadas.append(info['nombre'])
        usadas.add(id(o))
        _aplicar_miembro(doc, o, {**info, 'tipo': None, 'multiplicidad': None, 'defecto': None})
        previos = {p.get('name'): p for p in o.get('parameters', []) if p.get('direction') != 'return'}
        params = []
        for pi in info['params']:
            pa = previos.get(pi['nombre']) or {'_type': 'UMLParameter', '_id': doc.new_id(), '_parent': ref(o['_id']),
                                               'name': pi['nombre']}
            pa['type'] = tipo_de_texto(doc, pi['tipo'])
            for campo, v in (('multiplicity', pi['multiplicidad']), ('direction', pi['direccion'])):
                if v:
                    pa[campo] = v
                else:
                    pa.pop(campo, None)
            params.append(pa)
        ret = next((p for p in o.get('parameters', []) if p.get('direction') == 'return'), None)
        if info.get('tipo'):  # tambien ': void', como lo guarda StarUML al escribirlo
            ret = ret or {'_type': 'UMLParameter', '_id': doc.new_id(), '_parent': ref(o['_id']), 'direction': 'return'}
            ret['type'] = tipo_de_texto(doc, info['tipo'])
            if info.get('multiplicidad'):
                ret['multiplicity'] = info['multiplicidad']
            params.append(ret)
        if params:
            o['parameters'] = params
        else:
            o.pop('parameters', None)
        if exc:  # 'throws A, B': las excepciones que lanza (si no se escribe, quedan las que tenia)
            o['raisedExceptions'] = exc
        nuevas.append(o)
    quitadas = [o.get('name') for o in viejas if id(o) not in usadas] if exacto else []
    if not exacto:
        nuevas = [o for o in viejas if id(o) not in usadas] + nuevas
    cls['operations'] = nuevas
    if not nuevas:
        cls.pop('operations', None)
    doc.reindex()
    for _, v in doc.views_of(cls['_id']):
        if any(s.get('_type') == 'UMLOperationCompartmentView' for s in v.get('subViews', [])):
            rehacer_operaciones_vista(doc, v, cls)
            v['height'] = max(v.get('height', 0), alto_minimo_vista(v, cls))
    return agregadas, quitadas


def agregar_atributos(doc, cls, nombres):
    """Agrega los atributos que falten (por nombre) sin tocar ni quitar los que ya tiene la clase."""
    existentes = {a.get('name') for a in cls.get('attributes', [])}
    infos = {}
    for t in nombres:
        i = leer_miembro(t)
        infos.setdefault(i['nombre'], i)
    nuevos = [n for n in infos if n not in existentes]
    for n in nuevos:
        a = {'_type': 'UMLAttribute', '_id': doc.new_id(), '_parent': ref(cls['_id']), 'name': n, 'type': ''}
        _aplicar_miembro(doc, a, infos[n])
        cls.setdefault('attributes', []).append(a)
    if nuevos:
        for _, v in doc.views_of(cls['_id']):
            rehacer_atributos_vista(doc, v, cls)
    return nuevos


ARIAL11 = {**{c: 6.1 for c in 'abcdeghnopqusvxyz'}, **{c: 2.5 for c in 'ijl'}, **{c: 3.1 for c in 'ftr'},
           **{c: 9.2 for c in 'mw'}, **{c: 7.4 for c in 'ABCDEFGHIJKLNOPQRSTUVXYZ'}, 'M': 9.2, 'W': 10.4,
           ' ': 3.1, ',': 3.1, '.': 3.1, ';': 3.1, ':': 3.1, '(': 3.7, ')': 3.7}


def lineas_nota(texto, ancho):
    total = 0
    for parrafo in texto.split('\n'):
        n, actual = 1, 0.0
        for palabra in parrafo.split(' '):
            w = sum(ARIAL11.get(c, 6.1) for c in palabra)
            if actual and actual + 3.1 + w > ancho:
                n += 1; actual = w
            else:
                actual += (3.1 if actual else 0) + w
        total += n
    return total


def nota(doc, dg, texto, x, y, ancho, alto=None, vista=None):
    """Crea o edita una nota. El alto se calcula solo: cada renglon de Arial 11 ocupa 11 px."""
    if alto is None:
        alto = lineas_nota(texto, ancho - 10) * 11 + 15 + random.randint(0, 3)
    if vista:
        nv = [v for v in dg.get('ownedViews', []) if v['_id'] == vista]
        if not nv:
            raise MdjError(f'No hay vista {vista} en {dg.get("name")}')
        nv = nv[0]
        if nv['_type'] != 'UMLNoteView':
            raise MdjError(f'{vista} es {nv["_type"]}, no una nota')
    else:
        nv = {'_type': 'UMLNoteView', '_id': doc.new_id(), '_parent': ref(dg['_id']), 'font': 'Arial;11;0', 'parentStyle': False}
        dg.setdefault('ownedViews', []).append(nv)
    nv.update({'left': x, 'top': y, 'width': ancho, 'height': alto, 'text': texto})
    return nv


def modelo_raiz(doc):
    modelos = [o for o in doc.d.get('ownedElements', []) if isinstance(o, dict) and o.get('_type') == 'UMLModel']
    if not modelos:
        raise MdjError('El proyecto no tiene un UMLModel; indica dentro_de')
    return modelos[0]


def nombre_libre(contenedor, nombre, tipo):
    """Falla si el contenedor ya tiene (en ownedElements) un elemento con ese nombre y del mismo tipo, o de un tipo que
    es subtipo del otro (un paquete y un modelo, por ejemplo): los dos solo se distinguirian por el id y buscarlos
    por nombre daria 'ambiguo'. Una clase y un actor con el mismo nombre si pueden convivir."""
    # un subsistema tambien hace de paquete (se puede poner algo 'dentro_de' el), aunque en el metamodelo sea componente
    paquetes = ('UMLPackage', 'UMLModel', 'UMLSubsystem')
    for o in contenedor.get('ownedElements', []):
        if isinstance(o, dict) and o.get('name') == nombre and (
                es_subtipo(o.get('_type'), tipo) or es_subtipo(tipo, o.get('_type'))
                or (tipo in paquetes and o.get('_type') in paquetes)):
            raise MdjError(f'Ya hay un {o["_type"]} "{nombre}" en {contenedor.get("name") or contenedor["_type"]} '
                           f'(id {o["_id"]}): usa ese o elige otro nombre')


def crear_paquete(doc, nombre, dentro_de=None):
    padre = doc.find(dentro_de, types=('UMLModel', 'UMLPackage', 'UMLSubsystem')) if dentro_de else modelo_raiz(doc)
    nombre_libre(padre, nombre, 'UMLPackage')
    pk = {'_type': 'UMLPackage', '_id': doc.new_id(), '_parent': ref(padre['_id']), 'name': nombre}
    padre.setdefault('ownedElements', []).append(pk)
    doc.reindex()
    return pk


def crear_diagrama(doc, tipo, nombre, dentro_de=None, por_defecto=False):
    """Diagrama de clases, de casos de uso o de secuencia. El de secuencia se crea como lo hace StarUML:
    en un paquete, colaboracion > interaccion > diagrama, con su marco; en una colaboracion que ya existe, una
    interaccion mas en ella (sus roles se comparten); en un clasificador (subsistema, clase, componente), la
    interaccion directamente en el y los roles de las lifelines como atributos suyos."""
    tipos = ('UMLModel', 'UMLPackage', 'UMLSubsystem')
    if tipo == 'secuencia':
        tipos += ('UMLCollaboration', 'UMLClass', 'UMLComponent')
    padre = doc.find(dentro_de, types=tipos) if dentro_de else modelo_raiz(doc)
    if tipo in ('clases', 'casos_de_uso'):
        dg = {'_type': 'UMLClassDiagram' if tipo == 'clases' else 'UMLUseCaseDiagram', '_id': doc.new_id(),
              '_parent': ref(padre['_id']), 'name': nombre}
        padre.setdefault('ownedElements', []).append(dg)
    elif tipo == 'secuencia':
        cid, iid, did, fid, l1, l2 = [doc.new_id() for _ in range(6)]
        marco = {'_type': 'UMLFrameView', '_id': fid, '_parent': ref(did), 'model': ref(did),
                 'subViews': [{'_type': 'LabelView', '_id': l1, '_parent': ref(fid), 'font': 'Arial;13;0',
                               'left': 32.72998046875, 'top': 15, 'width': round(ancho13(nombre), 2), 'height': 13, 'text': nombre},
                              {'_type': 'LabelView', '_id': l2, '_parent': ref(fid), 'font': 'Arial;13;1',
                               'left': 13, 'top': 15, 'width': 14.72, 'height': 13, 'text': 'sd'}],
                 'font': 'Arial;13;0', 'left': 8, 'top': 10, 'width': 695, 'height': 595,
                 'nameLabel': ref(l1), 'frameTypeLabel': ref(l2)}
        dg = {'_type': 'UMLSequenceDiagram', '_id': did, '_parent': ref(iid), 'name': nombre, 'ownedViews': [marco]}
        inter = {'_type': 'UMLInteraction', '_id': iid, '_parent': ref(cid), 'name': nombre, 'ownedElements': [dg]}
        if padre['_type'] in ('UMLModel', 'UMLPackage'):
            padre.setdefault('ownedElements', []).append(
                {'_type': 'UMLCollaboration', '_id': cid, '_parent': ref(padre['_id']), 'name': nombre, 'ownedElements': [inter]})
        else:
            inter['_parent'] = ref(padre['_id'])
            padre.setdefault('ownedElements', []).append(inter)
    else:
        raise MdjError('tipo debe ser "clases", "casos_de_uso" o "secuencia"')
    if por_defecto:
        for otro in doc.diagrams():
            otro.pop('defaultDiagram', None)
        dg['defaultDiagram'] = True
    doc.reindex()
    return dg


def _clonar(doc, v, modelos):
    c = copy.deepcopy(v)
    mapa = {}

    def renum(o):
        if isinstance(o, dict):
            if '_id' in o:
                mapa[o['_id']] = doc.new_id(); o['_id'] = mapa[o['_id']]
            for x in o.values():
                renum(x)
        elif isinstance(o, list):
            for x in o:
                renum(x)
    renum(c)

    def fix(o):
        if isinstance(o, dict):
            for k, x in list(o.items()):
                if isinstance(x, dict) and set(x) == {'$ref'}:
                    if x['$ref'] in mapa:
                        o[k] = ref(mapa[x['$ref']])
                    elif x['$ref'] in modelos:
                        o[k] = ref(modelos[x['$ref']])
                else:
                    fix(x)
        elif isinstance(o, list):
            for x in o:
                fix(x)
    fix(c)
    return c


def _compartment(doc, tipo, parent, model, visible=False, x=0, y=0):
    c = {'_type': tipo, '_id': doc.new_id(), '_parent': ref(parent), 'model': ref(model)}
    if not visible:
        c['visible'] = False
    c.update({'font': 'Arial;13;0', 'parentStyle': True, 'left': x, 'top': y, 'width': 10, 'height': 10})
    return c


def plantilla_vista(doc, el):
    """(vista, elemento) que copia vista_nueva para dibujar el: la primera vista de otro elemento del mismo
    estereotipo y tipo, o None."""
    k = doc.kind(el)
    for d2 in doc.diagrams():
        for v in d2.get('ownedViews', []):
            m = v.get('model')
            if v['_type'] in ('UMLClassView', 'UMLActorView', 'UMLInterfaceView') and isinstance(m, dict):
                o = doc.ids.get(m['$ref'])
                if o and o['_id'] != el['_id'] and doc.kind(o) == k and o['_type'] == el['_type']:
                    return v, o
    return None


def vista_nueva(doc, dg, el, x, y, ancho=None, alto=None):
    """Agrega la vista de una clase o actor a un diagrama de clases, en notacion de iconos. Si ya hay una vista de otro
    elemento del mismo estereotipo (plantilla_vista), copia su estilo, tambien si muestra las operaciones, con los
    atributos y las operaciones de el."""
    if dg['_type'] not in ('UMLClassDiagram', 'UMLUseCaseDiagram'):
        raise MdjError(f'{dg.get("name")} es {dg["_type"]}: aqui solo se agregan vistas a diagramas de clases o de casos de uso')
    if el['_type'] not in ('UMLClass', 'UMLActor', 'UMLInterface'):
        raise MdjError(f'{el.get("name")} es {el["_type"]}: solo se dibujan clases, interfaces o actores')
    k = doc.kind(el)
    # si ya hay una vista de otra clase del mismo estereotipo, se clona para copiar su estilo exacto
    plantilla = plantilla_vista(doc, el)
    nombre = el.get('name', '')
    if ancho is None:
        ancho = max(100, round(7.6 * len(nombre) + 12))
    if plantilla:
        v, o = plantilla
        nv = _clonar(doc, v, {o['_id']: el['_id']})
        # la plantilla puede estar dentro de un paquete de su diagrama: la copia no (apuntaria a una vista de otro
        # diagrama, o metida en un paquete que no la contiene)
        nv.pop('containerView', None)
        nv.pop('containedViews', None)
        # los renglones de atributos y operaciones son de la otra clase: se rehacen con los de el
        for s in nv.get('subViews', []):
            if s['_type'] in ('UMLAttributeCompartmentView', 'UMLOperationCompartmentView') and 'subViews' in s:
                s['subViews'] = []
        nv['_parent'] = ref(dg['_id'])
        mover_vista(nv, x, y, ancho)
    else:
        vid = doc.new_id(); ncid = doc.new_id(); labs = [doc.new_id() for _ in range(4)]
        es_actor = el['_type'] == 'UMLActor'
        robustez = k in ('boundary', 'control', 'entity')
        nc = {'_type': 'UMLNameCompartmentView', '_id': ncid, '_parent': ref(vid), 'model': ref(el['_id']),
              'subViews': [
                  {'_type': 'LabelView', '_id': labs[0], '_parent': ref(ncid), 'visible': False, 'font': 'Arial;13;0', 'parentStyle': True, 'left': x, 'top': y, 'height': 13},
                  {'_type': 'LabelView', '_id': labs[1], '_parent': ref(ncid), 'font': 'Arial;13;1', 'parentStyle': True, 'left': x + 5, 'top': y + 47, 'width': ancho - 9, 'height': 13, 'text': nombre},
                  {'_type': 'LabelView', '_id': labs[2], '_parent': ref(ncid), 'visible': False, 'font': 'Arial;13;0', 'parentStyle': True, 'left': x, 'top': y, 'height': 13},
                  {'_type': 'LabelView', '_id': labs[3], '_parent': ref(ncid), 'visible': False, 'font': 'Arial;13;0', 'parentStyle': True, 'left': x, 'top': y, 'height': 13, 'horizontalAlignment': 1}],
              'font': 'Arial;13;0', 'parentStyle': True, 'left': x, 'top': y + 40, 'width': ancho + 1, 'height': 25,
              'stereotypeLabel': ref(labs[0]), 'nameLabel': ref(labs[1]), 'namespaceLabel': ref(labs[2]), 'propertyLabel': ref(labs[3])}
        con_attr = not es_actor and k not in ('boundary', 'control')
        ac = _compartment(doc, 'UMLAttributeCompartmentView', vid, el['_id'], visible=con_attr, x=x, y=y + 67)
        subs = [nc, ac, _compartment(doc, 'UMLOperationCompartmentView', vid, el['_id']),
                _compartment(doc, 'UMLReceptionCompartmentView', vid, el['_id']),
                _compartment(doc, 'UMLTemplateParameterCompartmentView', vid, el['_id'])]
        tipo_vista = 'UMLActorView' if es_actor else ('UMLInterfaceView' if el['_type'] == 'UMLInterface' else 'UMLClassView')
        nv = {'_type': tipo_vista, '_id': vid, '_parent': ref(dg['_id']),
              'model': ref(el['_id']), 'subViews': subs, 'font': 'Arial;13;0', 'parentStyle': False,
              'containerChangeable': True, 'left': x, 'top': y, 'width': ancho, 'height': 80 if es_actor else 65}
        if not es_actor:
            nv['stereotypeDisplay'] = 'icon' if robustez else 'label'
        nv.update({'nameCompartment': ref(ncid)})
        if not con_attr:
            nv['suppressAttributes'] = True
        if es_actor or robustez or not el.get('operations'):
            nv['suppressOperations'] = True
        nv.update({'attributeCompartment': ref(subs[1]['_id']), 'operationCompartment': ref(subs[2]['_id']),
                   'receptionCompartment': ref(subs[3]['_id']), 'templateParameterCompartment': ref(subs[4]['_id'])})
    lab = _name_label(nv)
    if lab:
        lab['text'] = nombre
    # una plantilla que esconde la firma dejaria las operaciones de el sin lo que reciben (buscar() en vez de
    # buscar(estado, nombre)): si alguna recibe datos, la vista muestra la firma
    if nv.get('showOperationSignature') is False and any(_con_parametros(op) for op in el.get('operations') or []):
        nv.pop('showOperationSignature')
    # los atributos se ven en todo lo que no sea actor, boundary o control (aunque la plantilla los ocultara)
    muestra_attrs = el['_type'] != 'UMLActor' and k not in ('boundary', 'control')
    if muestra_attrs and el.get('attributes'):
        nv.pop('suppressAttributes', None)
        for s in nv.get('subViews', []):
            if s['_type'] == 'UMLAttributeCompartmentView':
                s.pop('visible', None)
    dg.setdefault('ownedViews', []).append(nv)
    rehacer_operaciones_vista(doc, nv, el)
    if muestra_attrs:
        rehacer_atributos_vista(doc, nv, el)
    if alto:
        nv['height'] = alto
    elif nv['_type'] != 'UMLActorView':
        # el de la plantilla es el de otra clase, con mas o menos renglones
        nv['height'] = alto_vista(doc, nv, el)
    return nv


# ---------------------------------------------------------------------------
# Edicion: asociaciones y lineas
# ---------------------------------------------------------------------------

def asociacion_crear(doc, a, b, m1='', m2='', rol1='', rol2='', navegable='hacia', duenio=None):
    duenio = duenio or a
    aid = doc.new_id()
    e1 = {'_type': 'UMLAssociationEnd', '_id': doc.new_id(), '_parent': ref(aid)}
    if rol1:
        e1['name'] = rol1
    e1['reference'] = ref(a['_id'])
    if navegable in ('ambos', 'desde'):
        e1['navigable'] = 'navigable'
    if m1:
        e1['multiplicity'] = m1
    e2 = {'_type': 'UMLAssociationEnd', '_id': doc.new_id(), '_parent': ref(aid)}
    if rol2:
        e2['name'] = rol2
    e2['reference'] = ref(b['_id'])
    if navegable in ('ambos', 'hacia'):
        e2['navigable'] = 'navigable'
    if m2:
        e2['multiplicity'] = m2
    asoc = {'_type': 'UMLAssociation', '_id': aid, '_parent': ref(duenio['_id']), 'end1': e1, 'end2': e2}
    duenio.setdefault('ownedElements', []).append(asoc)
    doc.reindex()
    return asoc


def asociacion_editar(doc, asoc, extremo, mult=None, rol=None, navegable=None, clase=None):
    e = asoc['end1' if extremo == 1 else 'end2']
    if mult is not None:
        if mult:
            e['multiplicity'] = mult
        else:
            e.pop('multiplicity', None)
    if rol is not None:
        if rol:
            e['name'] = rol
        else:
            e.pop('name', None)
    if navegable is not None:
        if navegable:
            e['navigable'] = 'navigable'
        else:
            e.pop('navigable', None)
    if clase is not None:
        e['reference'] = ref(clase['_id'])
    orden = ('_type', '_id', '_parent', 'name', 'reference', 'navigable', 'aggregation', 'multiplicity')
    asoc['end1' if extremo == 1 else 'end2'] = {**{k: e[k] for k in orden if k in e}, **{k: v for k, v in e.items() if k not in orden}}
    quitadas = []
    for dg, v in doc.views_of(asoc['_id']):
        if clase is not None:
            lado = 'tail' if extremo == 1 else 'head'
            nuevas = doc.views_of(clase['_id'], dg)
            if nuevas:
                v[lado] = ref(nuevas[0][1]['_id'])
                otra = [x for x in dg['ownedViews'] if x['_id'] == v['tail' if lado == 'head' else 'head']['$ref']]
                if otra:
                    tv = nuevas[0][1] if lado == 'tail' else otra[0]
                    hv = otra[0] if lado == 'tail' else nuevas[0][1]
                    v['points'] = ruta(tv, hv)
            else:
                dg['ownedViews'] = [x for x in dg['ownedViews'] if x['_id'] != v['_id']]
                quitadas.append(dg.get('name'))
                continue
        etiquetas_asoc(doc, v)
    doc.reindex()
    return quitadas


def etiquetas_asoc(doc, av):
    """Deja texto y visibilidad de multiplicidades y roles como en el modelo (solo toca las que cambian)."""
    a = doc.ids[av['model']['$ref']]
    sub = {s['_id']: s for s in av.get('subViews', [])}
    P = [tuple(float(n) for n in p.split(':')) for p in av['points'].split(';')]
    for lado, e, p in (('tail', a['end1'], P[0]), ('head', a['end2'], P[-1])):
        for clave, valor in (('MultiplicityLabel', e.get('multiplicity', '')),
                             ('RoleNameLabel', ('+' + e['name']) if e.get('name') else '')):
            if lado + clave not in av:
                continue
            l = sub.get(av[lado + clave]['$ref'])
            if l is None:
                continue
            if valor:
                if l.get('text') != valor or l.get('visible') is False:
                    l.pop('visible', None)
                    l['text'] = valor
                    l['width'] = round(6.9 * len(valor) + 2, 2)
                    l['left'] = round(p[0] + (8 if lado == 'tail' else -8 - l['width']))
                    l['top'] = round(p[1] + (6 if clave.startswith('Mult') else -18))
            elif l.get('visible') is not False or 'text' in l:
                l['visible'] = False
                l.pop('text', None); l.pop('width', None)


def vista_asociacion(doc, dg, asoc, tail_v, head_v, medios=()):
    vid = doc.new_id()
    e1, e2 = asoc['end1'], asoc['end2']
    puntos = ruta(tail_v, head_v, medios)
    P = [tuple(float(n) for n in p.split(':')) for p in puntos.split(';')]
    mx = (P[0][0] + P[-1][0]) / 2; my = (P[0][1] + P[-1][1]) / 2
    t, h = P[0], P[-1]

    def lab(model, alpha, dist, pos, vis, x, y):
        l = {'_type': 'EdgeLabelView', '_id': doc.new_id(), '_parent': ref(vid), 'model': ref(model)}
        if vis is not True:
            l['visible'] = vis
        l.update({'font': 'Arial;13;0', 'parentStyle': False, 'left': round(x), 'top': round(y), 'height': 13,
                  'alpha': alpha, 'distance': dist, 'hostEdge': ref(vid)})
        if pos is not None:
            l['edgePosition'] = pos
        return l
    pi2 = math.pi / 2
    subs = [lab(asoc['_id'], pi2, 15, 1, False, mx, my - 15), lab(asoc['_id'], pi2, 30, 1, None, mx, my - 30),
            lab(asoc['_id'], -pi2, 15, 1, False, mx, my + 15),
            lab(e1['_id'], 0.5235987755982988, 30, 2, False, t[0], t[1] - 20),
            lab(e1['_id'], 0.7853981633974483, 40, 2, False, t[0], t[1] - 30),
            lab(e1['_id'], -0.5235987755982988, 25, 2, False, t[0], t[1] + 6),
            lab(e2['_id'], -0.5235987755982988, 30, None, False, h[0], h[1] - 20),
            lab(e2['_id'], -0.7853981633974483, 40, None, False, h[0], h[1] - 30),
            lab(e2['_id'], 0.5235987755982988, 25, None, False, h[0], h[1] + 6)]
    for e in (e1, e2):
        subs.append({'_type': 'UMLQualifierCompartmentView', '_id': doc.new_id(), '_parent': ref(vid), 'model': ref(e['_id']),
                     'visible': False, 'font': 'Arial;13;0', 'parentStyle': True, 'left': round(t[0]), 'top': round(t[1]),
                     'width': 10, 'height': 10})
    av = {'_type': 'UMLAssociationView', '_id': vid, '_parent': ref(dg['_id']), 'model': ref(asoc['_id']), 'subViews': subs,
          'font': 'Arial;13;0', 'parentStyle': False, 'head': ref(head_v['_id']), 'tail': ref(tail_v['_id']),
          'lineStyle': 1, 'points': puntos, 'showVisibility': True,
          'nameLabel': ref(subs[0]['_id']), 'stereotypeLabel': ref(subs[1]['_id']), 'propertyLabel': ref(subs[2]['_id']),
          'showEndOrder': 'hide',
          'tailRoleNameLabel': ref(subs[3]['_id']), 'tailPropertyLabel': ref(subs[4]['_id']), 'tailMultiplicityLabel': ref(subs[5]['_id']),
          'headRoleNameLabel': ref(subs[6]['_id']), 'headPropertyLabel': ref(subs[7]['_id']), 'headMultiplicityLabel': ref(subs[8]['_id']),
          'tailQualifiersCompartment': ref(subs[9]['_id']), 'headQualifiersCompartment': ref(subs[10]['_id'])}
    if asoc.get('name'):
        subs[0].pop('visible', None)
        subs[0].update({'text': asoc['name'], 'width': round(ancho13(asoc['name']), 2)})
    dg.setdefault('ownedViews', []).append(av)
    etiquetas_asoc(doc, av)
    return av


def linea_ruta(doc, dg, v, medios):
    tail = [x for x in dg.get('ownedViews', []) if x['_id'] == v.get('tail', {}).get('$ref')]
    head = [x for x in dg.get('ownedViews', []) if x['_id'] == v.get('head', {}).get('$ref')]
    if not tail or not head:
        raise MdjError('La linea no tiene sus dos cajas en el mismo diagrama')
    v['points'] = ruta(tail[0], head[0], medios)
    if v['_type'] == 'UMLAssociationView':
        etiquetas_asoc(doc, v)
    return v['points']


# ---------------------------------------------------------------------------
# Edicion: borrar
# ---------------------------------------------------------------------------

def borrar(doc, el):
    """Borra un elemento, lo que contiene, las relaciones que lo tocan y todas sus vistas."""
    quitar = set()

    def junta(o):
        if isinstance(o, dict):
            if '_id' in o:
                quitar.add(o['_id'])
            for x in o.values():
                junta(x)
        elif isinstance(o, list):
            for x in o:
                junta(x)
    junta(el)
    for o in list(doc.ids.values()):
        if not o:
            continue
        if o['_type'] == 'UMLAssociation' and (o['end1']['reference']['$ref'] in quitar or o['end2']['reference']['$ref'] in quitar):
            junta(o)
        elif o['_type'] in ('UMLGeneralization', 'UMLRealization', 'UMLDependency', 'UMLInterfaceRealization', 'UMLInclude', 'UMLExtend') \
                and (o['source']['$ref'] in quitar or o['target']['$ref'] in quitar):
            junta(o)
    # vistas a cualquier profundidad (las de atributos y operaciones van dentro de los compartimentos de la clase)
    # y las lineas cuyos extremos se van; 'dentro' junta los ids de esas vistas y de todo lo que llevan
    vistas, dentro = set(), set()
    otra_vuelta = True
    while otra_vuelta:
        otra_vuelta = False
        for dg in doc.diagrams():
            pila = list(dg.get('ownedViews', []))
            while pila:
                v = pila.pop()
                if not isinstance(v, dict) or v.get('_id') in dentro:
                    continue
                if any(isinstance(v.get(k), dict) and v[k].get('$ref') in (quitar if k == 'model' else dentro)
                       for k in ('model', 'tail', 'head')):
                    vistas.add(v['_id'])
                    dentro.update(_ids_y_refs(v)[0])
                    otra_vuelta = True
                    continue
                pila.extend(v.get('subViews', []))
    # clases que se quedan sin alguno de sus atributos: su compartimento se rehace al final
    con_atributos_quitados = {doc.parent[i] for i in quitar if doc.ids.get(i) and doc.ids[i]['_type'] == 'UMLAttribute'
                              and doc.parent.get(i) not in quitar}

    def poda(o):
        if isinstance(o, dict):
            for k, x in list(o.items()):
                if isinstance(x, list):
                    o[k] = [e for e in x if not (isinstance(e, dict) and (e.get('_id') in quitar or e.get('_id') in vistas))]
                    for e in o[k]:
                        poda(e)
                elif isinstance(x, dict):
                    poda(x)
        elif isinstance(o, list):
            for e in o:
                poda(e)
    poda(doc.d)
    doc.reindex()
    # lo que todavia apunta a algo borrado: los 'type' (roles de lifelines, atributos tipados) se vacian y las
    # listas de referencias (constrainedElements, containedViews...) pierden esa entrada;
    # cualquier otra referencia es un problema y no se deja pasar
    tipos_vaciados, colgantes, refs_quitadas = [], [], []
    borrado = lambda x: isinstance(x, dict) and set(x) == {'$ref'} and (x['$ref'] in quitar or x['$ref'] in dentro)

    def revisa(o, path=''):
        if isinstance(o, dict):
            for k, x in list(o.items()):
                if borrado(x):
                    if k == 'type':
                        o[k] = ''
                        tipos_vaciados.append(f"{o.get('_type')} {o.get('name', '')}")
                    else:
                        colgantes.append(f"{o.get('_type')} {o.get('_id')} .{k}")
                else:
                    if isinstance(x, list) and any(borrado(e) for e in x):
                        o[k] = x = [e for e in x if not borrado(e)]
                        refs_quitadas.append(f"{o.get('_type')} {o.get('name', '')} .{k}")
                    revisa(x, path + '/' + k)
        elif isinstance(o, list):
            for x in o:
                revisa(x, path)
    revisa(doc.d)
    if colgantes:
        raise MdjError('No se puede borrar sin dejar referencias colgantes: ' + '; '.join(colgantes[:8]))
    for cid in con_atributos_quitados:
        if doc.ids.get(cid):
            for _, v in doc.views_of(cid):
                rehacer_atributos_vista(doc, v, doc.ids[cid])
    return {'elementos_borrados': len(quitar), 'vistas_borradas': len(vistas), 'tipos_vaciados': tipos_vaciados,
            'referencias_quitadas': refs_quitadas}


# ---------------------------------------------------------------------------
# Secuencia: generador completo
# ---------------------------------------------------------------------------

AR13 = {**{c: 556 for c in 'abdeghnopqu0123456789'}, **{c: 500 for c in 'cksvxyz'}, **{c: 222 for c in 'ijl'},
        **{c: 278 for c in 'ft ,.:;I'}, 'r': 333, 'm': 833, 'w': 722, '(': 333, ')': 333, '-': 333, '_': 556,
        **{c: 667 for c in 'ABEKPSVXY'}, **{c: 722 for c in 'CDHNRU'}, **{c: 778 for c in 'GOQ'}, 'F': 611, 'T': 611,
        'L': 556, 'M': 833, 'J': 500, 'W': 944, 'Z': 611}


AUTO_ANCHO, AUTO_ALTO, AUTO_ETIQUETA = 30, 15, 36  # lazo de un auto-mensaje y separacion de su texto


def ancho13(t):
    return sum(AR13.get(c, 556) for c in t) * 13 / 1000


def _ids_y_refs(o):
    """Ids definidos dentro de o, e ids a los que o hace referencia."""
    ids, refs = set(), set()

    def walk(x):
        if isinstance(x, dict):
            if '_id' in x:
                ids.add(x['_id'])
            if '$ref' in x and len(x) == 1:
                refs.add(x['$ref'])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(o)
    return ids, refs


def _opciones_secuencia(opciones):
    op = {'y_inicio': 152, 'espaciado': [29, 36], 'espaciado_izq_der': [50, 56], 'extra_flujo': [22, 34],
          'semilla': 24092026, 'margen_etiqueta': 30, 'separacion_minima': 170}
    es_num = lambda n: isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)
    for k, v in (opciones or {}).items():
        if k not in op:
            raise MdjError(f'Opcion desconocida "{k}". Validas: {sorted(op)}')
        if k in ('espaciado', 'espaciado_izq_der', 'extra_flujo'):
            if not (isinstance(v, (list, tuple)) and len(v) == 2 and all(es_num(n) for n in v) and 0 <= v[0] <= v[1]):
                raise MdjError(f'"{k}" debe ser [minimo, maximo] con 0 <= minimo <= maximo')
            v = [int(round(v[0])), int(round(v[1]))]
        elif k == 'semilla':
            if not (es_num(v) or isinstance(v, str)):
                raise MdjError('"semilla" debe ser un numero o un texto')
        elif not es_num(v) or v < 0:
            raise MdjError(f'"{k}" debe ser un numero >= 0')
        op[k] = v
    return op


def operaciones_heredadas(doc, cls):
    """Operaciones de una clase o interfaz y de sus superiores (herencia e interfaces que realiza), de la mas
    cercana a la mas lejana."""
    sup = {}
    for o in doc.ids.values():
        if o and o.get('_type') in ('UMLGeneralization', 'UMLInterfaceRealization'):
            s, t = o.get('source'), o.get('target')
            if isinstance(s, dict) and isinstance(t, dict):
                sup.setdefault(s.get('$ref'), []).append(t.get('$ref'))
    vistos, cola, out = set(), [cls['_id']], []
    while cola:
        i = cola.pop(0)
        if i in vistos:
            continue
        vistos.add(i)
        out += [x for x in (doc.ids.get(i) or {}).get('operations') or [] if isinstance(x, dict) and x.get('_id')]
        cola += sup.get(i, [])
    return out


def partir_llamada(texto):
    """'registrar(dto, id)' -> ('registrar', 'dto, id', 2); sin parentesis -> (texto, None, None)."""
    texto = (texto or '').strip()
    i = texto.find('(')
    if i < 0 or not texto.endswith(')'):
        return texto, None, None
    args = texto[i + 1:-1].strip()
    return texto[:i].strip(), args, (len(_partir_params(args)) if args else 0)


def ligar_mensaje(doc, m, tipo):
    """Liga un mensaje a la operacion de tipo (o de sus superiores) que tiene su nombre y su numero de argumentos:
    signature y arguments, como lo hace StarUML al elegir la operacion. Devuelve la operacion o None."""
    nombre, args, n = partir_llamada(m.get('name'))
    if args is None or not nombre or tipo is None:
        return None
    cands = [o for o in operaciones_heredadas(doc, tipo) if o.get('name') == nombre]
    exactas = [o for o in cands if sum(1 for p in o.get('parameters') or []
                                        if isinstance(p, dict) and p.get('direction') != 'return') == n]
    cands = exactas
    if not cands:
        return None
    m['signature'] = ref(cands[0]['_id'])
    if args:  # sin argumentos StarUML no guarda el campo
        m['arguments'] = args
    return cands[0]


# Medidas de StarUML (CU-02 real): el compartimento de operandos empieza 23 abajo del borde del fragmento y la guarda
# de cada operando va en (left + 20, top + 15), de 13 de alto
PESTANA_FRAGMENTO = 23  # del borde del fragmento a su primer operando: la pestana del operador
RENGLON_GUARDA = 30  # de la linea de un operando a lo que sigue abajo: el renglon de su guarda
FIN_FRAGMENTO = 24  # espacio extra despues del ultimo mensaje de un fragmento


def _normalizar_fragmentos(fragmentos, n):
    """[{operador, desde, hasta, nombre, operandos: [{guarda, desde}]}] (numeros de mensaje desde 1) -> lista
    ordenada de afuera hacia adentro con 'operandos' como [(guarda, desde)] y 'dentro' (cuantos la contienen)."""
    from .uml import OPERADORES  # uml importa este modulo
    out = []
    for f in fragmentos or []:
        if not isinstance(f, dict):
            raise MdjError(f'Cada fragmento es un objeto: {f}')
        oper = f.get('operador')
        if oper not in OPERADORES:
            raise MdjError(f'Operador "{oper}" no valido: {", ".join(OPERADORES)}')
        d, h = f.get('desde'), f.get('hasta')
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and float(x).is_integer() for x in (d, h)) \
                or not 1 <= d <= h <= n:
            raise MdjError(f'Fragmento {oper}: desde y hasta son numeros de mensaje de 1 a {n}, con desde <= hasta')
        d, h = int(d), int(h)
        ops = f.get('operandos') or [{'guarda': f.get('guarda') or '', 'desde': d}]
        norm = []
        for k, o in enumerate(ops):
            g = (o.get('guarda') or '') if isinstance(o, dict) else ''
            od = o.get('desde', d if k == 0 else None) if isinstance(o, dict) else None
            if not isinstance(od, (int, float)) or isinstance(od, bool) or not float(od).is_integer():
                raise MdjError(f'Fragmento {oper}: cada operando despues del primero dice desde que mensaje empieza')
            norm.append((g, int(od)))
        if norm[0][1] != d or any(not norm[k - 1][1] < norm[k][1] <= h for k in range(1, len(norm))):
            raise MdjError(f'Fragmento {oper} ({d}-{h}): el primer operando empieza en {d} y cada otro operando '
                           'empieza despues del anterior, sin pasar de hasta')
        out.append({'operador': oper, 'desde': d, 'hasta': h, 'nombre': f.get('nombre') or '', 'operandos': norm})
    for a in out:
        for b in out:
            if a is b:
                continue
            if a['desde'] < b['desde'] <= a['hasta'] < b['hasta']:
                raise MdjError(f'Los fragmentos {a["operador"]} ({a["desde"]}-{a["hasta"]}) y {b["operador"]} '
                               f'({b["desde"]}-{b["hasta"]}) se cruzan: uno va dentro del otro o aparte')
            if a['desde'] <= b['desde'] and b['hasta'] <= a['hasta'] and (a['desde'], a['hasta']) != (b['desde'], b['hasta']):
                fines = [o[1] for o in a['operandos'][1:]] + [a['hasta'] + 1]
                inicio = [o[1] for o in a['operandos']]
                k = max(i for i, x in enumerate(inicio) if x <= b['desde'])
                if b['hasta'] >= fines[k]:
                    raise MdjError(f'El fragmento {b["operador"]} ({b["desde"]}-{b["hasta"]}) pasa de un operando a '
                                   f'otro de {a["operador"]} ({a["desde"]}-{a["hasta"]})')

    def contiene(a, b):
        return a is not b and a['desde'] <= b['desde'] and b['hasta'] <= a['hasta'] and (
            (a['desde'], a['hasta']) != (b['desde'], b['hasta']) or out.index(a) < out.index(b))
    for f in out:
        f['dentro'] = sum(1 for g in out if contiene(g, f))
        f['contiene'] = [g for g in out if contiene(f, g)]
    out.sort(key=lambda f: f['dentro'])
    for f in out:
        f['niveles'] = max([g['dentro'] - f['dentro'] for g in f['contiene']] + [0])
    return out


def _izquierda_que_solo_llama(mensajes, x):
    """De los mensajes (de, a, es_respuesta) de un fragmento: la lifeline mas a la izquierda (segun x) si dentro solo
    llama y recibe respuestas (nadie la llama ni se llama a si misma); si no, None."""
    izquierda = min({c for m in mensajes for c in m[:2]}, key=lambda c: x[c])
    if any(a == izquierda and not r for _, a, r in mensajes):
        return None
    return izquierda


def _normalizar_notas(notas, n):
    out = []
    for x in notas or []:
        if not isinstance(x, dict) or not isinstance(x.get('texto'), str) or not x['texto'].strip():
            raise MdjError(f'Cada nota lleva texto y antes o despues (numero de mensaje): {x}')
        lado = 'antes' if x.get('antes') is not None else 'despues'
        k = x.get(lado)
        if not isinstance(k, (int, float)) or isinstance(k, bool) or not float(k).is_integer() or not 1 <= k <= n:
            raise MdjError(f'Nota "{x["texto"][:30]}": antes o despues es un numero de mensaje de 1 a {n}')
        out.append({'texto': x['texto'], 'antes': int(k) - 1 if lado == 'antes' else int(k),
                    'ancho': x.get('ancho')})
    return out


def generar_secuencia(doc, diagrama, lifelines, mensajes, opciones=None, fragmentos=None, notas=None):
    """Rehace por completo un diagrama de secuencia.
    lifelines: [{'clave': 'usr', 'tipo': 'Usuario'}, ...] en orden de izquierda a derecha.
    mensajes: [{'de': clave, 'a': clave, 'nombre': 'buscarCuenta(id)', 'reply': False, 'flujo': 'F1'}, ...]
    Un mensaje con 'de' == 'a' es un auto-mensaje: se dibuja como lazo a la derecha con su activacion anidada.
    fragmentos: [{'operador': 'alt', 'desde': 3, 'hasta': 9, 'operandos': [{'guarda': 'ok', 'desde': 3},
    {'guarda': 'else', 'desde': 7}]}] (numeros de mensaje desde 1): deja el espacio de cada uno y la activacion de
    quien llama sigue en cada operando; la geometria va en la respuesta ('_fragmentos') para dibujarlos.
    notas: [{'texto': ..., 'antes': n} o {'despues': n}]: cada nota va en un hueco junto a ese mensaje.
    Cada mensaje que no es respuesta se liga a la operacion de su destino con ese nombre y numero de argumentos.
    """
    op = _opciones_secuencia(opciones)
    rnd = random.Random(op['semilla'])
    dg = doc.diagram(diagrama)
    if dg['_type'] != 'UMLSequenceDiagram':
        raise MdjError(f'{dg.get("name")} no es un diagrama de secuencia')
    inter = interaction_of(doc, dg)
    # los roles de las lifelines son atributos del contexto de la interaccion: la colaboracion que StarUML crea si el
    # diagrama va en un paquete o el clasificador (subsistema, clase...) donde se creo el diagrama
    colab = doc.ids.get(doc.parent.get(inter['_id']))
    if not colab or not es_subtipo(colab['_type'], 'UMLClassifier'):
        raise MdjError('La interaccion no cuelga de una colaboracion ni de un clasificador (clase, subsistema...): '
                       'no hay donde poner los roles de sus lifelines')
    if not lifelines or not mensajes:
        raise MdjError('Se necesita al menos una lifeline y un mensaje')
    claves = [l['clave'] for l in lifelines]
    if len(set(claves)) != len(claves):
        raise MdjError('Hay claves de lifeline repetidas')
    for m in mensajes:
        for k in ('de', 'a', 'nombre'):
            if not m.get(k):
                raise MdjError(f'Falta "{k}" en un mensaje: {m}')
        for k in ('de', 'a'):
            if m[k] not in claves:
                raise MdjError(f'El mensaje "{m.get("nombre")}" usa la lifeline "{m[k]}", que no esta en la lista')
    frags = _normalizar_fragmentos(fragmentos, len(mensajes))
    notas = _normalizar_notas(notas, len(mensajes))

    # roles y lifelines: se reusan los que ya existen para ese tipo (primero el rol que se llama como la clave),
    # pero cada clave recibe los suyos: dos lifelines del mismo tipo nunca comparten rol ni objeto
    roles_de, lls_de = {}, {}
    # en una colaboracion todos sus atributos son roles; en un clasificador solo los que ya representa una lifeline
    # (los demas son atributos suyos: no se renombran ni se usan como rol)
    roles = None if colab['_type'] == 'UMLCollaboration' else {
        o['represent']['$ref'] for o in doc.ids.values()
        if o and o.get('_type') == 'UMLLifeline' and isinstance(o.get('represent'), dict)}
    for a in colab.get('attributes', []):
        if isinstance(a.get('type'), dict) and (roles is None or a['_id'] in roles):
            roles_de.setdefault(a['type']['$ref'], []).append(a)
    for l in inter.get('participants', []):
        if l.get('represent'):
            lls_de.setdefault(l['represent']['$ref'], []).append(l)
    viejos_ll = {l['_id'] for l in inter.get('participants', [])}
    roles_viejos = {l['represent']['$ref'] for l in inter.get('participants', []) if l.get('represent')}
    lifeline, tipo_de, participantes, asignados = {}, {}, [], set()
    for l in lifelines:
        t = doc.find(l['tipo'], types=('UMLClass', 'UMLActor', 'UMLInterface'))
        tipo_de[l['clave']] = t
        libres = [r for r in roles_de.get(t['_id'], []) if r['_id'] not in asignados]
        rol = next((r for r in libres if r.get('name') == l['clave']), libres[0] if libres else None)
        if rol is None:
            rol = {'_type': 'UMLAttribute', '_id': doc.new_id(), '_parent': ref(colab['_id']), 'name': l['clave'], 'type': ref(t['_id'])}
            colab.setdefault('attributes', []).append(rol)
            roles_de.setdefault(t['_id'], []).append(rol)
        else:
            rol['name'] = l['clave']
        ll = next((x for x in lls_de.get(rol['_id'], []) if x['_id'] not in asignados), None)
        if ll is None:
            ll = {'_type': 'UMLLifeline', '_id': doc.new_id(), '_parent': ref(inter['_id']), 'represent': ref(rol['_id']), 'isMultiInstance': False}
        asignados.update((rol['_id'], ll['_id']))
        for k in ('name', 'stereotype'):
            ll.pop(k, None)
        participantes.append(ll)
        lifeline[l['clave']] = ll['_id']
    inter['participants'] = participantes

    # posicion horizontal: la etiqueta mas larga entre dos lifelines no debe pisar las activaciones
    orden = {c: i for i, c in enumerate(claves)}
    # en un fragmento cuya lifeline de la izquierda solo llama, el fragmento empieza a la derecha de ella: sus
    # mensajes necesitan ese ancho de mas para que la etiqueta no cruce el borde del fragmento
    holgura = [0] * len(mensajes)
    for f in frags:
        rango = range(f['desde'] - 1, f['hasta'])
        izquierda = _izquierda_que_solo_llama([(mensajes[k]['de'], mensajes[k]['a'], bool(mensajes[k].get('reply')))
                                               for k in rango], orden)
        if izquierda:
            for k in rango:
                if izquierda in (mensajes[k]['de'], mensajes[k]['a']):
                    holgura[k] = max(holgura[k], 2 * (16 + 12 * f['dentro']))
    minimo = {}
    for k, m in enumerate(mensajes):
        i, j = sorted((orden[m['de']], orden[m['a']]))
        if i != j:
            # justo despues de un auto-mensaje de quien llama, su activacion anidada asoma a la derecha de la lifeline:
            # una llamada hacia la derecha deja ademas ese ancho para que su etiqueta no la pise
            previo = mensajes[k - 1] if k else None
            anidada = (previo is not None and previo['de'] == previo['a'] == m['de'] and orden[m['a']] > orden[m['de']])
            extra = max(0, 44 - op['margen_etiqueta']) if anidada else 0
            minimo[(i, j)] = max(minimo.get((i, j), 0),
                                 ancho13(f'{k + 1} : {m["nombre"]}') + op['margen_etiqueta'] + extra + holgura[k])
        elif i + 1 < len(claves):
            minimo[(i, i + 1)] = max(minimo.get((i, i + 1), 0),
                                     AUTO_ETIQUETA + 14 + ancho13(f'{k + 1} : {m["nombre"]}') + op['margen_etiqueta'])
    centro_ll, ancho_ll = {}, {}
    x = None; prev_w = None
    for j, c in enumerate(claves):
        texto = ': ' + (tipo_de[c].get('name') or '')
        w = max(96, round(7.4 * len(texto) + 22))
        if prev_w is None:
            x = 24 + w / 2
        else:
            x += max(op['separacion_minima'], (prev_w + w) / 2 + 44) + rnd.randint(-6, 14)
        for (a, b), mn in minimo.items():
            if b == j and x < centro_ll[claves[a]] + mn:
                x = centro_ll[claves[a]] + mn + rnd.randint(0, 8)
        centro_ll[c] = int(x); ancho_ll[c] = w; prev_w = w
    min_izq = min([(centro_ll[m['de']] + centro_ll[m['a']]) / 2 - ancho13(f'{k + 1} : {m["nombre"]}') / 2
                   for k, m in enumerate(mensajes) if m['de'] != m['a']] +
                  [centro_ll[c] - ancho_ll[c] / 2 for c in claves])
    if min_izq < 22:
        corr = int(22 - min_izq) + rnd.randint(2, 7)
        for c in centro_ll:
            centro_ll[c] += corr

    # posicion vertical
    flujo_de = [m.get('flujo') for m in mensajes]
    izq_de = [centro_ll[m['a']] < centro_ll[m['de']] for m in mensajes]
    salto = []
    for k in range(len(mensajes)):
        g = 0
        if k > 0:
            if flujo_de[k] != flujo_de[k - 1]:
                g += rnd.randint(*op['extra_flujo'])
            g += rnd.randint(*op['espaciado_izq_der']) if (izq_de[k - 1] and not izq_de[k]) else rnd.randint(*op['espaciado'])
            if mensajes[k - 1]['de'] == mensajes[k - 1]['a']:
                g = max(g, AUTO_ALTO + 36 + rnd.randint(0, 6))
        salto.append(g)
    extra = [0] * len(mensajes)
    # huecos fijos: cabecera de cada fragmento, separador de cada operando, cierre de cada fragmento y notas
    n_msg = len(mensajes)
    cab = [0] * n_msg; sep = [0] * n_msg; cierre = [0] * (n_msg + 1)
    for f in frags:
        cab[f['desde'] - 1] += 1
        for _, d in f['operandos'][1:]:
            sep[d - 1] += 1
        cierre[f['hasta']] += FIN_FRAGMENTO

    def guarda(k):
        """De la linea del operando al mensaje k: el renglon de la guarda (top + 15 a + 28) y, si el mensaje va a la
        derecha, su etiqueta, que StarUML pone arriba de la linea."""
        m = mensajes[k]
        return 32 if (m['de'] == m['a'] or izq_de[k]) else 50

    def estructura(k):
        """Alto de cabeceras y separadores arriba del mensaje k, desde su linea hasta la mas alta."""
        n, s_ = cab[k], sep[k]
        if not n and not s_:
            return 0
        return guarda(k) + 53 * n + (4 if s_ else -RENGLON_GUARDA)
    alto_nota = []
    for x in notas:
        ancho = x['ancho'] or max(120, min(320, round(ancho13(x['texto']) * 11 / 13) + 30))
        x['ancho'] = ancho
        # StarUML 8 dibuja Arial 11 algo mas ancho y alto que la tabla: con 11 px por renglon el texto se salia
        alto_nota.append(lineas_nota(x['texto'], ancho - 24) * 13 + 16)
    hueco_nota = [0] * (n_msg + 1)
    for x, h in zip(notas, alto_nota):
        hueco_nota[x['antes']] += h + 34  # deja libre la etiqueta de una respuesta que va debajo de su linea
    fijo = [estructura(k) + cierre[k] + hueco_nota[k] for k in range(n_msg)]

    def armar():
        y = op['y_inicio']; plan = []
        for k, m in enumerate(mensajes):
            y += salto[k] + extra[k] + fijo[k]
            plan.append((m['de'], m['a'], m['nombre'], bool(m.get('reply')), y))
        return plan

    def activaciones(plan):
        """Alto de cada activacion y, en auto-mensajes, cuantas activaciones de esa lifeline hay abiertas debajo.
        La activacion de un auto-mensaje empieza donde vuelve el lazo y termina antes del siguiente mensaje."""
        alto, pila = {}, []
        prof.clear()

        def cerrar(e, y_fin=None):
            if e.get('auto'):
                inicio = e['y0'] + AUTO_ALTO - 5
                alto[e['k']] = max(16, y_fin - 6 - inicio) if y_fin is not None else 20
            else:
                alto[e['k']] = max(y_fin - e['y0'], 20) if y_fin is not None else max(28, e['ultimo'] - e['y0'] + 10)
        foto = {}
        for k, (o, t, nom, rep, y) in enumerate(plan):
            while pila and pila[-1].get('auto'):
                cerrar(pila.pop(), y)
            for i, f in enumerate(frags):
                if f['desde'] == k + 1:
                    foto[i] = list(pila)
                elif any(d == k + 1 for _, d in f['operandos'][1:]) and i in foto:
                    # otro operando: lo que se abrio en el anterior se cierra y se vuelve a como estaba al entrar
                    for e in reversed(pila):
                        if all(e is not x for x in foto[i]):
                            cerrar(e)
                    pila[:] = foto[i]
            if rep:
                while pila and pila[-1]['ll'] != o:
                    cerrar(pila.pop())
                if pila:
                    cerrar(pila.pop(), y)
                if pila and pila[-1]['ll'] == t:
                    pila[-1]['ultimo'] = y
                continue
            if any(e['ll'] == o for e in pila):
                while pila[-1]['ll'] != o:
                    cerrar(pila.pop())
                pila[-1]['ultimo'] = y
            else:
                while pila:
                    cerrar(pila.pop())
            if o == t:
                prof[k] = sum(1 for e in pila if e['ll'] == t)
            pila.append({'ll': t, 'y0': y, 'k': k, 'ultimo': y, 'auto': o == t})
        while pila:
            cerrar(pila.pop())
        return alto

    prof = {}

    def geometria_auto(k, x, y):
        """(x del borde de la activacion que llama, left de la activacion anidada, top de esa activacion)."""
        x0 = x + 7 * prof.get(k, 0)
        return x0, x0 - 7, y + AUTO_ALTO - 5

    def caja_etiqueta(k, o, t, nom, y):
        lw = ancho13(f'{k + 1} : {nom}') + 4
        if o == t:
            x0 = geometria_auto(k, centro_ll[o], y)[0]
            return x0 + AUTO_ETIQUETA, x0 + AUTO_ETIQUETA + lw, y + 1, y + 14
        mx = (centro_ll[o] + centro_ll[t]) / 2
        top, bot = (y + 3, y + 16) if izq_de[k] else (y - 16, y - 3)
        return mx - lw / 2, mx + lw / 2, top, bot
    empujados = []
    for vuelta in range(120):
        plan = armar(); alto = activaciones(plan)
        cajas = []
        for k, h in alto.items():
            o, t, y = plan[k][0], plan[k][1], plan[k][4]
            if o == t:
                _, izq, arriba = geometria_auto(k, centro_ll[t], y)
                cajas.append((k, izq, arriba, izq + 14, arriba + h))
            else:
                cajas.append((k, centro_ll[t] - 7, y, centro_ll[t] + 7, y + h))
        choque = None
        for k, (o, t, nom, rep, y) in enumerate(plan):
            e0, e1, top, bot = caja_etiqueta(k, o, t, nom, y)
            for (kk, x0, y0, x1, y1) in cajas:
                # la activacion del auto-mensaje anterior de quien llama termina justo antes de este mensaje: bajarlo
                # la alarga igual y nunca se libra (antes lo bajaba cientos de pixeles); de eso se encarga el ancho
                if kk == k - 1 and plan[kk][0] == plan[kk][1] == o:
                    continue
                if x0 - 3 < e1 and x1 + 3 > e0 and y0 < bot and y1 + 2 > top:
                    choque = (k, y1 + 2 - top + rnd.randint(1, 3)); break
            if choque:
                break
        if not choque:
            break
        extra[choque[0]] += choque[1]
    else:
        empujados.append('AVISO: quedaron etiquetas sobre activaciones')
    empujados += [f'mensaje {k + 1} bajado {e}px' for k, e in enumerate(extra) if e]
    fin = plan[-1][4] + 60 + cierre[n_msg] + hueco_nota[n_msg]
    H = fin - 40

    # fragmentos: franja de cada operando y ancho de los mensajes que encierra (los de adentro mas angostos)
    ys = [p[4] for p in plan]

    def empiezan(k, dentro_de=None):
        return sum(1 for g in frags if g['desde'] == k + 1 and (dentro_de is None or g in dentro_de))

    def tope(k, dentro_de=None):
        """y de la linea del operando que empieza en el mensaje k por fuera de los fragmentos que empiezan ahi (los
        de dentro_de): cada uno deja su pestana y el renglon de la guarda del de afuera."""
        return ys[k] - guarda(k) - (PESTANA_FRAGMENTO + RENGLON_GUARDA) * empiezan(k, dentro_de)

    def extension(k):
        o, t, nom, rep, y = plan[k]
        e0, e1, _, _ = caja_etiqueta(k, o, t, nom, y)
        xs = [centro_ll[o] - 7, centro_ll[t] + 7, centro_ll[t] - 7, centro_ll[o] + 7, e0, e1]
        if o == t:
            xs.append(geometria_auto(k, centro_ll[o], y)[0] + AUTO_ANCHO)
        return min(xs), max(xs)
    geo = {}
    for i in sorted(range(len(frags)), key=lambda i: -frags[i]['dentro']):
        f = frags[i]
        rango = range(f['desde'] - 1, f['hasta'])
        ext = [extension(k) for k in rango]
        margen = 14 + 14 * f['niveles']
        izq, der = min(a for a, _ in ext) - margen, max(b for _, b in ext) + margen
        # la lifeline de la izquierda que solo llama y recibe respuestas (nadie la llama dentro): el fragmento empieza
        # a la derecha de su activacion (10 del centro, como en StarUML), asi la cabecera y las guardas no quedan sobre
        # su linea de vida
        izquierda = _izquierda_que_solo_llama([plan[k][:2] + (plan[k][3],) for k in rango], centro_ll)
        if izquierda:
            otras_x = [min(caja_etiqueta(k, *plan[k][:3], plan[k][4])[0],
                           *(centro_ll[c] - 7 for c in plan[k][:2] if c != izquierda)) for k in rango]
            izq = max(izq, min(centro_ll[izquierda] + 10 + 12 * f['dentro'], min(otras_x) - 6))
        for g in f['contiene']:
            gi = geo[next(j for j, x in enumerate(frags) if x is g)]
            izq, der = min(izq, gi['izq'] - 12), max(der, gi['der'] + 12)
        der = max([der] + [izq + ancho13(f'[{gu}]') + 60 for gu, _ in f['operandos']])
        interiores = [g for g in f['contiene'] if g['desde'] == f['desde']]
        arriba = tope(f['desde'] - 1, interiores) - PESTANA_FRAGMENTO
        abajo = ys[f['hasta'] - 1] + 18 + 12 * sum(1 for g in f['contiene'] if g['hasta'] == f['hasta'])
        cortes = [arriba + PESTANA_FRAGMENTO] + [tope(d - 1, f['contiene']) for _, d in f['operandos'][1:]] + [abajo]
        geo[i] = {'operador': f['operador'], 'nombre': f['nombre'], 'izq': round(izq), 'der': round(der),
                  'arriba': round(arriba), 'abajo': round(abajo),
                  'operandos': [(gu, round(cortes[j]), round(cortes[j + 1])) for j, (gu, _) in enumerate(f['operandos'])]}
    if geo and min(g['izq'] for g in geo.values()) < 12:
        corr = 12 - min(g['izq'] for g in geo.values())
        for c in centro_ll:
            centro_ll[c] += corr
        for g in geo.values():
            g['izq'] += corr; g['der'] += corr

    # vistas: se regeneran las de lifelines y mensajes; el marco, las notas y lo demas se conservan
    regeneradas = ('UMLSeqLifelineView', 'UMLSeqMessageView')
    previas = dg.get('ownedViews', [])
    frames = [v for v in previas if v['_type'] == 'UMLFrameView']
    otras = [v for v in previas if v['_type'] not in regeneradas and v['_type'] != 'UMLFrameView']
    vistas = list(frames)
    linepart = {}
    for c in claves:
        t = tipo_de[c]; cx, w = centro_ll[c], ancho_ll[c]; left = cx - w // 2
        vid, ncid, l0, l1, l2, l3, lp = [doc.new_id() for _ in range(7)]
        k = doc.kind(t)
        # las de analisis (actor, boundary, control, entity) con icono; las de diseno con el nombre en una caja,
        # como las deja StarUML (sin stereotypeDisplay)
        icono = k in ('entity', 'boundary', 'control', 'actor')
        y_nom, y_comp, alto_comp, y_linea = (87, 80, 25, 106) if icono else (47, 40, 40, 81)
        lab0 = {'_type': 'LabelView', '_id': l0, '_parent': ref(ncid), 'visible': False, 'font': 'Arial;13;0', 'parentStyle': True,
                'left': left, 'top': y_nom, 'width': w - 9, 'height': 13}
        if k in ('entity', 'boundary', 'control'):
            lab0['text'] = f'«{k}»'
        ll_id = lifeline[c]
        v = {'_type': 'UMLSeqLifelineView', '_id': vid, '_parent': ref(dg['_id']), 'model': ref(ll_id),
             'subViews': [
                 {'_type': 'UMLNameCompartmentView', '_id': ncid, '_parent': ref(vid), 'model': ref(ll_id),
                  'subViews': [lab0,
                               {'_type': 'LabelView', '_id': l1, '_parent': ref(ncid), 'font': 'Arial;13;1', 'parentStyle': True,
                                'left': left + 5, 'top': y_nom, 'width': w - 9, 'height': 13, 'text': ': ' + (t.get('name') or '')},
                               {'_type': 'LabelView', '_id': l2, '_parent': ref(ncid), 'visible': False, 'font': 'Arial;13;0', 'parentStyle': True,
                                'left': left, 'top': y_nom, 'width': 103.30810546875, 'height': 13, 'text': f'(from {inter.get("name", "")})'},
                               {'_type': 'LabelView', '_id': l3, '_parent': ref(ncid), 'visible': False, 'font': 'Arial;13;0', 'parentStyle': True,
                                'left': left, 'top': y_nom, 'height': 13, 'horizontalAlignment': 1}],
                  'font': 'Arial;13;0', 'parentStyle': True, 'left': left, 'top': y_comp, 'width': w + 1, 'height': alto_comp,
                  'stereotypeLabel': ref(l0), 'nameLabel': ref(l1), 'namespaceLabel': ref(l2), 'propertyLabel': ref(l3)},
                 {'_type': 'UMLLinePartView', '_id': lp, '_parent': ref(vid), 'model': ref(ll_id), 'font': 'Arial;13;0',
                  'parentStyle': False, 'left': cx, 'top': y_linea, 'width': 1, 'height': H - (y_linea - 40)}],
             'font': 'Arial;13;0', 'parentStyle': False, 'left': left, 'top': 40, 'width': w, 'height': H,
             'nameCompartment': ref(ncid), 'linePart': ref(lp)}
        if icono:
            v['stereotypeDisplay'] = 'icon'
        vistas.append(v)
        linepart[c] = lp
    nuevos, ligados = [], 0
    for k, (o, t, nom, rep, y) in enumerate(plan):
        mid = doc.new_id()
        m = {'_type': 'UMLMessage', '_id': mid, '_parent': ref(inter['_id']), 'name': nom,
             'source': ref(lifeline[o]), 'target': ref(lifeline[t])}
        if rep:
            m['messageSort'] = 'reply'
            ligada = None
        else:
            ligada = ligar_mensaje(doc, m, tipo_de[t])
            if ligada:
                ligados += 1
        nuevos.append(m)
        xo, xt = centro_ll[o], centro_ll[t]
        texto = f'{k + 1} : {nom}'
        lw = round(ancho13(texto) + 4, 2); mx = (xo + xt) / 2
        vid = doc.new_id(); sv = [doc.new_id() for _ in range(4)]
        if o == t:
            x0, act_izq, act_top = geometria_auto(k, xo, y)
            ex = x0 + AUTO_ETIQUETA
            etiquetas = ((ex, y + 1), (ex, y - 14), (ex, y + AUTO_ALTO + 2))
            actividad = (act_izq, act_top, alto[k])
            puntos = f'{x0}:{y};{x0 + AUTO_ANCHO}:{y};{x0 + AUTO_ANCHO}:{y + AUTO_ALTO};{x0 + 7}:{y + AUTO_ALTO}'
            # StarUML no usa left/top: centra la etiqueta a 'distance' del tramo vertical del lazo (x0 + AUTO_ANCHO).
            # Con medio ancho de mas, su borde izquierdo queda en x0 + AUTO_ETIQUETA, donde lo supone caja_etiqueta;
            # con 10 fijo una etiqueta ancha queda mitad a la izquierda, sobre la activacion de quien llama
            distancia = round(lw / 2 + AUTO_ETIQUETA - AUTO_ANCHO, 2)
        else:
            etiquetas = ((round(mx - lw / 2), y - 16 if xt > xo else y + 3), (round(mx), y - 31), (round(mx), y + 4))
            actividad = (xt - 7, y, 25 if rep else alto[k])
            puntos = f'{xo}:{y};{xt}:{y}'
            distancia = 10
        v = {'_type': 'UMLSeqMessageView', '_id': vid, '_parent': ref(dg['_id']), 'model': ref(mid),
             'subViews': [
                 {'_type': 'EdgeLabelView', '_id': sv[0], '_parent': ref(vid), 'model': ref(mid), 'font': 'Arial;13;0',
                  'parentStyle': True, 'left': etiquetas[0][0], 'top': etiquetas[0][1], 'width': lw, 'height': 13,
                  'alpha': 1.5707963267948966, 'distance': distancia, 'hostEdge': ref(vid), 'edgePosition': 1, 'text': texto},
                 {'_type': 'EdgeLabelView', '_id': sv[1], '_parent': ref(vid), 'model': ref(mid), 'visible': False,
                  'font': 'Arial;13;0', 'parentStyle': True, 'left': etiquetas[1][0], 'top': etiquetas[1][1], 'height': 13,
                  'alpha': 1.5707963267948966, 'distance': 25, 'hostEdge': ref(vid), 'edgePosition': 1},
                 {'_type': 'EdgeLabelView', '_id': sv[2], '_parent': ref(vid), 'model': ref(mid), 'visible': False,
                  'font': 'Arial;13;0', 'parentStyle': True, 'left': etiquetas[2][0], 'top': etiquetas[2][1], 'height': 13,
                  'alpha': -1.5707963267948966, 'distance': 10, 'hostEdge': ref(vid), 'edgePosition': 1},
                 {'_type': 'UMLActivationView', '_id': sv[3], '_parent': ref(vid), 'model': ref(mid), 'font': 'Arial;13;0',
                  'parentStyle': True, 'left': actividad[0], 'top': actividad[1], 'width': 14, 'height': actividad[2]}],
             'font': 'Arial;13;0', 'parentStyle': False, 'head': ref(linepart[t]), 'tail': ref(linepart[o]),
             'points': puntos,
             'nameLabel': ref(sv[0]), 'stereotypeLabel': ref(sv[1]), 'propertyLabel': ref(sv[2]), 'activation': ref(sv[3])}
        if rep:
            v['subViews'][3]['visible'] = False
        if ligada:
            v['showType'] = False  # muestra los argumentos del mensaje, no los tipos de la operacion
        vistas.append(v)
    # lo conservado que cuelga de una vista regenerada (p. ej. el enlace de una nota a una lifeline vieja) se descarta
    # y se reporta; lo demas queda encima de lo generado
    quitados, descartadas = _ids_y_refs([v for v in previas if v['_type'] in regeneradas])[0], []
    while True:
        colgadas = [v for v in otras if _ids_y_refs(v)[1] & quitados]
        if not colgadas:
            break
        for v in colgadas:
            otras.remove(v)
            quitados |= _ids_y_refs(v)[0]
            descartadas.append(v['_type'])
    if fragmentos is not None:
        # los fragmentos se vuelven a dibujar con los mensajes nuevos: los anteriores salen (vista y modelo)
        viejos_fr = [v for v in otras if v['_type'] == 'UMLCombinedFragmentView']
        quitar = {(v.get('model') or {}).get('$ref') for v in viejos_fr}
        otras = [v for v in otras if v not in viejos_fr]
        inter['fragments'] = [f for f in inter.get('fragments') or []
                              if not (isinstance(f, dict) and f.get('_id') in quitar)]
    textos = {x['texto'] for x in notas}
    otras = [v for v in otras if not (v['_type'] == 'UMLNoteView' and v.get('text') in textos)]
    vistas += otras
    inter['messages'] = nuevos
    dg['ownedViews'] = vistas
    cajas_act, notas_puestas = [], []
    for k, hh in alto.items():
        o_, t_, y_ = plan[k][0], plan[k][1], plan[k][4]
        if o_ == t_:
            _, izq_, arriba_ = geometria_auto(k, centro_ll[t_], y_)
            cajas_act.append((izq_, arriba_, izq_ + 14, arriba_ + hh))
        elif not plan[k][3]:
            cajas_act.append((centro_ll[t_] - 7, y_, centro_ll[t_] + 7, y_ + hh))

    def _x_nota(x0, y0, ancho, h, minimo=12):
        """Lugar para la nota: sin tapar activaciones y cruzando las menos lineas de vida; entre los que empatan, el
        mas cerca de x0 (junto a su mensaje). Prueba x0 y los huecos justo a la derecha o a la izquierda de cada
        lifeline."""
        cruzan = [c for c in cajas_act if c[1] < y0 + h + 4 and c[3] > y0 - 4]
        centros = sorted(centro_ll.values())
        cands = [x0] + [c + 15 for c in centros] + [c - 15 - ancho for c in centros]
        mejor = None
        for x in cands:
            if x < minimo or any(a - 6 < x + ancho and b + 6 > x for a, _, b, _ in cruzan):
                continue
            costo = (sum(1 for c in centros if x - 2 < c < x + ancho + 2), abs(x - x0))
            if mejor is None or costo < mejor[0]:
                mejor = (costo, x)
        if mejor is None:  # todo tapa algo: a la derecha de la ultima activacion
            return round(max([x0] + [b + 8 for _, _, b, _ in cruzan]))
        return round(mejor[1])
    for x, h in zip(notas, alto_nota):
        k = x['antes']
        if k < n_msg:
            o, t = plan[k][0], plan[k][1]
            antes = sum(hh + 34 for xx, hh in zip(notas, alto_nota) if xx['antes'] == k and notas.index(xx) > notas.index(x))
            base = ys[k] - estructura(k) if (cab[k] or sep[k]) else ys[k] - 20
            y_nota = base - 8 - antes - h
        else:
            o, t = plan[-1][0], plan[-1][1]
            antes = sum(hh + 34 for xx, hh in zip(notas, alto_nota) if xx['antes'] == k and notas.index(xx) < notas.index(x))
            y_nota = ys[-1] + 30 + cierre[n_msg] + antes
        # dentro de un fragmento (no antes de su cabecera) la nota queda dentro de su borde
        borde = max([g['izq'] + 10 for i, g in geo.items() if frags[i]['desde'] - 1 < k <= frags[i]['hasta'] - 1] + [12])
        notas_puestas.append(nota(doc, dg, x['texto'], _x_nota(max(min(centro_ll[o], centro_ll[t]) + 15, borde), y_nota,
                                                              x['ancho'], h, borde), round(y_nota),
             x['ancho'], h))
    derecha = max(centro_ll[c] + ancho_ll[c] - ancho_ll[c] // 2 for c in claves)
    derecha = max([derecha] + [round(caja_etiqueta(k, o, t, nom, y)[1]) if o == t else
                               round((centro_ll[o] + centro_ll[t]) / 2 + ancho13(f'{k + 1} : {nom}') / 2)
                               for k, (o, t, nom, rep, y) in enumerate(plan)] + [g['der'] for g in geo.values()] +
                   [v['left'] + v['width'] for v in notas_puestas])
    for fr in frames:
        fr['left'] = 8; fr['top'] = 10; fr['width'] = derecha + 28 - 8; fr['height'] = fin + 26 - 10
        for s in fr.get('subViews', []):
            s['top'] = 15
            s['left'] = 13 if s.get('text') == 'sd' else 32.72998046875
    # lifelines viejas que ya no se usan: fuera de la interaccion; sus roles solo si nadie mas los usa
    doc.reindex()
    usados = set(re.findall(r'"\$ref": "([^"]+)"', json.dumps(doc.d)))
    nuevos_ll = {l['_id'] for l in participantes}
    roles_libres = [r for r in roles_viejos if r not in usados and r not in {l['represent']['$ref'] for l in participantes}]
    colab['attributes'] = [a for a in colab.get('attributes', []) if a['_id'] not in roles_libres]
    doc.reindex()
    return {'mensajes': len(nuevos), 'lifelines': len(participantes), 'alto': fin, 'ancho': derecha,
            'lifelines_quitadas': len(viejos_ll - nuevos_ll), 'roles_quitados': len(roles_libres), 'ajustes': empujados,
            'vistas_conservadas': len(otras), 'vistas_descartadas': descartadas, 'mensajes_ligados': ligados,
            'notas': len(notas), '_fragmentos': [geo[i] for i in range(len(frags))]}
