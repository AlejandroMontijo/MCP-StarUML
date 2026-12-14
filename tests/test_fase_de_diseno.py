# Lo que salio al correr las pruebas con un modelo real que ya tiene su fase de diseno (CU-02): el Java de la capa de
# presentacion usa Swing y AWT sin importarlos, el de un Singleton cambiaba su getInstance de clase por el get de su
# campo (sin static y con el tipo de la clase en vez del de su interfaz) y no se podia rehacer una secuencia que
# StarUML guarda dentro de un subsistema (sin colaboracion: los roles de sus lifelines son atributos del subsistema).
from staruml_mcp import uml as U
from apoyo import M, guardar_json, ids_integros, ok, proyecto_vacio, tool
from test_correcciones_codigo import compilar_java


def clase(doc, pk, nombre, atributos=(), operaciones=(), tipo='UMLClass'):
    """atributos: [(nombre, tipo, de clase)]; operaciones: [(nombre, [(parametro, tipo)], retorno, de clase,
    visibilidad)]."""
    c = {'_type': tipo, '_id': doc.new_id(), '_parent': M.ref(pk['_id']), 'name': nombre}
    c['attributes'] = [dict({'_type': 'UMLAttribute', '_id': doc.new_id(), '_parent': M.ref(c['_id']), 'name': n,
                             'type': t, 'visibility': 'private'}, **({'isStatic': True} if estatico else {}))
                       for n, t, estatico in atributos]
    c['operations'] = []
    for n, params, ret, estatico, vis in operaciones:
        o = {'_type': 'UMLOperation', '_id': doc.new_id(), '_parent': M.ref(c['_id']), 'name': n, 'visibility': vis}
        if estatico:
            o['isStatic'] = True
        o['parameters'] = [{'_type': 'UMLParameter', '_id': doc.new_id(), '_parent': M.ref(o['_id']), 'name': p, 'type': t}
                           for p, t in params]
        if ret:
            o['parameters'].append({'_type': 'UMLParameter', '_id': doc.new_id(), '_parent': M.ref(o['_id']), 'type': ret,
                                    'direction': 'return'})
        c['operations'].append(o)
    pk['ownedElements'].append(c)
    doc.reindex()
    return c


def generar_java(path, carpeta):
    ok(tool('staruml_diagrama_a_codigo', archivo=path, diagrama='cu_1', lenguaje='java', carpeta_salida=str(carpeta)))
    return lambda nombre: open(carpeta / f'{nombre}.java', encoding='utf-8').read()


def test_java_de_la_capa_de_presentacion_importa_swing_y_awt(tmp_path):
    path = guardar_json(proyecto_vacio(), str(tmp_path / 'm.mdj'))
    doc = M.Doc(path)
    pk = doc.find('Analisis')
    coord = clase(doc, pk, 'CoordinadorAplicacion',
                  [('ventana', 'JFrame', False), ('pantallas', 'JPanel', False), ('tarjetas', 'CardLayout', False),
                   ('fondo', 'Color', False)],
                  [('alPresionar', [('boton', 'AbstractButton'), ('evento', 'ActionEvent')], None, False, 'public')])
    clase(doc, pk, 'Color', [('nombre', 'String', False)])  # una clase del modelo que no esta en el diagrama
    M.vista_nueva(doc, doc.diagram('cu_1'), coord, 40, 40)
    doc.save(backup=False)
    java = generar_java(path, tmp_path / 'java')('CoordinadorAplicacion')
    for imp in ('javax.swing.JFrame', 'javax.swing.JPanel', 'javax.swing.AbstractButton', 'java.awt.CardLayout',
                'java.awt.event.ActionEvent'):
        assert f'import {imp};' in java
    # Color es la del modelo, no la de AWT
    assert 'import java.awt.Color;' not in java
    otras = tmp_path / 'otras'
    otras.mkdir()
    (otras / 'Color.java').write_text('package modelo;\npublic class Color {}\n', encoding='utf-8')
    compilado = compilar_java(str(tmp_path / 'java'), str(otras))
    assert compilado is None or compilado[0], compilado[1]
    cmp = ok(tool('staruml_comparar_codigo', archivo=path, diagrama='cu_1', ruta_codigo=str(tmp_path / 'java'),
                  lenguaje='java'))
    assert cmp['porcentaje_sincronizacion'] == 100.0, cmp['detalles_por_clase']


