# mdj_secuencia_generar con todo lo que tiene una secuencia real: mensajes ligados a la operacion de su destino,
# lifelines de diseno sin icono, fragmentos alt/else con mensajes en cada rama (y anidados) y notas junto a un mensaje.
import os

from apoyo import M, ok, tool
from staruml_mcp import coherencia as CO


def _modelo(tmp_path):
    p = str(tmp_path / 'sec.mdj')
    ok(tool('mdj_proyecto_crear', archivo=p))
    ok(tool('mdj_paquete_crear', archivo=p, nombre='Diseño'))
    ok(tool('mdj_clase_crear', archivo=p, paquete='Diseño', nombre='FrmRegistro', estereotipo='boundary'))
    for n in ('GestorMantenimiento', 'TrabajoBO'):
        ok(tool('mdj_clase_crear', archivo=p, paquete='Diseño', nombre=n))
    ok(tool('mdj_elemento_crear', archivo=p, tipo='UMLInterface', nombre='ISubsistema', dentro_de='Diseño'))
    ok(tool('mdj_operaciones', archivo=p, clase='ISubsistema', operaciones=['+registrar(lista: String[*]): boolean']))
    ok(tool('mdj_operaciones', archivo=p, clase='GestorMantenimiento',
            operaciones=['+registrar(pendientes: String[*]): boolean', '+revisar()']))
    ok(tool('mdj_operaciones', archivo=p, clase='TrabajoBO',
            operaciones=['+registrarTrabajo(detalle: String)', '+descartar(detalle: String, motivo: String)']))
    for a, b in (('FrmRegistro', 'ISubsistema'), ('ISubsistema', 'GestorMantenimiento'),
                 ('GestorMantenimiento', 'TrabajoBO')):
        ok(tool('mdj_asociacion_crear', archivo=p, desde=a, hacia=b))
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='secuencia', nombre='Registrar', dentro_de='Diseño'))
    return p


LL = [{'clave': 'f', 'tipo': 'FrmRegistro'}, {'clave': 'i', 'tipo': 'ISubsistema'},
      {'clave': 'g', 'tipo': 'GestorMantenimiento'}, {'clave': 't', 'tipo': 'TrabajoBO'}]
MS = [{'de': 'f', 'a': 'i', 'nombre': 'registrar(pendientes)'},
      {'de': 'i', 'a': 'g', 'nombre': 'registrar(pendientes)'},
      {'de': 'g', 'a': 't', 'nombre': 'registrarTrabajo(detalle)'},       # 3: rama [completo]
      {'de': 't', 'a': 'g', 'nombre': 'ok', 'reply': True},
      {'de': 'g', 'a': 't', 'nombre': 'descartar(detalle, motivo)'},      # 5: rama else
      {'de': 't', 'a': 'g', 'nombre': 'ok', 'reply': True},
      {'de': 'g', 'a': 'i', 'nombre': 'true', 'reply': True},
      {'de': 'i', 'a': 'f', 'nombre': 'true', 'reply': True}]
ALT = {'operador': 'alt', 'desde': 3, 'hasta': 6,
       'operandos': [{'guarda': 'detalle completo', 'desde': 3}, {'guarda': 'else', 'desde': 5}]}


