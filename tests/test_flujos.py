# Flujos de analisis: el actor solo le habla a la pantalla que esta a la vista, cada secuencia es un solo camino (solo
# loop) y cada flujo alterno empieza donde se desvia del basico. Lo revisan mdj_secuencia_revisar, la respuesta de
# mdj_secuencia_generar y, los fragmentos, mdj_validar.
import shutil

from apoyo import M, ok, tool


def caso(path):
    """Caso de uso de ejemplo: el usuario busca un producto, lo elige, confirma el pedido y ve el resumen."""
    for nombre, est, attrs in (('Pantalla Busqueda', 'boundary', None), ('Pantalla Pedido', 'boundary', None),
                               ('Pantalla Resumen', 'boundary', None), ('Control Pedido', 'control', None),
                               ('Producto', 'entity', ['idProducto', 'nombre', 'precio', 'existencia']),
                               ('Pedido', 'entity', ['cantidad', 'total'])):
        a = dict(archivo=path, paquete='Analisis', nombre=nombre, estereotipo=est)
        if attrs:
            a['atributos'] = attrs
        ok(tool('mdj_clase_crear', **a))
    for x, y in (('Usuario', 'Pantalla Busqueda'), ('Usuario', 'Pantalla Pedido'), ('Usuario', 'Pantalla Resumen'),
                 ('Pantalla Busqueda', 'Control Pedido'), ('Pantalla Pedido', 'Control Pedido'),
                 ('Pantalla Resumen', 'Control Pedido'), ('Control Pedido', 'Producto'), ('Control Pedido', 'Pedido')):
        ok(tool('mdj_asociacion_crear', archivo=path, desde=x, hacia=y))
    return path


LL = [{'clave': 'usr', 'tipo': 'Usuario'}, {'clave': 'busq', 'tipo': 'Pantalla Busqueda'},
      {'clave': 'ped', 'tipo': 'Pantalla Pedido'}, {'clave': 'res', 'tipo': 'Pantalla Resumen'},
      {'clave': 'ctrl', 'tipo': 'Control Pedido'}, {'clave': 'prod', 'tipo': 'Producto'},
      {'clave': 'pedido', 'tipo': 'Pedido'}]


def msj(de, a, nombre, reply=False):
    return {'de': de, 'a': a, 'nombre': nombre, 'reply': reply}


BUSCAR = [msj('usr', 'busq', 'buscarProductos(nombre)'), msj('busq', 'ctrl', 'buscarProductos(nombre)'),     # 1-5
          msj('ctrl', 'prod', 'consultarProductos(nombre)'), msj('prod', 'ctrl', 'productos', True),
          msj('ctrl', 'busq', 'productosEncontrados(productos)', True)]
ELEGIR = [msj('usr', 'busq', 'elegirProducto(idProducto)'), msj('busq', 'ctrl', 'elegirProducto(idProducto)'),  # 6-11
          msj('ctrl', 'ctrl', 'validarEleccion(idProducto)'), msj('ctrl', 'prod', 'consultarExistencia(idProducto)'),
          msj('prod', 'ctrl', 'existencia', True), msj('ctrl', 'ped', 'mostrarPedido(nombre, precio)')]
CONFIRMAR = [msj('usr', 'ped', 'confirmarPedido(cantidad)'), msj('ped', 'ctrl', 'confirmarPedido(cantidad)'),  # 12-16
             msj('ctrl', 'pedido', 'guardarPedido(idProducto, cantidad)'), msj('pedido', 'ctrl', 'total', True),
             msj('ctrl', 'res', 'mostrarResumen(total)')]
BASICO = BUSCAR + ELEGIR + CONFIRMAR
SIN_EXISTENCIA = msj('ctrl', 'busq', 'sinExistencia()', True)


def generar(path, diagrama, mensajes, lifelines=LL):
    return ok(tool('mdj_secuencia_generar', archivo=path, diagrama=diagrama, lifelines=lifelines, mensajes=mensajes,
                   opciones={'y_inicio': 230}))


def nota_de_entrada(path, diagrama, y=120):
    ok(tool('mdj_nota', archivo=path, diagrama=diagrama, x=40, y=y, ancho=300,
            texto='El usuario entra desde el menu principal: se abre la pantalla de busqueda.'))


