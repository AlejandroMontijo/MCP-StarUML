# Armar un modelo desde cero solo con las herramientas: proyecto nuevo con el perfil estandar, atributos y
# operaciones escritos como en UML, fragmentos combinados y la revision de argumentos en secuencias de diseno.
import os

from apoyo import M, ok, tool


def nuevo(tmp_path, **kw):
    p = str(tmp_path / 'nuevo.mdj')
    ok(tool('mdj_proyecto_crear', archivo=p, **kw))
    return p


def test_proyecto_nuevo_con_el_perfil_estandar(tmp_path):
    p = str(tmp_path / 'a.mdj')
    r = ok(tool('mdj_proyecto_crear', archivo=p, nombre='Prueba'))
    assert [d['nombre'] for d in r['diagramas']] == ['Main'] and r['integridad'] == {
        'n_duplicados': 0, 'n_colgantes': 0, 'n_parent_mismatch': 0}
    doc = M.Doc(p)
    perfil = [o for o in doc.d['ownedElements'] if o['_type'] == 'UMLProfile']
    assert [x['name'] for x in perfil] == ['UMLStandardProfile']
    est = [o['name'] for o in perfil[0]['ownedElements'] if o['_type'] == 'UMLStereotype']
    assert len(est) == 36 and est[-2:] == ['control', 'boundary'] and 'entity' in est
    # cada extension apunta a una metaclase del perfil
    metas = {o['_id']: o['name'] for o in perfil[0]['ownedElements'] if o['_type'] == 'UMLMetaClass'}
    entity = next(o for o in perfil[0]['ownedElements'] if o.get('name') == 'entity')
    assert [metas[e['target']['$ref']] for e in entity['ownedElements']] == ['UMLClass']
    assert 'ya existe' in tool('mdj_proyecto_crear', archivo=p)['error']
    # vistas 4+1
    q = str(tmp_path / 'b.mdj')
    r = ok(tool('mdj_proyecto_crear', archivo=q, vistas_4_1=True))
    assert [d['nombre'] for d in r['diagramas']] == ['Use Case View', 'Component View', 'Deployment View']
    ok(tool('mdj_paquete_crear', archivo=q, nombre='Analisis', dentro_de='Logical View'))
    # el modelo y su diagrama se llaman igual: un diagrama no contiene elementos, asi que dentro_de es el modelo
    ok(tool('mdj_elemento_crear', archivo=q, tipo='UMLUseCase', nombre='Registrar', dentro_de='Use Case View'))
    ok(tool('mdj_vista_agregar', archivo=q, diagrama='UMLUseCaseDiagram:Use Case View', elemento='Registrar', x=100, y=100))
    ok(tool('mdj_clase_crear', archivo=q, paquete='Analisis', nombre='BC_Inicio', estereotipo='boundary'))
    assert ok(tool('mdj_validar', archivo=q))['oose'] == {'problemas': [], 'avisos': []}


def test_sin_perfil_la_primera_clase_de_robustez_lo_agrega(tmp_path):
    p = nuevo(tmp_path, perfil=False)
    assert not [o for o in M.Doc(p).d['ownedElements'] if o['_type'] == 'UMLProfile']
    r = ok(tool('mdj_clase_crear', archivo=p, paquete='Model', nombre='Control', estereotipo='control'))
    assert 'perfil_agregado' in r
    r = ok(tool('mdj_clase_crear', archivo=p, paquete='Model', nombre='Pantalla', estereotipo='boundary'))
    assert 'perfil_agregado' not in r
    doc = M.Doc(p)
    assert len([o for o in doc.ids.values() if o and o['_type'] == 'UMLProfile']) == 1
    assert doc.kind(doc.find('Control')) == 'control'


