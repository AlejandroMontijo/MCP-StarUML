# Revision del modelo en mdj_validar: nombres repetidos en un contenedor, carpeta de diseno de cada caso de uso, vistas
# que esconden los parametros de sus operaciones, clases de diseno fuera de las reglas de robustez y asociaciones con
# flecha en los dos sentidos.
from apoyo import M, ok, tool


def validar(path, **a):
    return ok(tool('mdj_validar', archivo=path, **a))


def paquete(doc, padre, nombre):
    pk = {'_type': 'UMLPackage', '_id': doc.new_id(), '_parent': M.ref(padre['_id']), 'name': nombre}
    padre.setdefault('ownedElements', []).append(pk)
    return pk


def operacion(doc, cls, nombre, parametros=()):
    oid = doc.new_id()
    cls.setdefault('operations', []).append({
        '_type': 'UMLOperation', '_id': oid, '_parent': M.ref(cls['_id']), 'name': nombre,
        'parameters': [{'_type': 'UMLParameter', '_id': doc.new_id(), '_parent': M.ref(oid), 'name': p, 'type': 'String'}
                       for p in parametros]})


def vista_de(doc, diagrama, el):
    return next(v for v in doc.diagram(diagrama)['ownedViews'] if (v.get('model') or {}).get('$ref') == el['_id'])


def test_nombres_repetidos_en_un_contenedor(vacio):
    ok(tool('mdj_paquete_crear', archivo=vacio, nombre='Negocios'))
    ok(tool('mdj_clase_crear', archivo=vacio, paquete='Analisis', nombre='Unidad', estereotipo='entity',
            atributos=['numero', 'estado']))
    assert validar(vacio)['modelo']['problemas'] == []
    # dos paquetes con el mismo nombre en Negocios y un atributo repetido: StarUML no deja crearlos asi, pero quedan si
    # se pega o se edita el archivo
    doc = M.Doc(vacio)
    neg = doc.find('Negocios', types=('UMLPackage',))
    for _ in range(2):
        paquete(doc, neg, 'objetosNegocio')
    unidad = doc.find('Unidad', types=('UMLClass',))
    unidad['attributes'].append(dict(unidad['attributes'][0], _id=doc.new_id()))
    # varias dependencias que se llaman igual (utiliza) no son un error
    for _ in range(2):
        neg['ownedElements'].append({'_type': 'UMLDependency', '_id': doc.new_id(), '_parent': M.ref(neg['_id']),
                                     'name': 'utiliza', 'source': M.ref(unidad['_id']), 'target': M.ref(neg['_id'])})
    doc.reindex()
    doc.save(force=True)
    pr = validar(vacio)['modelo']['problemas']
    assert len(pr) == 2
    assert any(p.startswith('Model / Negocios: hay 2 UMLPackage que se llaman "objetosNegocio"; StarUML lo marca '
                            'como error (UML002') for p in pr)
    assert any(p.startswith('Model / Analisis / Unidad: hay 2 UMLAttribute que se llaman "numero"') for p in pr)
    # tambien sin las reglas OOSE
    assert len(validar(vacio, oose=False)['modelo']['problemas']) == 2


def test_cada_caso_de_uso_de_analisis_tiene_su_carpeta_en_diseno(vacio):
    ok(tool('mdj_paquete_crear', archivo=vacio, nombre='CU01_Pedido', dentro_de='Analisis'))
    ok(tool('mdj_diagrama_crear', archivo=vacio, tipo='clases', nombre='cu_1_robustez', dentro_de='CU01_Pedido'))
    ok(tool('mdj_paquete_crear', archivo=vacio, nombre='Apoyo', dentro_de='Analisis'))  # sin diagramas: no cuenta

    def carpetas():
        return [a for a in validar(vacio)['modelo']['avisos'] if 'carpeta' in a]

    # sin carpeta de diseno el modelo no separa las fases: nada que pedir
    assert carpetas() == []
    ok(tool('mdj_paquete_crear', archivo=vacio, nombre='Diseño'))
    assert carpetas() == ['Model / Analisis / CU01_Pedido tiene los diagramas de analisis del caso de uso, pero Diseño '
                          'no tiene una carpeta "CU01_Pedido": el diseno del caso de uso va en una carpeta con el mismo '
                          'nombre que la de analisis']
    # puede ir dentro de otra carpeta de diseno, pero vacia no basta
    ok(tool('mdj_paquete_crear', archivo=vacio, nombre='Casos de uso', dentro_de='Diseño'))
    cu = ok(tool('mdj_paquete_crear', archivo=vacio, nombre='CU01_Pedido', dentro_de='Casos de uso'))['paquete']
    assert carpetas() == ['La carpeta "CU01_Pedido" de Diseño no tiene diagramas: ahi van los de diseno del caso de uso, '
                          'como los de analisis en Model / Analisis / CU01_Pedido']
    ok(tool('mdj_diagrama_crear', archivo=vacio, tipo='clases', nombre='cu_1_diseno', dentro_de=cu))
    assert carpetas() == []