def fragmento(path, diagrama, operador, nombre, guardas, desde, hasta):
    """Fragmento combinado con un operando por guarda; el primero encierra los mensajes desde..hasta (numeros) y los
    demas van debajo, como los dibuja StarUML."""
    doc = M.Doc(path)
    dg = doc.diagram(diagrama)
    it = M.interaction_of(doc, dg)
    ys = {v['model']['$ref']: float(v['points'].split(';')[0].split(':')[1])
          for v in dg['ownedViews'] if v['_type'] == 'UMLSeqMessageView'}
    arriba, abajo = ys[it['messages'][desde - 1]['_id']] - 25, ys[it['messages'][hasta - 1]['_id']] + 20
    fid, vid, cid = doc.new_id(), doc.new_id(), doc.new_id()
    operandos, vistas = [], []
    for k, g in enumerate(guardas):
        oid = doc.new_id()
        operandos.append({'_type': 'UMLInteractionOperand', '_id': oid, '_parent': M.ref(fid), 'name': f'Operand{k + 1}',
                          'guard': g})
        top, alto = (arriba, abajo - arriba) if k == 0 else (abajo + 40 * (k - 1), 40)
        vistas.append({'_type': 'UMLInteractionOperandView', '_id': doc.new_id(), '_parent': M.ref(cid),
                       'model': M.ref(oid), 'left': 20, 'top': top, 'width': 2400, 'height': alto})
    alto = abajo - arriba + 40 * (len(guardas) - 1)
    it.setdefault('fragments', []).append({'_type': 'UMLCombinedFragment', '_id': fid, '_parent': M.ref(it['_id']),
                                           'name': nombre, 'interactionOperator': operador, 'operands': operandos})
    dg['ownedViews'].append({
        '_type': 'UMLCombinedFragmentView', '_id': vid, '_parent': M.ref(dg['_id']), 'model': M.ref(fid),
        'subViews': [{'_type': 'UMLInteractionOperandCompartmentView', '_id': cid, '_parent': M.ref(vid),
                      'model': M.ref(fid), 'subViews': vistas, 'left': 20, 'top': arriba, 'width': 2400,
                      'height': alto}],
        'left': 20, 'top': arriba - 20, 'width': 2400, 'height': alto + 20})
    doc.reindex()
    doc.save(force=True)


def hallazgos(r, revision, campo='problemas'):
    return [h for s in r['secuencias'] for h in s[campo] if h['revision'] == revision]


def revisar(path):
    return ok(tool('mdj_secuencia_revisar', archivo=path, metodos='no'))


def test_el_actor_usa_una_pantalla_que_el_control_no_abrio(vacio):
    p = caso(vacio)
    nota_de_entrada(p, 'cu_1_FB')
    # el control contesta a la busqueda en lugar de mostrar la pantalla del pedido, y el usuario confirma ahi
    r = generar(p, 'cu_1_FB', BUSCAR + ELEGIR[:5] + [msj('ctrl', 'busq', 'productoElegido(nombre, precio)', True)]
                + CONFIRMAR)
    # la respuesta de mdj_secuencia_generar ya lo dice
    pr = r['flujo']['problemas']
    assert [(h['revision'], h['n']) for h in pr] == [('pantallas', 12)]
    assert 'Pantalla Pedido, que no se ha abierto' in pr[0]['explicacion']
    assert 'la pantalla a la vista es Pantalla Busqueda' in pr[0]['explicacion']
    assert 'mostrarPantallaPedido' in pr[0]['explicacion']
    assert [h['n'] for h in hallazgos(revisar(p), 'pantallas')] == [12]
    # con el mostrarPedido del control, nada
    r = generar(p, 'cu_1_FB', BASICO)
    assert r['flujo'] == {'problemas': [], 'avisos': []}
    r = revisar(p)
    assert not hallazgos(r, 'pantallas') and not hallazgos(r, 'pantallas', 'avisos')


def test_la_pantalla_de_entrada_se_explica_con_una_nota_al_inicio(vacio):
    p = caso(vacio)
    r = generar(p, 'cu_1_FB', BASICO)
    av = r['flujo']['avisos']
    assert [(h['revision'], h['n']) for h in av] == [('pantallas', 1)]
    assert 'Usuario empieza en Pantalla Busqueda, pero el diagrama no dice como se abre' in av[0]['explicacion']
    # una nota debajo del primer mensaje no lo explica
    nota_de_entrada(p, 'cu_1_FB', y=900)
    assert [h['n'] for h in hallazgos(revisar(p), 'pantallas', 'avisos')] == [1]
    nota_de_entrada(p, 'cu_1_FB')
    assert not hallazgos(revisar(p), 'pantallas', 'avisos')


def test_volver_a_una_pantalla_que_ya_no_esta_a_la_vista(vacio):
    p = caso(vacio)
    nota_de_entrada(p, 'cu_1_FB')
    # ya con el pedido a la vista, el usuario vuelve a buscar sin que el control muestre la busqueda
    r = generar(p, 'cu_1_FB', BUSCAR + ELEGIR + BUSCAR[:2])
    pr = r['flujo']['problemas']
    assert [(h['revision'], h['n']) for h in pr] == [('pantallas', 12)]
    assert 'desde el mensaje 11' in pr[0]['explicacion']
    assert 'falta que el control vuelva a mostrar Pantalla Busqueda' in pr[0]['explicacion']