def _generar(p, **kw):
    return ok(tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar', lifelines=LL, mensajes=MS, **kw))


def _vistas(doc, tipo):
    return [v for v in doc.diagram('Registrar')['ownedViews'] if v['_type'] == tipo]


def _y_de(doc):
    """y de cada mensaje, en el orden de la interaccion."""
    it = M.interaction_of(doc, doc.diagram('Registrar'))
    ys = {v['model']['$ref']: float(v['points'].split(';')[0].split(':')[1]) for v in _vistas(doc, 'UMLSeqMessageView')}
    return [ys[m['_id']] for m in it['messages']]


def test_mensajes_ligados_a_la_operacion_de_su_destino(tmp_path):
    p = _modelo(tmp_path)
    r = _generar(p)
    assert r['mensajes_ligados'] == 4
    doc = M.Doc(p)
    it = M.interaction_of(doc, doc.diagram('Registrar'))
    firmas = [(doc.ids[m['signature']['$ref']]['name'], doc.ids[doc.parent[m['signature']['$ref']]]['name'],
               m['arguments']) if m.get('signature') else None for m in it['messages']]
    assert firmas[:3] == [('registrar', 'ISubsistema', 'pendientes'), ('registrar', 'GestorMantenimiento', 'pendientes'),
                          ('registrarTrabajo', 'TrabajoBO', 'detalle')]
    assert firmas[4] == ('descartar', 'TrabajoBO', 'detalle, motivo')
    assert firmas[3] is None and firmas[6] is None  # las respuestas no se ligan
    ligadas = {m['_id'] for m in it['messages'] if m.get('signature')}
    assert all(v.get('showType') is False for v in _vistas(doc, 'UMLSeqMessageView') if v['model']['$ref'] in ligadas)
    # con otro numero de argumentos no se liga a nada
    ms = [dict(MS[0], nombre='registrar(pendientes, extra)')] + MS[1:]
    ok(tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar', lifelines=LL, mensajes=ms))
    doc = M.Doc(p)
    assert 'signature' not in M.interaction_of(doc, doc.diagram('Registrar'))['messages'][0]


def test_operacion_heredada_de_la_interfaz_que_realiza(tmp_path):
    p = _modelo(tmp_path)
    ok(tool('mdj_clase_crear', archivo=p, paquete='Diseño', nombre='Fachada'))
    ok(tool('mdj_relacion_crear', archivo=p, tipo='UMLInterfaceRealization', origen='Fachada', destino='ISubsistema'))
    ll = [dict(LL[0]), {'clave': 'i', 'tipo': 'Fachada'}]
    ok(tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar', lifelines=ll, mensajes=[MS[0], MS[-1]]))
    doc = M.Doc(p)
    m = M.interaction_of(doc, doc.diagram('Registrar'))['messages'][0]
    assert doc.ids[doc.parent[m['signature']['$ref']]]['name'] == 'ISubsistema'


def test_lifelines_de_diseno_sin_icono_y_de_analisis_con_icono(tmp_path):
    p = _modelo(tmp_path)
    _generar(p)
    doc = M.Doc(p)
    for v in _vistas(doc, 'UMLSeqLifelineView'):
        tipo = doc.ids[doc.ids[doc.ids[v['model']['$ref']]['represent']['$ref']]['type']['$ref']]
        comp, linea = doc.ids[v['nameCompartment']['$ref']], doc.ids[v['linePart']['$ref']]
        assert linea['top'] + linea['height'] == v['top'] + v['height']
        if tipo['name'] == 'FrmRegistro':
            assert v['stereotypeDisplay'] == 'icon' and (comp['top'], comp['height'], linea['top']) == (80, 25, 106)
        else:
            assert 'stereotypeDisplay' not in v and (comp['top'], comp['height'], linea['top']) == (40, 40, 81)
            assert doc.ids[comp['nameLabel']['$ref']]['top'] == 47


def test_alt_con_mensajes_en_la_rama_else(tmp_path):
    p = _modelo(tmp_path)
    r = _generar(p, fragmentos=[ALT])
    doc = M.Doc(p)
    fr = doc.ids[r['fragmentos'][0]]
    assert fr['interactionOperator'] == 'alt' and [o['guard'] for o in fr['operands']] == ['detalle completo', 'else']
    fv = _vistas(doc, 'UMLCombinedFragmentView')[0]
    ops = doc.ids[fv['operandCompartment']['$ref']]['subViews']
    ys = _y_de(doc)
    # cada rama encierra sus mensajes, con lugar arriba para la cabecera y la guarda
    assert ops[0]['top'] < ys[2] - 16 and ys[3] < ops[0]['top'] + ops[0]['height'] <= ops[1]['top']
    assert ops[1]['top'] < ys[4] - 16 and ys[5] < ops[1]['top'] + ops[1]['height']
    assert fv['top'] + 20 <= ops[0]['top'] and ys[1] < fv['top'] and fv['top'] + fv['height'] < ys[6]
    # las respuestas regresan a quien llamo en cada rama: sin problemas de replies
    rev = ok(tool('mdj_secuencia_revisar', archivo=p, metodos='todos'))
    assert [h for s in rev['secuencias'] for h in s['problemas'] if h['revision'] == 'replies'] == []
    assert [h for s in rev['secuencias'] for h in s['avisos'] if 'activaci' in h['explicacion']] == []
    _, ubic = CO._fragmentos(doc.diagram('Registrar'), M.interaction_of(doc, doc.diagram('Registrar')))
    it = M.interaction_of(doc, doc.diagram('Registrar'))
    en = [ubic[m['_id']].get(fr['_id']) for m in it['messages']]
    assert en == [None, None, fr['operands'][0]['_id'], fr['operands'][0]['_id'],
                  fr['operands'][1]['_id'], fr['operands'][1]['_id'], None, None]
    # la activacion del gestor (mensaje 2) sigue en la rama else hasta su respuesta
    act = {v['model']['$ref']: doc.ids[v['activation']['$ref']] for v in _vistas(doc, 'UMLSeqMessageView')}
    a2 = act[it['messages'][1]['_id']]
    assert a2['top'] + a2['height'] >= ys[6] - 1
    # volver a generar no repite el fragmento
    _generar(p, fragmentos=[ALT])
    doc = M.Doc(p)
    assert len(_vistas(doc, 'UMLCombinedFragmentView')) == 1
    assert len([f for f in M.interaction_of(doc, doc.diagram('Registrar'))['fragments']
                if f['_type'] == 'UMLCombinedFragment']) == 1


def test_fragmentos_anidados(tmp_path):
    p = _modelo(tmp_path)
    loop = {'operador': 'loop', 'desde': 3, 'hasta': 4, 'guarda': 'por cada detalle'}
    opt = {'operador': 'opt', 'desde': 2, 'hasta': 7, 'guarda': 'hay pendientes'}
    r = _generar(p, fragmentos=[opt, ALT, loop])
    doc = M.Doc(p)
    caja = {doc.ids[v['model']['$ref']]['interactionOperator']: v for v in _vistas(doc, 'UMLCombinedFragmentView')}
    assert len(r['fragmentos']) == 3

    def dentro(a, b):
        return (b['left'] < a['left'] and a['left'] + a['width'] < b['left'] + b['width'] and
                b['top'] < a['top'] and a['top'] + a['height'] < b['top'] + b['height'])
    assert dentro(caja['loop'], caja['alt']) and dentro(caja['alt'], caja['opt'])
    # el loop queda en la primera rama del alt
    ops = doc.ids[caja['alt']['operandCompartment']['$ref']]['subViews']
    assert caja['loop']['top'] + caja['loop']['height'] <= ops[0]['top'] + ops[0]['height']
    # el orden en que se dibujan: de afuera hacia adentro (lo de adentro queda encima)
    orden = [doc.ids[v['model']['$ref']]['interactionOperator'] for v in _vistas(doc, 'UMLCombinedFragmentView')]
    assert orden == ['opt', 'alt', 'loop']
    assert M.reglas_oose(doc, 'control_entidad')['problemas'] == []


def test_fragmentos_que_se_cruzan_o_cambian_de_rama(tmp_path):
    p = _modelo(tmp_path)
    e = tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar', lifelines=LL, mensajes=MS,
             fragmentos=[ALT, {'operador': 'loop', 'desde': 2, 'hasta': 4}])
    assert 'se cruzan' in e['error']
    e = tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar', lifelines=LL, mensajes=MS,
             fragmentos=[ALT, {'operador': 'loop', 'desde': 4, 'hasta': 5}])
    assert 'pasa de un operando' in e['error']
    e = tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar', lifelines=LL, mensajes=MS,
             fragmentos=[dict(ALT, operandos=[{'guarda': 'a', 'desde': 3}, {'guarda': 'b', 'desde': 9}])])
    assert 'sin pasar de hasta' in e['error']
    assert not os.path.exists(p + '.tmp')