def test_las_vistas_muestran_lo_que_recibe_cada_operacion(modelo):
    doc = M.Doc(modelo)
    ctrl = doc.find('Control Autenticación', types=('UMLClass',))
    operacion(doc, ctrl, 'autenticar', ['usuario', 'contrasena'])
    v = vista_de(doc, 'cu_1', ctrl)
    v['suppressOperations'] = False
    v['showOperationSignature'] = False
    M.rehacer_operaciones_vista(doc, v, ctrl)
    doc.save(force=True)
    av = [a for a in validar(modelo, metodos='control_getset')['modelo']['avisos'] if 'parametros' in a]
    assert av == ['cu_1: la vista de Control Autenticación esconde los parametros de sus operaciones '
                  '(showOperationSignature en false): se ven sin lo que reciben']
    # con las operaciones ocultas no se ve nada que esconder
    doc = M.Doc(modelo)
    vista_de(doc, 'cu_1', ctrl)['suppressOperations'] = True
    doc.save(force=True)
    assert not [a for a in validar(modelo, metodos='control_getset')['modelo']['avisos'] if 'parametros' in a]


def test_una_vista_nueva_no_copia_la_firma_oculta_de_otra(modelo):
    # Cuenta (la primera entity dibujada, la que copia vista_nueva) muestra sus operaciones sin firma; no recibe nada
    doc = M.Doc(modelo)
    cuenta = doc.find('Cuenta', types=('UMLClass',))
    operacion(doc, cuenta, 'consultarCuenta')
    v = vista_de(doc, 'cu_1', cuenta)
    v['suppressOperations'] = False
    v['showOperationSignature'] = False
    M.rehacer_operaciones_vista(doc, v, cuenta)
    doc.save(force=True)
    ok(tool('mdj_clase_crear', archivo=modelo, paquete='Analisis', nombre='Bitacora', estereotipo='entity',
            atributos=['evento']))
    doc = M.Doc(modelo)
    operacion(doc, doc.find('Bitacora', types=('UMLClass',)), 'registrarEvento', ['evento'])
    doc.save(force=True)
    ok(tool('mdj_vista_agregar', archivo=modelo, diagrama='cu_1', elemento='Bitacora', x=900, y=330))
    doc = M.Doc(modelo)
    nv = vista_de(doc, 'cu_1', doc.find('Bitacora', types=('UMLClass',)))
    assert nv.get('suppressOperations') is False  # copia el estilo: muestra las operaciones
    assert nv.get('showOperationSignature', True) is True
    opc = next(s for s in nv['subViews'] if s['_type'] == 'UMLOperationCompartmentView')
    assert [s['text'] for s in opc['subViews']] == ['+registrarEvento(evento: String)']
    assert not [a for a in validar(modelo, metodos='control_entidad')['modelo']['avisos'] if 'parametros' in a]


def test_las_clases_de_diseno_no_siguen_las_reglas_de_robustez(vacio):
    ok(tool('mdj_paquete_crear', archivo=vacio, nombre='Diseño'))
    ok(tool('mdj_paquete_crear', archivo=vacio, nombre='Presentacion', dentro_de='Diseño'))
    for pk, pantalla, control in (('Analisis', 'Pantalla Pedido', 'Control Pedido'),
                                  ('Presentacion', 'FramePedido', 'GestorPedido')):
        ok(tool('mdj_clase_crear', archivo=vacio, paquete=pk, nombre=pantalla, estereotipo='boundary'))
        ok(tool('mdj_clase_crear', archivo=vacio, paquete=pk, nombre=control, estereotipo='control'))
    ok(tool('mdj_clase_crear', archivo=vacio, paquete='Presentacion', nombre='GestorAuxiliar', estereotipo='control'))
    doc = M.Doc(vacio)
    for n in ('Pantalla Pedido', 'FramePedido'):
        operacion(doc, doc.find(n, types=('UMLClass',)), 'mostrarPedido', ['pedido'])
    doc.save(force=True)
    pr = validar(vacio)['oose']['problemas']
    # en Diseño una pantalla con el icono de boundary lleva metodos y puede haber mas de un control
    assert [p for p in pr if 'metodos' in p] == ['Pantalla Pedido (boundary) tiene metodos; en analisis no se ponen '
                                                 'metodos']
    assert not [p for p in pr if 'controles' in p]


def test_asociacion_con_flecha_en_los_dos_sentidos(vacio):
    for n, est in (('Pantalla Pedido', 'boundary'), ('Control Pedido', 'control'), ('Pedido', 'entity'),
                   ('Producto', 'entity')):
        ok(tool('mdj_clase_crear', archivo=vacio, paquete='Analisis', nombre=n, estereotipo=est))
    ok(tool('mdj_asociacion_crear', archivo=vacio, desde='Usuario', hacia='Pantalla Pedido'))
    ok(tool('mdj_asociacion_crear', archivo=vacio, desde='Pantalla Pedido', hacia='Control Pedido', navegable='ambos'))
    ok(tool('mdj_asociacion_crear', archivo=vacio, desde='Control Pedido', hacia='Pedido'))
    # entre entidades si se puede navegar en los dos sentidos
    ok(tool('mdj_asociacion_crear', archivo=vacio, desde='Pedido', hacia='Producto', navegable='ambos'))
    av = [a for a in validar(vacio)['oose']['avisos'] if 'dos sentidos' in a]
    assert len(av) == 1
    assert av[0].startswith('Asociacion con flecha en los dos sentidos: Pantalla Pedido -- Control Pedido; ')
    assert 'no necesita la flecha de regreso' in av[0]