def test_cada_vuelta_del_loop_termina_en_la_pantalla_donde_empieza_la_siguiente(vacio, tmp_path):
    otro = str(tmp_path / 'otro.mdj')
    shutil.copy(vacio, otro)
    agregar = [msj('usr', 'ped', 'agregarProducto(cantidad)'), msj('ped', 'ctrl', 'agregarProducto(cantidad)'),  # 12-16
               msj('ctrl', 'pedido', 'guardarPedido(idProducto, cantidad)'), msj('pedido', 'ctrl', 'total', True),
               msj('ctrl', 'res', 'mostrarResumen(total)')]
    for p, ultimo in ((caso(vacio), None), (caso(otro), msj('ctrl', 'ped', 'mostrarPedido(cantidad, total)'))):
        nota_de_entrada(p, 'cu_1_FB')
        generar(p, 'cu_1_FB', BUSCAR + ELEGIR + (agregar if ultimo is None else agregar[:4] + [ultimo]))
        fragmento(p, 'cu_1_FB', 'loop', 'producto por producto', ['por cada producto'], 12, 16)
    # la vuelta termina con el resumen a la vista y la siguiente empieza en el pedido
    pr = hallazgos(revisar(vacio), 'pantallas')
    assert [h['n'] for h in pr] == [12]
    assert 'loop "producto por producto"' in pr[0]['explicacion'] and 'al final de cada vuelta' in pr[0]['explicacion']
    assert 'la pantalla a la vista es Pantalla Resumen' in pr[0]['explicacion']
    # si la vuelta termina mostrando otra vez el pedido, la siguiente puede empezar
    assert not hallazgos(revisar(otro), 'pantallas')


def test_la_interfaz_de_un_sistema_externo_no_cambia_la_pantalla_del_actor(vacio):
    p = caso(vacio)
    ok(tool('mdj_clase_crear', archivo=p, paquete='Analisis', nombre='Servicio de Correo', estereotipo='actor'))
    ok(tool('mdj_clase_crear', archivo=p, paquete='Analisis', nombre='Interfaz Correo', estereotipo='boundary'))
    ok(tool('mdj_asociacion_crear', archivo=p, desde='Control Pedido', hacia='Interfaz Correo'))
    ok(tool('mdj_asociacion_crear', archivo=p, desde='Interfaz Correo', hacia='Servicio de Correo'))
    nota_de_entrada(p, 'cu_1_FB')
    # el control manda un aviso por la interfaz del correo (el modelo la asocia con el servicio, que no sale en la
    # secuencia) y el usuario sigue en la pantalla del pedido
    r = generar(p, 'cu_1_FB', BUSCAR + ELEGIR + [msj('ctrl', 'mail', 'enviarAviso(nombre)')] + CONFIRMAR,
                lifelines=LL + [{'clave': 'mail', 'tipo': 'Interfaz Correo'}])
    assert r['flujo'] == {'problemas': [], 'avisos': []}


def test_un_flujo_alterno_empieza_en_el_paso_donde_se_desvia(vacio):
    p = caso(vacio)
    nota_de_entrada(p, 'cu_1_FB')
    generar(p, 'cu_1_FB', BASICO)
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='secuencia', nombre='cu_1_FA1'))
    # sin existencia: se desvia al elegir el producto (paso 2), pero repite la busqueda (paso 1) y usa alt/else
    desvio = ELEGIR[:5] + [SIN_EXISTENCIA]
    r = generar(p, 'cu_1_FA1', BUSCAR + desvio)
    pr = r['flujo']['problemas']
    assert [(h['revision'], h['n']) for h in pr] == [('alternos', 1)]
    assert 'Repite 1 paso del flujo basico' in pr[0]['explicacion']
    assert 'los mensajes 1 a 5 son los 1 a 5 de cu_1_FB' in pr[0]['explicacion']
    assert 'el mensaje 6: elegirProducto(idProducto)' in pr[0]['explicacion']
    fragmento(p, 'cu_1_FA1', 'alt', 'existencia', ['sin existencia', 'else'], 10, 11)
    fr = [x for x in ok(tool('mdj_validar', archivo=p))['oose']['problemas'] if 'fragmento' in x]
    assert len(fr) == 1 and fr[0].startswith('cu_1_FA1: fragmento alt "existencia" [sin existencia] [else]')
    # desde el desvio: sin nada que reclamar; su primera pantalla es la del paso del basico donde empieza
    r = generar(p, 'cu_1_FA1', desvio)
    assert r['flujo'] == {'problemas': [], 'avisos': []}
    r = revisar(p)
    assert not hallazgos(r, 'alternos') and not hallazgos(r, 'alternos', 'avisos')
    assert not hallazgos(r, 'pantallas', 'avisos')


