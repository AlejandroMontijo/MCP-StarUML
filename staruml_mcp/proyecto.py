# Proyecto nuevo de StarUML y el perfil estandar de UML (UMLStandardProfile) que StarUML agrega al usar los
# estereotipos de robustez. El perfil es el de StarUML 7/8 (extensions/essential/uml/profiles/UMLStandardProfile.mfj)
# como lo guarda la 8: mismos estereotipos, metaclases y extensiones en el mismo orden, con ids nuevos en cada proyecto
# (StarUML tambien los renueva al aplicarlo). Sus tres diagramas de perfil van sin vistas: nada del modelo las usa.
from . import mdj as M
from .mdj import ref

_SVG = ('<svg version="1.1" id="Layer_1" xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        'x="0px" y="0px"\n\t width="16px" height="16px" viewBox="0 0 16 16" enable-background="new 0 0 16 16" '
        'xml:space="preserve">\n{}</svg>')
ICONOS = {
    'entity': ('!icon 40 40\ne 3 3 37 37\nl 3 37 37 37\n', _SVG.format(
        '<circle fill="none" stroke="#AC9531" stroke-miterlimit="10" cx="8.5" cy="7.5" r="4"/>\n'
        '<line fill="none" stroke="#AC9531" stroke-miterlimit="10" x1="4" y1="12.5" x2="13" y2="12.5"/>\n')),
    'control': ('!icon 40 40\ne 5 5 35 35\nl 20 5 25 0\nl 20 5 25 10\n', _SVG.format(
        '<circle fill="none" stroke="#AC9531" stroke-miterlimit="10" cx="8.5" cy="8.5" r="4"/>\n'
        '<line fill="none" stroke="#AC9531" stroke-miterlimit="10" x1="8.5" y1="4.5" x2="10" y2="7"/>\n'
        '<line fill="none" stroke="#AC9531" stroke-miterlimit="10" x1="8.5" y1="4.5" x2="10" y2="2"/>\n')),
    'boundary': ('!icon 50 40\ne 10 0 50 40\nl 0 0 0 40\nl 0 20 10 20\n',
                 '<svg version="1.1" xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                 'x="0px" y="0px" width="16px"\n\t height="16px" viewBox="0 0 16 16" enable-background="new 0 0 16 16" '
                 'xml:space="preserve">\n<g id="Boundary">\n'
                 '\t<circle fill="none" stroke="#AD9400" stroke-miterlimit="10" cx="10.5" cy="7.5" r="4"/>\n'
                 '\t<line fill="none" stroke="#AD9400" stroke-miterlimit="10" x1="1" y1="7.5" x2="6.5" y2="7.5"/>\n'
                 '\t<line fill="none" stroke="#AD9400" stroke-miterlimit="10" x1="1.5" y1="3" x2="1.5" y2="12"/>\n'
                 '</g>\n</svg>'),
}
# En orden: ('D', diagrama de perfil) | ('M', metaclase) | (estereotipo, [metaclases que extiende], hereda de, abstracto)
PERFIL = [
    ('D', 'StandardProfileL2'), ('M', 'UMLClassifier'),
    ('Realization', ['UMLClassifier']), ('Specification', ['UMLClassifier']), ('entity', ['UMLClass']),
    ('M', 'UMLClass'), ('M', 'UMLArtifact'),
    ('File', ['UMLArtifact'], None, True), ('Document', ['UMLArtifact'], 'File'), ('Executable', ['UMLArtifact'], 'File'),
    ('Library', ['UMLArtifact'], 'File'), ('Script', ['UMLArtifact'], 'File'), ('Source', ['UMLArtifact'], 'File'),
    ('M', 'UMLBehavioralFeature'), ('Destroy', ['UMLBehavioralFeature']),
    ('Auxiliary', ['UMLClass']), ('Focus', ['UMLClass']), ('Metaclass', ['UMLClass']),
    ('ImplementationClass', ['UMLClass']), ('Type', ['UMLClass']), ('Utility', ['UMLClass']),
    ('D', 'Robustness Stereotypes'), ('M', 'UMLComponent'),
    ('Entity', ['UMLComponent']), ('Implementation', ['UMLComponent']), ('Process', ['UMLComponent']),
    ('Service', ['UMLComponent']), ('Subsystem', ['UMLComponent']),
    ('M', 'UMLDependency'), ('Create', ['UMLBehavioralFeature', 'UMLDependency']), ('Call', ['UMLDependency']),
    ('Instantiate', ['UMLDependency']), ('Responsibility', ['UMLDependency']), ('Send', ['UMLDependency']),
    ('M', 'UMLAbstraction'), ('Derive', ['UMLAbstraction']), ('Refine', ['UMLAbstraction']), ('Trace', ['UMLAbstraction']),
    ('M', 'UMLPackage'), ('Framework', ['UMLPackage']), ('ModelLibrary', ['UMLPackage']),
    ('D', 'StandardProfileL3'), ('M', 'UMLModel'),
    ('BuildComponent', ['UMLComponent']), ('Metamodel', ['UMLModel']), ('SystemModel', ['UMLModel']),
    ('control', ['UMLClass']), ('boundary', ['UMLClass']),
]
NOMBRE_PERFIL = 'UMLStandardProfile'