def test_notas_junto_a_un_mensaje(tmp_path):
    p = _modelo(tmp_path)
    notas = [{'texto': 'Viene del paso 4 del flujo basico', 'antes': 1},
             {'texto': 'Se repite por cada detalle', 'antes': 3},
             {'texto': 'Fin del flujo', 'despues': 8}]
    r = _generar(p, fragmentos=[ALT], notas=notas)
    assert r['notas'] == 3
    doc = M.Doc(p)
    ys = _y_de(doc)
    nv = {v['text']: v for v in _vistas(doc, 'UMLNoteView')}
    assert len(nv) == 3
    n1, n3, nf = nv[notas[0]['texto']], nv[notas[1]['texto']], nv['Fin del flujo']
    assert n1['top'] + n1['height'] < ys[0] - 16
    # la del mensaje 3 queda arriba de la cabecera del alt y abajo del mensaje 2
    fv = _vistas(doc, 'UMLCombinedFragmentView')[0]
    assert ys[1] < n3['top'] and n3['top'] + n3['height'] < fv['top']
    assert nf['top'] > ys[7]
    marco = _vistas(doc, 'UMLFrameView')
    if marco:
        assert nf['top'] + nf['height'] < marco[0]['top'] + marco[0]['height']
    # volver a generar con las mismas notas no las repite
    _generar(p, fragmentos=[ALT], notas=notas)
    assert len(_vistas(M.Doc(p), 'UMLNoteView')) == 3