def test_hasta_desviarse_el_alterno_sigue_los_mensajes_del_basico(vacio):
    p = caso(vacio)
    nota_de_entrada(p, 'cu_1_FB')
    generar(p, 'cu_1_FB', BASICO)
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='secuencia', nombre='cu_1_FA1'))
    # el alterno consulta la existencia sin validar antes la eleccion, como si lo hiciera el basico
    r = generar(p, 'cu_1_FA1', ELEGIR[:2] + ELEGIR[3:5] + [SIN_EXISTENCIA])
    av = r['flujo']['avisos']
    assert [(h['revision'], h['n']) for h in av] == [('alternos', 3)]
    assert 'se salta validarEleccion(idProducto) (mensaje 8 de cu_1_FB)' in av[0]['explicacion']
    assert not r['flujo']['problemas']
    # un alterno que no muestra ningun desvio
    r = generar(p, 'cu_1_FA1', ELEGIR)
    assert [(h['revision'], h['n']) for h in r['flujo']['avisos']] == [('alternos', 1)]
    assert 'no muestra en que se desvia' in r['flujo']['avisos'][0]['explicacion']


def test_en_analisis_cada_secuencia_es_un_solo_camino(vacio):
    p = caso(vacio)
    nota_de_entrada(p, 'cu_1_FB')
    generar(p, 'cu_1_FB', BASICO)
    fragmento(p, 'cu_1_FB', 'loop', 'productos', ['por cada producto'], 12, 16)
    assert not [x for x in ok(tool('mdj_validar', archivo=p))['oose']['problemas'] if 'fragmento' in x]
    fragmento(p, 'cu_1_FB', 'opt', 'con existencia', ['hay existencia'], 9, 10)
    fr = [x for x in ok(tool('mdj_validar', archivo=p))['oose']['problemas'] if 'fragmento' in x]
    assert len(fr) == 1 and 'cu_1_FB: fragmento opt "con existencia" [hay existencia]' in fr[0]
    assert 'solo se usa loop' in fr[0]


def test_una_secuencia_de_diseno_si_usa_alt_y_quien_la_empieza_no_necesita_activacion(vacio):
    for n in ('Fachada', 'Gestor'):
        ok(tool('mdj_clase_crear', archivo=vacio, paquete='Analisis', nombre=n))
    ok(tool('mdj_asociacion_crear', archivo=vacio, desde='Fachada', hacia='Gestor'))
    generar(vacio, 'cu_1_FB', [msj('f', 'g', 'buscar(id)'), msj('g', 'f', 'resultado', True),
                               msj('f', 'g', 'guardar(resultado)'), msj('g', 'f', 'guardado', True)],
            lifelines=[{'clave': 'f', 'tipo': 'Fachada'}, {'clave': 'g', 'tipo': 'Gestor'}])
    fragmento(vacio, 'cu_1_FB', 'alt', 'resultado', ['encontrado', 'else'], 3, 4)
    oose = ok(tool('mdj_validar', archivo=vacio))['oose']
    assert not [x for x in oose['problemas'] if 'fragmento' in x]
    # la Fachada empieza la interaccion: nadie la llamo, asi que no tiene activacion de donde salir
    assert not [a for a in oose['avisos'] if 'sin activacion' in a]
    assert ok(tool('mdj_secuencia_revisar', archivo=vacio, metodos='no'))['resumen']['problemas'] == 0


def test_mensajes_contra_la_navegacion(vacio):
    p = caso(vacio)
    ok(tool('mdj_clase_crear', archivo=p, paquete='Analisis', nombre='Servicio de Correo', estereotipo='actor'))
    ok(tool('mdj_clase_crear', archivo=p, paquete='Analisis', nombre='Interfaz Correo', estereotipo='boundary'))
    ok(tool('mdj_asociacion_crear', archivo=p, desde='Control Pedido', hacia='Interfaz Correo'))
    ok(tool('mdj_asociacion_crear', archivo=p, desde='Servicio de Correo', hacia='Interfaz Correo'))  # al reves
    nota_de_entrada(p, 'cu_1_FB')
    generar(p, 'cu_1_FB', BASICO + [msj('res', 'usr', 'verResumen(total)'),
                                    msj('ctrl', 'mail', 'enviarConfirmacion(total)'),
                                    msj('mail', 'correo', 'enviarCorreo(total)')],
            lifelines=LL + [{'clave': 'mail', 'tipo': 'Interfaz Correo'},
                            {'clave': 'correo', 'tipo': 'Servicio de Correo'}])
    rel = [h['n'] for h in hallazgos(revisar(p), 'relacion', 'avisos')]
    # el control abre pantallas (11, 16) y la pantalla le muestra el resumen al usuario (17) sin flecha de regreso;
    # al servicio de correo (un actor secundario) si se le llama por la flecha
    assert rel == [19]