def test_atributos_y_operaciones_escritos_como_en_uml(tmp_path):
    p = nuevo(tmp_path)
    ok(tool('mdj_clase_crear', archivo=p, paquete='Model', nombre='UnidadDTO'))
    ok(tool('mdj_clase_crear', archivo=p, paquete='Model', nombre='EquipoBO',
            atributos=['-instance: EquipoBO {static}', '-idUnidad: Long', 'nombre', '-fotos: String [0..*]',
                       '+MAX: int = 5 {static, readOnly}']))
    doc = M.Doc(p)
    c = doc.find('UMLClass:EquipoBO')
    at = {a['name']: a for a in c['attributes']}
    assert at['instance']['type'] == {'$ref': c['_id']} and at['instance']['isStatic'] is True
    assert (at['idUnidad']['type'], at['idUnidad']['visibility']) == ('Long', 'private')
    assert at['nombre']['type'] == '' and 'visibility' not in at['nombre']
    assert at['fotos']['multiplicity'] == '0..*'
    assert (at['MAX']['defaultValue'], at['MAX']['isReadOnly']) == ('5', True)
    # quitar visibilidad o tipo de uno que ya existe solo si se escribe
    ok(tool('mdj_atributos', archivo=p, clase='EquipoBO', atributos=['instance', 'idUnidad: Integer', 'nombre']))
    at = {a['name']: a for a in M.Doc(p).find('UMLClass:EquipoBO')['attributes']}
    assert at['instance']['isStatic'] is True and at['idUnidad'] == {**at['idUnidad'], 'type': 'Integer',
                                                                      'visibility': 'private'}
    assert 'Propiedad desconocida {raro}' in tool('mdj_atributos', archivo=p, clase='EquipoBO', atributos=['x: {raro}'])['error']

    r = ok(tool('mdj_operaciones', archivo=p, clase='EquipoBO', operaciones=[
        '+getInstance(): EquipoBO {static}', '+buscarUnidades(estado: String, ids: Long[*]): List<UnidadDTO>',
        '-mapear(m: Map<String, Long>)', '+aDTO(): UnidadDTO']))
    assert r['agregadas'] == ['getInstance', 'buscarUnidades', 'mapear', 'aDTO'] and r['quitadas'] == []
    doc = M.Doc(p)
    c = doc.find('UMLClass:EquipoBO')
    ops = {o['name']: o for o in c['operations']}
    assert ops['getInstance']['isStatic'] is True
    assert ops['getInstance']['parameters'][0] == {**ops['getInstance']['parameters'][0], 'direction': 'return',
                                                   'type': {'$ref': c['_id']}}
    ps = ops['buscarUnidades']['parameters']
    assert [(x.get('name'), x.get('type'), x.get('multiplicity'), x.get('direction')) for x in ps] == [
        ('estado', 'String', None, None), ('ids', 'Long', '*', None), (None, 'List<UnidadDTO>', None, 'return')]
    assert [x['name'] for x in ops['mapear']['parameters']] == ['m'] and ops['mapear']['visibility'] == 'private'
    assert ops['aDTO']['parameters'][0]['type'] == {'$ref': doc.find('UMLClass:UnidadDTO')['_id']}
    ids = {k: o['_id'] for k, o in ops.items()}
    # exacto: conserva los ids de las que siguen y quita las demas; agregar no quita nada
    r = ok(tool('mdj_operaciones', archivo=p, clase='EquipoBO', operaciones=['+getInstance(): EquipoBO {static}']))
    assert r == {**r, 'agregadas': [], 'quitadas': ['buscarUnidades', 'mapear', 'aDTO']}
    r = ok(tool('mdj_operaciones', archivo=p, clase='EquipoBO', operaciones=['+aDTO(): UnidadDTO'], modo='agregar'))
    assert r['agregadas'] == ['aDTO']
    ops = M.Doc(p).find('UMLClass:EquipoBO')['operations']
    assert [o['name'] for o in ops] == ['getInstance', 'aDTO'] and ops[0]['_id'] == ids['getInstance']
    # en analisis las boundary no llevan metodos
    ok(tool('mdj_clase_crear', archivo=p, paquete='Model', nombre='BC_X', estereotipo='boundary'))
    assert 'sin metodos' in tool('mdj_operaciones', archivo=p, clase='BC_X', operaciones=['+x()'])['error']