def test_mdj_fragmento_con_operandos_reparte_los_mensajes(tmp_path):
    p = _modelo(tmp_path)
    _generar(p)
    r = ok(tool('mdj_fragmento', archivo=p, diagrama='Registrar', operador='alt', desde=3, hasta=6,
                operandos=ALT['operandos']))
    doc = M.Doc(p)
    it = M.interaction_of(doc, doc.diagram('Registrar'))
    _, ubic = CO._fragmentos(doc.diagram('Registrar'), it)
    ops = r['operandos']
    assert [ubic[m['_id']].get(r['fragmento']) for m in it['messages'][2:6]] == [ops[0], ops[0], ops[1], ops[1]]
    assert 'sin pasar de 6' in tool('mdj_fragmento', archivo=p, diagrama='Registrar', operador='alt', desde=3,
                                    hasta=6, operandos=[{'desde': 3}, {'desde': 7}])['error']


def test_secuencia_en_un_subsistema_y_otra_en_la_colaboracion_que_ya_existe(tmp_path):
    p = _modelo(tmp_path)
    ok(tool('mdj_elemento_crear', archivo=p, tipo='UMLSubsystem', nombre='Mantenimiento', dentro_de='Diseño'))
    # en un subsistema la interaccion va directo en el y los roles son atributos suyos (asi lo hace StarUML)
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='secuencia', nombre='Registrar trabajo', dentro_de='Mantenimiento'))
    ok(tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar trabajo', lifelines=LL[1:], mensajes=MS[1:7]))
    doc = M.Doc(p)
    sub = doc.find('UMLSubsystem:Mantenimiento')
    it = M.interaction_of(doc, doc.diagram('Registrar trabajo'))
    assert doc.parent[it['_id']] == sub['_id']
    assert [a['name'] for a in sub['attributes']] == ['i', 'g', 't']
    assert not [o for o in doc.ids.values() if o and o['_type'] == 'UMLCollaboration' and doc.parent.get(o['_id']) == sub['_id']]
    # en la colaboracion del primer diagrama: otra interaccion que comparte sus roles
    doc = M.Doc(p)
    colab = doc.ids[doc.parent[M.interaction_of(doc, doc.diagram('Registrar'))['_id']]]
    assert colab['_type'] == 'UMLCollaboration'
    ok(tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar', lifelines=LL, mensajes=MS))
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='secuencia', nombre='Registrar alterno', dentro_de=colab['_id']))
    ok(tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar alterno', lifelines=LL[:2], mensajes=[MS[0], MS[-1]]))
    doc = M.Doc(p)
    colab = doc.ids[colab['_id']]
    assert [o['name'] for o in colab['ownedElements'] if o['_type'] == 'UMLInteraction'] == ['Registrar', 'Registrar alterno']
    assert [a['name'] for a in colab['attributes']] == ['f', 'i', 'g', 't']
    v = ok(tool('mdj_validar', archivo=p))
    assert (v['n_duplicados'], v['n_colgantes'], v['n_parent_mismatch'], v['metamodelo']) == (0, 0, 0, [])


def _centros(doc):
    out = {}
    for v in _vistas(doc, 'UMLSeqLifelineView'):
        tipo = doc.ids[doc.ids[doc.ids[v['model']['$ref']]['represent']['$ref']]['type']['$ref']]
        out[tipo['name']] = v['left'] + v['width'] / 2
    return out


def test_fragmento_empieza_a_la_derecha_de_quien_solo_llama(tmp_path):
    p = _modelo(tmp_path)
    loop = {'operador': 'loop', 'desde': 3, 'hasta': 4, 'guarda': 'por cada detalle'}
    _generar(p, fragmentos=[ALT, loop])
    doc = M.Doc(p)
    g = _centros(doc)['GestorMantenimiento']
    caja = {doc.ids[v['model']['$ref']]['interactionOperator']: v for v in _vistas(doc, 'UMLCombinedFragmentView')}
    # el gestor solo llama y recibe respuestas dentro del alt: la cabecera y las guardas no quedan sobre su activacion
    assert g + 7 < caja['alt']['left'] < caja['loop']['left'] - 10
    # y aun asi cada mensaje queda en su operando
    it = M.interaction_of(doc, doc.diagram('Registrar'))
    _, ubic = CO._fragmentos(doc.diagram('Registrar'), it)
    fr = doc.ids[caja['alt']['model']['$ref']]
    assert [ubic[m['_id']].get(fr['_id']) for m in it['messages'][2:6]] == \
        [fr['operands'][0]['_id']] * 2 + [fr['operands'][1]['_id']] * 2
    # la guarda queda arriba de la etiqueta del primer mensaje
    ys = _y_de(doc)
    ops = doc.ids[caja['loop']['operandCompartment']['$ref']]['subViews']
    assert ops[0]['top'] + 13 + 3 <= ys[2] - 16


def test_nota_no_tapa_una_activacion(tmp_path):
    p = _modelo(tmp_path)
    texto = 'Una nota larga que cruzaria varias lifelines si se pusiera junto al mensaje sin revisar nada'
    _generar(p, notas=[{'texto': texto, 'antes': 3, 'ancho': 300}])
    doc = M.Doc(p)
    n = next(v for v in _vistas(doc, 'UMLNoteView') if v['text'] == texto)
    for v in _vistas(doc, 'UMLSeqMessageView'):
        a = doc.ids[v['activation']['$ref']]
        if a.get('visible') is False:
            continue
        assert not (a['left'] < n['left'] + n['width'] and a['left'] + a['width'] > n['left'] and
                    a['top'] < n['top'] + n['height'] and a['top'] + a['height'] > n['top']), v['_id']
    # cabe en el marco
    marco = _vistas(doc, 'UMLFrameView')
    if marco:
        assert n['left'] + n['width'] <= marco[0]['left'] + marco[0]['width']
    # alto con margen: 13 px por renglon
    assert n['height'] >= M.lineas_nota(texto, 300 - 24) * 13 + 16


def test_mensaje_sin_argumentos_no_guarda_arguments(tmp_path):
    p = _modelo(tmp_path)
    ms = MS[:2] + [{'de': 'g', 'a': 'g', 'nombre': 'revisar()'}] + MS[6:]
    ok(tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar', lifelines=LL, mensajes=ms))
    doc = M.Doc(p)
    m = M.interaction_of(doc, doc.diagram('Registrar'))['messages'][2]
    assert doc.ids[m['signature']['$ref']]['name'] == 'revisar' and 'arguments' not in m


MS_ERROR = [{'de': 'f', 'a': 'i', 'nombre': 'registrar(pendientes)'},
            {'de': 'i', 'a': 'g', 'nombre': 'registrar(pendientes)'},
            {'de': 'g', 'a': 't', 'nombre': 'registrarTrabajo(detalle)'},
            {'de': 't', 'a': 'g', 'nombre': 'ok', 'reply': True},
            {'de': 'g', 'a': 'i', 'nombre': 'NegocioException', 'reply': True},   # 5: rama de error
            {'de': 'i', 'a': 'f', 'nombre': 'NegocioException', 'reply': True},
            {'de': 'g', 'a': 'g', 'nombre': 'revisar()'},                         # 7: rama else
            {'de': 'g', 'a': 'i', 'nombre': 'true', 'reply': True},
            {'de': 'i', 'a': 'f', 'nombre': 'true', 'reply': True}]
ALT_ERROR = {'operador': 'alt', 'desde': 5, 'hasta': 9,
             'operandos': [{'guarda': 'sin mantenimiento abierto', 'desde': 5}, {'guarda': 'else', 'desde': 7}]}


def test_alt_que_solo_regresa_a_la_pantalla_empieza_a_su_derecha_como_en_staruml(tmp_path):
    # como guardarTrabajo del CU-02: dentro del alt la pantalla (a la izquierda) solo recibe respuestas
    p = _modelo(tmp_path)
    ok(tool('mdj_secuencia_generar', archivo=p, diagrama='Registrar', lifelines=LL, mensajes=MS_ERROR,
            fragmentos=[ALT_ERROR]))
    doc = M.Doc(p)
    f = _centros(doc)['FrmRegistro']
    fv = _vistas(doc, 'UMLCombinedFragmentView')[0]
    assert fv['left'] == round(f + 10)  # StarUML: 10 a la derecha del centro de quien solo llama
    comp = doc.ids[fv['operandCompartment']['$ref']]
    assert comp['top'] == fv['top'] + 23
    # cada operando trae su guarda donde la pone StarUML
    for ov, g in zip(comp['subViews'], ['sin mantenimiento abierto', 'else']):
        lab = doc.ids[ov['guardLabel']['$ref']]
        assert (lab['text'], lab['left'], lab['top']) == (f'[{g}]', ov['left'] + 20, ov['top'] + 15)
    v = ok(tool('mdj_validar', archivo=p))
    assert (v['n_colgantes'], v['metamodelo']) == (0, [])


def test_guarda_no_se_encima_con_la_etiqueta_de_un_mensaje_hacia_la_derecha(tmp_path):
    p = _modelo(tmp_path)
    loop = {'operador': 'loop', 'desde': 3, 'hasta': 4, 'guarda': 'por cada detalle atendido del mantenimiento'}
    _generar(p, fragmentos=[loop])
    doc = M.Doc(p)
    fv = _vistas(doc, 'UMLCombinedFragmentView')[0]
    ov = doc.ids[fv['operandCompartment']['$ref']]['subViews'][0]
    lab = doc.ids[ov['guardLabel']['$ref']]
    it = M.interaction_of(doc, doc.diagram('Registrar'))
    m3 = next(v for v in _vistas(doc, 'UMLSeqMessageView') if v['model']['$ref'] == it['messages'][2]['_id'])
    etq = doc.ids[m3['nameLabel']['$ref']]
    se_cruzan_en_x = lab['left'] < etq['left'] + etq['width'] and etq['left'] < lab['left'] + lab['width']
    assert not se_cruzan_en_x or lab['top'] + lab['height'] + 3 <= etq['top']


def test_nota_dentro_de_un_fragmento_queda_dentro_de_su_borde_y_cruza_pocas_lineas(tmp_path):
    p = _modelo(tmp_path)
    loop = {'operador': 'loop', 'desde': 3, 'hasta': 6, 'guarda': 'por cada detalle'}
    ancha = 'Una nota ancha que no deberia cruzar varias lineas de vida si hay un hueco donde quepa mejor'
    _generar(p, fragmentos=[loop], notas=[{'texto': 'Por cada detalle se registra el trabajo.', 'antes': 4, 'ancho': 160},
                                          {'texto': ancha, 'antes': 7, 'ancho': 300}])
    doc = M.Doc(p)
    fv = _vistas(doc, 'UMLCombinedFragmentView')[0]
    nv = {v['text']: v for v in _vistas(doc, 'UMLNoteView')}
    n = nv['Por cada detalle se registra el trabajo.']
    assert n['left'] >= fv['left'] + 10 and fv['top'] < n['top'] < fv['top'] + fv['height']
    centros = _centros(doc).values()
    cruza = [c for c in centros if nv[ancha]['left'] < c < nv[ancha]['left'] + nv[ancha]['width']]
    assert len(cruza) <= 1