def perfil_estandar(nuevo_id, padre):
    """El UMLProfile 'UMLStandardProfile' con ids nuevos (nuevo_id() da uno), colgado de padre (id del Project)."""
    pid = nuevo_id()
    perfil = {'_type': 'UMLProfile', '_id': pid, '_parent': ref(padre), 'name': NOMBRE_PERFIL, 'ownedElements': []}
    hijos, ids = perfil['ownedElements'], {}
    for e in PERFIL:
        if e[0] in ('D', 'M'):
            i = nuevo_id()
            ids[e[1]] = i
            o = {'_type': 'UMLProfileDiagram' if e[0] == 'D' else 'UMLMetaClass', '_id': i, '_parent': ref(pid),
                 'name': e[1]}
            if e[0] == 'D':
                o['ownedViews'] = []
            hijos.append(o)
            continue
        nombre, metas = e[0], e[1]
        hereda = e[2] if len(e) > 2 else None
        sid = nuevo_id()
        ids[nombre] = sid
        st = {'_type': 'UMLStereotype', '_id': sid, '_parent': ref(pid), 'name': nombre, 'ownedElements': []}
        if hereda:
            st['ownedElements'].append({'_type': 'UMLGeneralization', '_id': nuevo_id(), '_parent': ref(sid),
                                        'source': ref(sid), 'target': ref(ids[hereda])})
        pendientes = []
        for meta in metas:
            ext = {'_type': 'UMLExtension', '_id': nuevo_id(), '_parent': ref(sid), 'source': ref(sid)}
            if meta in ids:
                ext['target'] = ref(ids[meta])
            else:  # entity extiende UMLClass, que en el perfil va despues de el
                pendientes.append((ext, meta))
            st['ownedElements'].append(ext)
        if len(e) > 3 and e[3]:
            st['isAbstract'] = True
        if nombre == 'Derive':
            st['attributes'] = [{'_type': 'UMLAttribute', '_id': nuevo_id(), '_parent': ref(sid), 'name': 'computation',
                                 'type': 'String'}]
        icono = {'_type': 'UMLImage', '_id': nuevo_id(), '_parent': ref(sid), 'width': 40, 'height': 40, 'image': ''}
        if nombre in ICONOS:
            icono['content'], icono['smallIcon'] = ICONOS[nombre]
            if nombre == 'boundary':
                icono['width'] = '50'  # asi lo trae StarUML
        st['icon'] = icono
        st['_pendientes'] = pendientes
        hijos.append(st)
    for st in hijos:
        for ext, meta in st.pop('_pendientes', []):
            ext['target'] = ref(ids[meta])
    return perfil


def proyecto_nuevo(nombre, nuevo_id, perfil=True):
    """Proyecto como lo crea StarUML con File > New: Project > Model con un diagrama de clases 'Main' (por defecto).
    Con perfil, ademas el perfil estandar (lo que StarUML agrega al usar boundary, control o entity)."""
    pid, mid, did = nuevo_id(), nuevo_id(), nuevo_id()
    p = {'_type': 'Project', '_id': pid, 'name': nombre, 'ownedElements': []}
    if perfil:
        p['ownedElements'].append(perfil_estandar(nuevo_id, pid))
    p['ownedElements'].append({'_type': 'UMLModel', '_id': mid, '_parent': ref(pid), 'name': 'Model', 'ownedElements': [
        {'_type': 'UMLClassDiagram', '_id': did, '_parent': ref(mid), 'name': 'Main', 'defaultDiagram': True}]})
    return p


def asegurar_perfil(doc):
    """Agrega el perfil estandar al proyecto si no tiene ninguno con ese nombre (como StarUML al pedir un estereotipo
    de robustez). True si lo agrego."""
    if any(o and o.get('_type') == 'UMLProfile' and o.get('name') == NOMBRE_PERFIL for o in doc.ids.values()):
        return False
    raiz = doc.d
    if raiz.get('_type') != 'Project':
        raise M.MdjError('El archivo no tiene un Project en la raiz')
    raiz.setdefault('ownedElements', []).insert(0, perfil_estandar(doc.new_id, raiz['_id']))
    doc.reindex()
    return True
