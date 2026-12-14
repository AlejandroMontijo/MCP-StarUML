# Carpetas de analisis y de diseno con el mismo nombre (se piden por ruta), el aviso de un alterno que empieza en una
# pantalla que abre el flujo basico y nombres de flujo con el acento aparte.
import unicodedata

from apoyo import M, ok, tool
from test_flujos import BASICO, ELEGIR, SIN_EXISTENCIA, caso, generar, msj, nota_de_entrada


def carpetas(path):
    ok(tool('mdj_paquete_crear', archivo=path, nombre='CU-01 Rentar', dentro_de='Analisis'))
    ok(tool('mdj_paquete_crear', archivo=path, nombre='Diseño'))
    ok(tool('mdj_paquete_crear', archivo=path, nombre='CU-01 Rentar', dentro_de='Diseño'))
    return path


def test_carpeta_de_diseno_que_se_llama_como_la_de_analisis_se_pide_por_ruta(vacio):
    p = carpetas(vacio)
    r = tool('mdj_diagrama_crear', archivo=p, tipo='clases', nombre='cu_1_diseno', dentro_de='CU-01 Rentar')
    assert 'es ambiguo' in r['error'] and 'en Model / Diseño' in r['error'] and 'Analisis/CU-01 Rentar' in r['error']
    for ruta in ('Diseño/CU-01 Rentar', 'Diseño / CU-01 Rentar', 'Model/Diseño/CU-01 Rentar'):
        ok(tool('mdj_diagrama_crear', archivo=p, tipo='clases', nombre='cu_1_diseno' + str(len(ruta)), dentro_de=ruta))
    ok(tool('mdj_clase_crear', archivo=p, paquete='Diseño/CU-01 Rentar', nombre='RentaBO'))
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='clases', nombre='cu_1', dentro_de='Analisis/CU-01 Rentar'))
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='clases', nombre='cu_1', dentro_de='Diseño/CU-01 Rentar'))
    doc = M.Doc(p)
    rutas = {M.ruta_de(doc, doc.parent[d['_id']]) for d in doc.diagrams() if d['name'].startswith('cu_1_diseno')}
    assert rutas == {'Model / Diseño / CU-01 Rentar'}
    assert M.ruta_de(doc, doc.find('UMLClass:RentaBO')['_id']) == 'Model / Diseño / CU-01 Rentar / RentaBO'
    # dos diagramas cu_1: por nombre es ambiguo; con la carpeta, cada uno
    try:
        doc.diagram('cu_1')
        assert False, 'cu_1 deberia ser ambiguo'
    except M.MdjError as e:
        assert 'Usa el id o la ruta con sus carpetas' in str(e)
    assert doc.diagram('Diseño/CU-01 Rentar/cu_1') is not doc.diagram('Analisis/CU-01 Rentar/cu_1')
    assert 'No encontre' in tool('mdj_clase_crear', archivo=p, paquete='Otra/CU-01 Rentar', nombre='X')['error']


def test_alterno_que_empieza_en_una_pantalla_del_basico_pide_la_nota_del_paso(vacio):
    p = caso(vacio)
    nota_de_entrada(p, 'cu_1_FB')
    generar(p, 'cu_1_FB', BASICO)
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='secuencia', nombre='cu_1_FA2'))
    # el usuario cancela en la pantalla del pedido, que el basico abre en el mensaje 11
    r = generar(p, 'cu_1_FA2', [msj('usr', 'ped', 'cancelar()'), msj('ped', 'ctrl', 'cancelar()'),
                                msj('ctrl', 'busq', 'mostrarBusqueda()')])
    av = r['flujo']['avisos']
    assert [(h['revision'], h['n']) for h in av] == [('pantallas', 1)]
    assert av[0]['explicacion'] == ('Usuario empieza en Pantalla Pedido, que en cu_1_FB abre el mensaje 11 '
                                    '(mostrarPedido(nombre, precio)), pero el diagrama no dice de que paso de cu_1_FB '
                                    'sale: pon al inicio una nota que lo diga')
    nota_de_entrada(p, 'cu_1_FA2')
    r = ok(tool('mdj_secuencia_revisar', archivo=p, metodos='no'))
    assert not [h for s in r['secuencias'] for h in s['avisos'] + s['problemas'] if h['revision'] == 'pantallas']


def test_flujo_basico_con_el_acento_aparte(vacio):
    p = caso(vacio)
    nota_de_entrada(p, 'cu_1_FB')
    generar(p, 'cu_1_FB', BASICO)
    doc = M.Doc(p)
    dg = doc.diagram('cu_1_FB')
    dg['name'] = unicodedata.normalize('NFD', 'Flujo básico')
    M.interaction_of(doc, dg)['name'] = 'Interaction1'  # que solo el nombre del diagrama diga que es el basico
    doc.save(force=True)
    ok(tool('mdj_diagrama_crear', archivo=p, tipo='secuencia', nombre='Flujo alterno 1'))
    # repite la busqueda: solo se ve si reconoce el basico
    r = generar(p, 'Flujo alterno 1', BASICO[:5] + ELEGIR[:5] + [SIN_EXISTENCIA])
    assert [h['revision'] for h in r['flujo']['problemas']] == ['alternos']