def test_java_de_un_singleton_con_su_instancia_y_get_instance_de_clase(tmp_path):
    path = guardar_json(proyecto_vacio(), str(tmp_path / 'm.mdj'))
    doc = M.Doc(path)
    pk = doc.find('Analisis')
    iface = clase(doc, pk, 'IEquipoBO', operaciones=[
        ('buscarEquipos', [('nombre', 'String')], 'String', False, 'public'),
        ('porDefecto', [], 'IEquipoBO', True, 'public')], tipo='UMLInterface')
    bo = clase(doc, pk, 'EquipoBO', [('instance', 'EquipoBO', True), ('almacen', 'String', False)], [
        ('EquipoBO', [], None, False, 'private'), ('getInstance', [], 'IEquipoBO', True, 'public'),
        ('buscarEquipos', [('nombre', 'String')], 'String', False, 'public')])
    U.crear_relacion(doc, 'UMLInterfaceRealization', bo['_id'], iface['_id'])
    doc.reindex()
    for i, c in enumerate((iface, bo)):
        M.vista_nueva(doc, doc.diagram('cu_1'), c, 40 + 300 * i, 40)
    doc.save(backup=False)
    leer = generar_java(path, tmp_path / 'java')
    java = leer('EquipoBO')
    assert 'private static EquipoBO instance;' in java
    assert 'public static IEquipoBO getInstance() {' in java
    assert 'setInstance' not in java and 'porDefecto' not in java  # el de la interfaz es de clase: no se hereda
    assert 'private EquipoBO() {}' in java and 'public String getAlmacen()' in java
    assert 'static IEquipoBO porDefecto() { return null; }' in leer('IEquipoBO')
    compilado = compilar_java(str(tmp_path / 'java'))
    assert compilado is None or compilado[0], compilado[1]
    cmp = ok(tool('staruml_comparar_codigo', archivo=path, diagrama='cu_1', ruta_codigo=str(tmp_path / 'java'),
                  lenguaje='java'))
    assert cmp['porcentaje_sincronizacion'] == 100.0, cmp['detalles_por_clase']
    assert cmp['detalles_por_clase']['EquipoBO']['metodos']['discrepancias_firma'] == []


def test_rehacer_una_secuencia_que_esta_dentro_de_un_subsistema(vacio):
    for n in ('Fachada', 'Gestor'):
        ok(tool('mdj_clase_crear', archivo=vacio, paquete='Analisis', nombre=n))
    ok(tool('mdj_asociacion_crear', archivo=vacio, desde='Fachada', hacia='Gestor'))
    ok(tool('mdj_diagrama_crear', archivo=vacio, tipo='secuencia', nombre='Secuencia buscar', dentro_de='Analisis'))
    # como la guarda StarUML si el diagrama se crea en el subsistema: la interaccion directo en el y los roles de las
    # lifelines entre sus atributos. El subsistema tiene ademas un atributo propio con el tipo de una clase
    doc = M.Doc(vacio)
    pk = doc.find('Analisis')
    sub = {'_type': 'UMLSubsystem', '_id': doc.new_id(), '_parent': M.ref(pk['_id']), 'name': 'subsistemaPedidos'}
    pk['ownedElements'].append(sub)
    fachada, gestor = (doc.find(n, types=('UMLClass',)) for n in ('Fachada', 'Gestor'))
    it = M.interaction_of(doc, doc.diagram('Secuencia buscar'))
    colab = doc.ids[doc.parent[it['_id']]]
    pk['ownedElements'].remove(colab)
    it['_parent'] = M.ref(sub['_id'])
    propio = {'_type': 'UMLAttribute', '_id': doc.new_id(), '_parent': M.ref(sub['_id']), 'name': 'respaldo',
              'type': M.ref(gestor['_id'])}
    rol = {'_type': 'UMLAttribute', '_id': doc.new_id(), '_parent': M.ref(sub['_id']), 'name': 'f',
           'type': M.ref(fachada['_id'])}
    sub.update({'attributes': [propio, rol], 'ownedElements': [it]})
    it['participants'] = [{'_type': 'UMLLifeline', '_id': doc.new_id(), '_parent': M.ref(it['_id']),
                           'represent': M.ref(rol['_id'])}]
    doc.reindex()
    doc.save(backup=False)
    r = ok(tool('mdj_secuencia_generar', archivo=vacio, diagrama='Secuencia buscar',
                lifelines=[{'clave': 'f', 'tipo': 'Fachada'}, {'clave': 'g', 'tipo': 'Gestor'}],
                mensajes=[{'de': 'f', 'a': 'g', 'nombre': 'buscar(id)'},
                          {'de': 'g', 'a': 'f', 'nombre': 'resultado', 'reply': True}]))
    assert r['mensajes'] == 2 and r['lifelines'] == 2
    doc = M.Doc(vacio)
    sub = doc.find('subsistemaPedidos', types=('UMLSubsystem',))
    # el rol que ya tenia la Fachada se reusa; el atributo propio no se toma como rol ni se renombra
    assert [(a['name'], doc.name_of(a['type']['$ref'])) for a in sub['attributes']] == [
        ('respaldo', 'Gestor'), ('f', 'Fachada'), ('g', 'Gestor')]
    it = M.interaction_of(doc, doc.diagram('Secuencia buscar'))
    assert doc.parent[it['_id']] == sub['_id']  # sigue en el subsistema, sin una colaboracion nueva
    assert {doc.ids[ll['represent']['$ref']]['name'] for ll in it['participants']} == {'f', 'g'}
    assert ids_integros(vacio)
    # el rol de una lifeline no cuenta como atributo repetido del subsistema
    assert ok(tool('mdj_validar', archivo=vacio))['modelo']['problemas'] == []