def _secuencia_de_diseno(tmp_path):
    p = nuevo(tmp_path)
    ok(tool('mdj_paquete_crear', archivo=p, nombre='Diseño'))
    for n in ('ControlRegistro', 'GestorMantenimiento', 'TrabajoBO'):
        ok(tool('mdj_clase_crear', archivo=p, paquete='Diseño', nombre=n))
    ok(tool('mdj_elemento_crear', archivo=p, tipo='UMLInterface', nombre='ISubsistema', dentro_de='Diseño'))
    ok(tool('mdj_operaciones', archivo=p, clase='ISubsistema', operaciones=['+registrar(lista: String[*])']))
    ok(tool('mdj_operaciones', archivo=p, clase='GestorMantenimiento', operaciones=['+registrar(pendientes: String[*])']))
    ok(tool('mdj_operaciones', archivo=p, clase='TrabajoBO', operaciones=['+registrarTrabajo(detalle: String)']))
    for a, b in (('ControlRegistro', 'ISubsistema'), ('ISubsistema', 'GestorMantenimiento'),
                 ('GestorMantenimiento', 'TrabajoBO')):
        ok(tool('mdj_asociacion_crear', archivo=p, desde=a, hacia=b))
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='secuencia', nombre='Secuencia registrar', dentro_de='Diseño'))
    ll = [{'clave': 'c', 'tipo': 'ControlRegistro'}, {'clave': 'i', 'tipo': 'ISubsistema'},
          {'clave': 'g', 'tipo': 'GestorMantenimiento'}, {'clave': 't', 'tipo': 'TrabajoBO'}]
    ms = [{'de': 'c', 'a': 'i', 'nombre': 'registrar(pendientes)'}, {'de': 'i', 'a': 'g', 'nombre': 'registrar(pendientes)'},
          {'de': 'g', 'a': 't', 'nombre': 'registrarTrabajo(detalle)'},
          {'de': 't', 'a': 'g', 'nombre': 'ok', 'reply': True}, {'de': 'g', 'a': 'i', 'nombre': 'ok', 'reply': True},
          {'de': 'i', 'a': 'c', 'nombre': 'ok', 'reply': True}]
    ok(tool('mdj_secuencia_generar', archivo=p, diagrama='Secuencia registrar', lifelines=ll, mensajes=ms))
    return p


def _argumentos(p):
    r = ok(tool('mdj_secuencia_revisar', archivo=p, metodos='todos'))
    return [(h['n'], h['explicacion'][:40]) for s in r['secuencias'] for h in s['avisos'] if h['revision'] == 'argumentos']


def test_quien_empieza_una_secuencia_de_diseno_trae_sus_datos_y_la_variable_del_loop_sale_de_su_guarda(tmp_path):
    p = _secuencia_de_diseno(tmp_path)
    # el control empieza: pendientes le llega de la vista; detalle no sale de ningun lado sin el loop
    assert [n for n, _ in _argumentos(p)] == [3]
    r = ok(tool('mdj_fragmento', archivo=p, diagrama='Secuencia registrar', operador='loop', desde=3, hasta=4,
                guardas=['por cada detalle de pendientes']))
    assert r['fragmentos_marcados'] == []  # en diseno se permiten
    assert _argumentos(p) == []


def test_fragmento_encierra_los_mensajes_con_su_operador_y_guardas(tmp_path):
    p = _secuencia_de_diseno(tmp_path)
    r = ok(tool('mdj_fragmento', archivo=p, diagrama='Secuencia registrar', operador='alt', desde=2, hasta=5,
                nombre='hay trabajos', guardas=['trabajos no vacio', 'else']))
    doc = M.Doc(p)
    fr = doc.ids[r['fragmento']]
    assert fr['interactionOperator'] == 'alt' and fr['name'] == 'hay trabajos'
    assert [o.get('guard') for o in fr['operands']] == ['trabajos no vacio', 'else']
    fv = doc.ids[r['vista']]
    textos = [s.get('text') for s in fv['subViews'] if s['_type'] == 'LabelView']
    assert 'alt' in textos and 'hay trabajos' in textos
    comp = doc.ids[fv['operandCompartment']['$ref']]
    assert [v['model']['$ref'] for v in comp['subViews']] == [o['_id'] for o in fr['operands']]
    # el primer operando encierra los mensajes 2 a 5
    dg = doc.diagram('Secuencia registrar')
    it = M.interaction_of(doc, dg)
    ys = [float(v['points'].split(';')[0].split(':')[1]) for v in dg['ownedViews'] if v['_type'] == 'UMLSeqMessageView'
          and v['model']['$ref'] in {m['_id'] for m in it['messages'][1:5]}]
    op1 = comp['subViews'][0]
    assert op1['top'] < min(ys) and max(ys) < op1['top'] + op1['height']
    assert 'van de 1 a 6' in tool('mdj_fragmento', archivo=p, diagrama='Secuencia registrar', operador='loop',
                                  desde=5, hasta=9)['error']
    assert not os.path.exists(p + '.tmp')


def test_ruta_de_una_clase_no_se_confunde_con_su_constructor(tmp_path):
    p = nuevo(tmp_path)
    ok(tool('mdj_paquete_crear', archivo=p, nombre='BO'))
    ok(tool('mdj_clase_crear', archivo=p, paquete='BO', nombre='EquipoBO'))
    ok(tool('mdj_operaciones', archivo=p, clase='BO/EquipoBO', operaciones=['-EquipoBO()', '+aDTO(): void']))
    doc = M.Doc(p)
    assert doc.find('Model/BO/EquipoBO')['_type'] == 'UMLClass'
    op = doc.find('BO/EquipoBO/EquipoBO')
    assert op['_type'] == 'UMLOperation'
    # ': void' se guarda como lo escribe StarUML
    adto = next(o for o in doc.find('UMLClass:EquipoBO')['operations'] if o['name'] == 'aDTO')
    assert [(x.get('direction'), x.get('type')) for x in adto['parameters']] == [('return', 'void')]


def test_diff_compara_un_modelo_con_su_reconstruccion(tmp_path):
    def armar(nombre, tipo_id):
        p = str(tmp_path / nombre)
        ok(tool('mdj_proyecto_crear', archivo=p, nombre='CU', vistas_4_1=True))
        ok(tool('mdj_paquete_crear', archivo=p, nombre='BO', dentro_de='Logical View'))
        ok(tool('mdj_clase_crear', archivo=p, paquete='BO', nombre='EquipoBO', atributos=[f'-id: {tipo_id}', '-nombre: String']))
        ok(tool('mdj_clase_crear', archivo=p, paquete='BO', nombre='UnidadBO'))
        ok(tool('mdj_operaciones', archivo=p, clase='EquipoBO', operaciones=['+buscar(id: Long): UnidadBO']))
        ok(tool('mdj_asociacion_crear', archivo=p, desde='EquipoBO', hacia='UnidadBO', mult_hacia='0..*'))
        return p
    a, b = armar('a.mdj', 'Long'), armar('b.mdj', 'Integer')
    r = ok(tool('mdj_diff', archivo_a=a, archivo_b=b))
    assert r['quitados'] == {} and r['agregados'] == {} and r['emparejados_por_lugar'] > 100
    assert r['cambios'] == ["UMLAttribute Logical View / BO / EquipoBO / id: type 'Long' -> 'Integer'"]
    # el tipo como referencia vale por la clase a la que apunta, aunque los ids sean otros
    ok(tool('mdj_operaciones', archivo=b, clase='EquipoBO', operaciones=['+buscar(id: Long): EquipoBO']))
    r = ok(tool('mdj_diff', archivo_a=a, archivo_b=b))
    assert any('type -> UnidadBO -> -> EquipoBO' in c for c in r['cambios'])
    ok(tool('mdj_clase_crear', archivo=b, paquete='BO', nombre='Extra'))
    assert ok(tool('mdj_diff', archivo_a=a, archivo_b=b))['detalle_agregados'] == ['UMLClass Logical View / BO / Extra']


def test_operacion_con_las_excepciones_que_lanza(tmp_path):
    p = nuevo(tmp_path)
    for n in ('PersistenciaException', 'NegocioException', 'TrabajoBO'):
        ok(tool('mdj_clase_crear', archivo=p, paquete='Model', nombre=n))
    ok(tool('mdj_operaciones', archivo=p, clase='TrabajoBO',
            operaciones=['+registrar(detalle: String): boolean throws PersistenciaException, NegocioException',
                         '+getInstance(): TrabajoBO throws NegocioException {static}', '+limpiar()']))
    doc = M.Doc(p)
    ops = {o['name']: o for o in doc.find('UMLClass:TrabajoBO')['operations']}
    nombres = {k: [doc.ids[r['$ref']]['name'] for r in o.get('raisedExceptions', [])] for k, o in ops.items()}
    assert nombres == {'registrar': ['PersistenciaException', 'NegocioException'], 'getInstance': ['NegocioException'],
                       'limpiar': []}
    assert ops['getInstance']['isStatic'] is True
    assert [p_.get('type') for p_ in ops['registrar']['parameters']] == ['String', 'boolean']
    # sin throws se quedan las que tenia; una excepcion que no existe es un error
    ok(tool('mdj_operaciones', archivo=p, clase='TrabajoBO', operaciones=['+registrar(detalle: String): boolean'],
            modo='agregar'))
    assert len(next(o for o in M.Doc(p).find('UMLClass:TrabajoBO')['operations']
                    if o['name'] == 'registrar')['raisedExceptions']) == 2
    e = tool('mdj_operaciones', archivo=p, clase='TrabajoBO', operaciones=['+borrar() throws NoExiste'])
    assert 'NoExiste' in e['error']


def test_asociacion_de_un_actor_con_su_caso_de_uso_y_con_nombre(tmp_path):
    p = nuevo(tmp_path)
    ok(tool('mdj_elemento_crear', archivo=p, tipo='UMLActor', nombre='Tecnico', dentro_de='Model'))
    ok(tool('mdj_elemento_crear', archivo=p, tipo='UMLUseCase', nombre='Registrar mantenimiento', dentro_de='Model'))
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='casos_de_uso', nombre='Casos', dentro_de='Model'))
    for e, x in (('Tecnico', 60), ('Registrar mantenimiento', 300)):
        ok(tool('mdj_vista_agregar', archivo=p, diagrama='Casos', elemento=e, x=x, y=100))
    r = ok(tool('mdj_asociacion_crear', archivo=p, desde='Tecnico', hacia='Registrar mantenimiento', navegable='ninguno',
                nombre='registra', diagrama='Casos'))
    doc = M.Doc(p)
    a = doc.ids[r['asociacion']]
    assert a['name'] == 'registra' and doc.name_of(a['end2']['reference']['$ref']) == 'Registrar mantenimiento'
    v = doc.ids[r['vista']]
    nombre = doc.ids[v['nameLabel']['$ref']]
    assert nombre['text'] == 'registra' and 'visible' not in nombre
    v = ok(tool('mdj_validar', archivo=p))
    assert (v['n_colgantes'], v['metamodelo']) == (0, [])


def test_vista_copiada_no_queda_dentro_de_un_paquete_de_otro_diagrama_y_mide_lo_de_su_notacion(tmp_path):
    p = nuevo(tmp_path)
    ok(tool('mdj_paquete_crear', archivo=p, nombre='Negocio', dentro_de='Model'))
    ok(tool('mdj_clase_crear', archivo=p, paquete='Negocio', nombre='EquipoBO', atributos=['-id: Long']))
    ok(tool('mdj_clase_crear', archivo=p, paquete='Negocio', nombre='TrabajoBO', atributos=['-id: Long', '-fecha: Date']))
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='clases', nombre='Arquitectura', dentro_de='Model'))
    ok(tool('mdj_vista_agregar', archivo=p, diagrama='Arquitectura', elemento='Negocio', x=20, y=20))
    ok(tool('mdj_vista_agregar', archivo=p, diagrama='Arquitectura', elemento='EquipoBO', x=40, y=60))
    ok(tool('mdj_vista_opciones', archivo=p, elementos=['EquipoBO'], diagrama='Arquitectura', dentro='Negocio'))
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='clases', nombre='Detalle', dentro_de='Model'))
    ok(tool('mdj_vista_agregar', archivo=p, diagrama='Detalle', elemento='TrabajoBO', x=40, y=60))
    doc = M.Doc(p)
    v = doc.view_in(doc.diagram('Detalle'), 'TrabajoBO')
    assert 'containerView' not in v and 'containedViews' not in v
    # sin icono: nombre (25) y atributos (2 renglones); sin los 40 del icono
    assert v.get('stereotypeDisplay', 'label') != 'icon'
    assert v['height'] == M.alto_vista(doc, v, doc.find('UMLClass:TrabajoBO')) == 25 + 15 * 2 + 8 + (
        0 if v.get('suppressOperations') else 10)
    assert ok(tool('mdj_validar', archivo=p))['n_colgantes'] == 0


def test_throws_con_ruta_de_la_excepcion(tmp_path):
    p = nuevo(tmp_path)
    for pk in ('Excepciones', 'Otras'):
        ok(tool('mdj_paquete_crear', archivo=p, nombre=pk, dentro_de='Model'))
        ok(tool('mdj_clase_crear', archivo=p, paquete=pk, nombre='NegocioException'))
    ok(tool('mdj_clase_crear', archivo=p, paquete='Model', nombre='TrabajoBO'))
    ok(tool('mdj_operaciones', archivo=p, clase='TrabajoBO',
            operaciones=['+guardar() throws Excepciones/NegocioException']))
    doc = M.Doc(p)
    exc = doc.find('UMLClass:TrabajoBO')['operations'][0]['raisedExceptions'][0]['$ref']
    assert doc.name_of(doc.parent[exc]) == 'Excepciones'
    e = tool('mdj_operaciones', archivo=p, clase='TrabajoBO', operaciones=['+guardar() throws NegocioException'])
    assert 'NegocioException' in e['error'] and 'Excepciones' in e['error']
