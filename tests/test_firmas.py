# Comparacion de firmas: por cada metodo del diagrama que esta en el codigo se revisan sus parametros (cuantos, nombre y
# tipo, tambien genericos) y su retorno, con sobrecargas; y los constructores del diagrama (tambien privados, como el de
# un Singleton) se buscan entre los del codigo en todos los lenguajes. Antes solo se comparaba el nombre: aEntidad(dto)
# del diagrama contra aEntidad(DetalleDanioDTO dto, Long idUnidad) del codigo salia igual, y el constructor privado de
# un BO salia como faltante.
import os

import pytest

from apoyo import M, fuentes, guardar_json, ok, proyecto_vacio, tool
from test_correcciones_codigo import compilar_java


def op(nombre, params=(), ret=None, vis='public', estereotipo=None):
    """Operacion para modelo(): params es [(nombre, tipo)] o [(nombre, tipo, multiplicidad)]; sin ret no lleva
    parametro de retorno (como un constructor o un metodo void que dibuja StarUML)."""
    return {'nombre': nombre, 'params': params, 'ret': ret, 'vis': vis, 'estereotipo': estereotipo}


def modelo(path, clases):
    """Diagrama 'cu_1' con las clases dadas: {nombre: [op(...)]}."""
    guardar_json(proyecto_vacio(), path)
    doc = M.Doc(path)
    pk, dg = doc.find('Analisis'), doc.diagram('cu_1')
    creadas = []
    for nombre, ops in clases.items():
        c = {'_type': 'UMLClass', '_id': doc.new_id(), '_parent': M.ref(pk['_id']), 'name': nombre, 'operations': []}
        for o in ops:
            u = {'_type': 'UMLOperation', '_id': doc.new_id(), '_parent': M.ref(c['_id']), 'name': o['nombre'],
                 'visibility': o['vis'], 'parameters': []}
            if o['estereotipo']:
                u['stereotype'] = o['estereotipo']
            for p in o['params']:
                par = {'_type': 'UMLParameter', '_id': doc.new_id(), '_parent': M.ref(u['_id']), 'name': p[0], 'type': p[1]}
                if len(p) > 2:
                    par['multiplicity'] = p[2]
                u['parameters'].append(par)
            if o['ret']:
                u['parameters'].append({'_type': 'UMLParameter', '_id': doc.new_id(), '_parent': M.ref(u['_id']),
                                        'type': o['ret'], 'direction': 'return'})
            c['operations'].append(u)
        pk['ownedElements'].append(c)
        creadas.append(c)
    doc.reindex()
    for i, c in enumerate(creadas):
        M.vista_nueva(doc, dg, c, 40 + 260 * i, 100)
    doc.save(backup=False)
    return path


def comparar(path, codigo, lenguaje='auto'):
    return ok(tool('staruml_comparar_codigo', archivo=path, diagrama='cu_1', ruta_codigo=codigo, lenguaje=lenguaje))


def metodos(r, clase):
    return r['detalles_por_clase'][clase]['metodos']


# --- firma distinta ---

MAPPER_JAVA = '''
    import java.util.List;
    public final class DetalleMapper {
        private DetalleMapper() {}
        public static DetalleDTO aDTO(Detalle dano) { return null; }
        public static Detalle aEntidad(DetalleDTO dto, Long idUnidad) { return null; }
        public static List<DetalleDTO> aDTOLista(List<Detalle> danos) { return null; }
        public static long contar(List<Detalle> danos) { return 0; }
        public static Detalle buscar(Long idDano) { return null; }
    }'''


def test_firma_distinta_se_reporta(tmp_path):
    p = modelo(str(tmp_path / 'm.mdj'), {'DetalleMapper': [
        op('aDTO', [('detalleDanio', 'Detalle')], 'DetalleDTO'),
        op('aEntidad', [('dto', 'DetalleDTO')], 'Detalle'),
        op('aDTOLista', [('danos', 'List<Detalle>')], 'List<DetalleDTO>'),
        op('contar', [('danos', 'List<Detalle>')], 'int'),
        op('buscar', [('idDano', 'String')], 'Detalle')]})
    r = comparar(p, fuentes(str(tmp_path / 'src'), {'DetalleMapper.java': MAPPER_JAVA}))
    mt = metodos(r, 'DetalleMapper')
    assert mt['coincidentes'] == ['aDTOLista'] and mt['faltan_en_codigo'] == [] and mt['sobran_en_codigo'] == []
    assert {d['metodo']: d['diferencias'] for d in mt['discrepancias_firma']} == {
        'aDTO': ['parametro 1: detalleDanio en el diagrama y dano en el codigo'],
        'aEntidad': ['parametros: 1 en el diagrama y 2 en el codigo', 'solo en el codigo: idUnidad: Long'],
        'contar': ['retorno: int en el diagrama y long en el codigo'],
        'buscar': ['parametro 1 (idDano): String en el diagrama y Long en el codigo']}
    aentidad = next(d for d in mt['discrepancias_firma'] if d['metodo'] == 'aEntidad')
    assert aentidad['firma_uml'] == 'aEntidad(dto: DetalleDTO): Detalle'
    assert aentidad['firma_codigo'] == 'aEntidad(dto: DetalleDTO, idUnidad: Long): Detalle'
    # la clase cuenta 10, cada metodo 3 y uno con firma distinta la mitad: (10 + 3 + 4 * 1.5) / (10 + 5 * 3)
    assert r['porcentaje_sincronizacion'] == 76.0


def test_firma_igual_queda_al_100(tmp_path):
    p = modelo(str(tmp_path / 'm.mdj'), {'DetalleMapper': [
        op('aDTO', [('dano', 'Detalle')], 'DetalleDTO'),
        op('aEntidad', [('dto', 'DetalleDTO'), ('idUnidad', 'Long')], 'Detalle'),
        op('aDTOLista', [('danos', 'Detalle', '*')], 'List<DetalleDTO>'),  # la multiplicidad del parametro es la lista
        op('contar', [('danos', 'List<Detalle>')], 'long'),
        op('buscar', [('idDano', 'Long')], 'Detalle')]})
    r = comparar(p, fuentes(str(tmp_path / 'src'), {'DetalleMapper.java': MAPPER_JAVA}))
    mt = metodos(r, 'DetalleMapper')
    assert mt['discrepancias_firma'] == [] and len(mt['coincidentes']) == 5
    assert r['porcentaje_sincronizacion'] == 100.0


def test_sobrecargas_y_genericos(tmp_path):
    p = modelo(str(tmp_path / 'm.mdj'), {'Repositorio': [
        op('buscar', [('id', 'Long')], 'Cliente'),
        op('buscar', [('nombre', 'String')], 'List<Cliente>'),
        op('indexar', [('clientes', 'Map<Long, Cliente>')])]})
    # las sobrecargas en otro orden y el generico escrito sin espacio: es la misma firma
    bien = fuentes(str(tmp_path / 'bien'), {'Repositorio.java': '''
        import java.util.*;
        class Repositorio {
            List<Cliente> buscar(String nombre) { return null; }
            Cliente buscar(Long id) { return null; }
            void indexar(Map<Long,Cliente> clientes) {}
        }'''})
    r = comparar(p, bien)
    assert metodos(r, 'Repositorio')['coincidentes'] == ['buscar', 'buscar', 'indexar'] and r['porcentaje_sincronizacion'] == 100.0
    # falta una sobrecarga, sobra otra y el generico cambia de llave
    mal = fuentes(str(tmp_path / 'mal'), {'Repositorio.java': '''
        import java.util.*;
        class Repositorio {
            Cliente buscar(Long id) { return null; }
            Cliente buscar(String nombre, int limite) { return null; }
            void indexar(Map<String, Cliente> clientes) {}
        }'''})
    mt = metodos(comparar(p, mal), 'Repositorio')
    assert mt['coincidentes'] == ['buscar']
    # la otra sobrecarga del diagrama se empareja con la que sobra del codigo: es la mas parecida
    assert [(d['firma_uml'], d['firma_codigo']) for d in mt['discrepancias_firma']] == [
        ('buscar(nombre: String): List<Cliente>', 'buscar(nombre: String, limite: int): Cliente'),
        ('indexar(clientes: Map<Long,Cliente>): void', 'indexar(clientes: Map<String, Cliente>): void')]
    assert mt['discrepancias_firma'][1]['diferencias'] == [
        'parametro 1 (clientes): Map<Long,Cliente> en el diagrama y Map<String, Cliente> en el codigo']
    # con una sola del codigo, la que no tiene pareja falta y se nombra con su firma
    una = fuentes(str(tmp_path / 'una'), {'Repositorio.java': '''
        import java.util.*;
        class Repositorio {
            Cliente buscar(Long id) { return null; }
            Cliente buscar(Long id, String nombre, int limite) { return null; }
            void indexar(Map<Long, Cliente> clientes) {}
        }'''})
    mt = metodos(comparar(p, una), 'Repositorio')
    assert mt['coincidentes'] == ['buscar', 'indexar']
    assert len(mt['discrepancias_firma']) == 1 and mt['faltan_en_codigo'] == []
    sin = fuentes(str(tmp_path / 'sin'), {'Repositorio.java': '''
        import java.util.*;
        class Repositorio {
            Cliente buscar(Long id) { return null; }
            void indexar(Map<Long, Cliente> clientes) {}
            void guardar(Cliente c) {}
        }'''})
    mt = metodos(comparar(p, sin), 'Repositorio')
    assert mt['faltan_en_codigo'] == ['buscar(nombre: String): List<Cliente>'] and mt['sobran_en_codigo'] == ['guardar']


def test_sobrecarga_que_sobra_en_el_codigo_se_nombra_con_su_firma(tmp_path):
    p = modelo(str(tmp_path / 'm.mdj'), {'Repositorio': [op('buscar', [('id', 'Long')], 'Cliente')]})
    src = fuentes(str(tmp_path / 'src'), {'Repositorio.java': '''
        class Repositorio {
            Cliente buscar(Long id) { return null; }
            Cliente buscar(String rfc) { return null; }
        }'''})
    r = comparar(p, src)
    assert metodos(r, 'Repositorio')['sobran_en_codigo'] == ['buscar(rfc: String): Cliente']
    assert r['porcentaje_sincronizacion'] == 100.0  # lo que sobra no baja el porcentaje, como los atributos de mas


def test_sin_tipo_en_el_codigo_no_se_compara(tmp_path):
    """Python sin anotaciones y JavaScript no dicen el tipo ni el retorno: solo se revisan cantidad y nombres."""
    p = modelo(str(tmp_path / 'm.mdj'), {'Calculadora': [op('sumar', [('a', 'int'), ('b', 'int')], 'int')]})
    py = fuentes(str(tmp_path / 'py'), {'calc.py': '''
        class Calculadora:
            def sumar(self, a, b):
                return a + b'''})
    js = fuentes(str(tmp_path / 'js'), {'calc.js': 'export class Calculadora { sumar(a, b) { return a + b; } }'})
    for src in (py, js):
        assert comparar(p, src)['porcentaje_sincronizacion'] == 100.0
    mal = fuentes(str(tmp_path / 'mal'), {'calc.py': '''
        class Calculadora:
            def sumar(self, x, b, c):
                return x + b'''})
    assert metodos(comparar(p, mal), 'Calculadora')['discrepancias_firma'][0]['diferencias'] == [
        'parametros: 2 en el diagrama y 3 en el codigo', 'parametro 1: a en el diagrama y x en el codigo',
        'solo en el codigo: c: Object']


# --- constructores ---

BO_JAVA = '''
    public final class EquipoBO implements IEquipoBO {
        private static final EquipoBO instance = new EquipoBO();
        private EquipoBO() {}
        public static IEquipoBO getInstance() { return instance; }
    }'''


def test_constructor_privado_no_falta(tmp_path):
    p = modelo(str(tmp_path / 'm.mdj'), {'EquipoBO': [op('EquipoBO', vis='private'), op('getInstance', ret='IEquipoBO')]})
    r = comparar(p, fuentes(str(tmp_path / 'src'), {'EquipoBO.java': BO_JAVA}))
    mt = metodos(r, 'EquipoBO')
    assert mt['coincidentes'] == ['EquipoBO', 'getInstance'] and mt['faltan_en_codigo'] == []
    assert mt['sobran_en_codigo'] == [] and r['porcentaje_sincronizacion'] == 100.0


def test_constructor_implicito_y_constructor_que_no_esta(tmp_path):
    sin_constructor = fuentes(str(tmp_path / 'sin'), {'EquipoBO.java': '''
        public class EquipoBO { public static IEquipoBO getInstance() { return null; } }'''})
    # la clase sin constructor escrito tiene el implicito, sin parametros
    p = modelo(str(tmp_path / 'a.mdj'), {'EquipoBO': [op('EquipoBO'), op('getInstance', ret='IEquipoBO')]})
    assert comparar(p, sin_constructor)['porcentaje_sincronizacion'] == 100.0
    # uno con parametros no es el implicito: falta
    p = modelo(str(tmp_path / 'b.mdj'), {'EquipoBO': [op('EquipoBO', [('almacen', 'IAlmacen')], vis='private'),
                                                      op('getInstance', ret='IEquipoBO')]})
    assert metodos(comparar(p, sin_constructor), 'EquipoBO')['faltan_en_codigo'] == ['EquipoBO']
    # y contra el privado sin parametros es la misma operacion con otra firma
    mt = metodos(comparar(p, fuentes(str(tmp_path / 'src'), {'EquipoBO.java': BO_JAVA})), 'EquipoBO')
    assert mt['discrepancias_firma'] == [{
        'metodo': 'EquipoBO', 'constructor': True, 'firma_uml': 'EquipoBO(almacen: IAlmacen)', 'firma_codigo': 'EquipoBO()',
        'diferencias': ['parametros: 1 en el diagrama y 0 en el codigo', 'solo en el diagrama: almacen: IAlmacen']}]


def test_constructor_con_estereotipo_create(tmp_path):
    p = modelo(str(tmp_path / 'm.mdj'), {'Pedido': [op('crear', [('folio', 'String')], estereotipo='create')]})
    src = fuentes(str(tmp_path / 'src'), {'Pedido.java': 'class Pedido { Pedido(String folio) {} }'})
    assert comparar(p, src)['porcentaje_sincronizacion'] == 100.0


@pytest.mark.parametrize('archivo,bien,mal', [
    ('Cliente.java',
     'public class Cliente { private Cliente(String nombre, int edad) {} public String saludar() { return ""; } }',
     'public class Cliente { public Cliente(String nombre) {} public String saludar() { return ""; } }'),
    ('Cliente.cs',
     'public class Cliente { public Cliente(string nombre, int edad) : base() { } public string Saludar() => ""; }',
     'public class Cliente { public Cliente(string nombre) { } public string Saludar() => ""; }'),
    ('cliente.ts',
     "export class Cliente { private constructor(nombre: string, edad: number) {} saludar(): string { return ''; } }",
     "export class Cliente { constructor(nombre: string) {} saludar(): string { return ''; } }"),
    ('cliente.py',
     'class Cliente:\n    def __init__(self, nombre: str, edad: int):\n        self.nombre = nombre\n\n'
     '    def saludar(self) -> str:\n        return ""\n',
     'class Cliente:\n    def __init__(self, nombre: str):\n        self.nombre = nombre\n\n'
     '    def saludar(self) -> str:\n        return ""\n'),
    ('Cliente.kt',
     'class Cliente private constructor(val nombre: String, edad: Int) {\n    fun saludar(): String = ""\n}\n',
     'class Cliente(val nombre: String) {\n    fun saludar(): String = ""\n}\n'),
    ('cliente.go',
     'package p\ntype Cliente struct { Nombre string }\n'
     'func NewCliente(nombre string, edad int) *Cliente { return &Cliente{Nombre: nombre} }\n'
     'func (c *Cliente) Saludar() string { return "" }\n',
     'package p\ntype Cliente struct { Nombre string }\n'
     'func NewCliente(nombre string) *Cliente { return &Cliente{Nombre: nombre} }\n'
     'func (c *Cliente) Saludar() string { return "" }\n'),
])
def test_constructores_en_cada_lenguaje(tmp_path, archivo, bien, mal):
    p = modelo(str(tmp_path / 'm.mdj'), {'Cliente': [op('Cliente', [('nombre', 'String'), ('edad', 'int')]),
                                                     op('saludar', ret='String')]})
    r = comparar(p, fuentes(str(tmp_path / 'bien'), {archivo: bien}))
    assert metodos(r, 'Cliente')['coincidentes'] == ['Cliente', 'saludar'], r['detalles_por_clase']
    assert r['porcentaje_sincronizacion'] == 100.0
    mt = metodos(comparar(p, fuentes(str(tmp_path / 'mal'), {archivo: mal})), 'Cliente')
    assert mt['coincidentes'] == ['saludar'] and mt['faltan_en_codigo'] == []
    assert [d['metodo'] for d in mt['discrepancias_firma']] == ['Cliente'] and mt['discrepancias_firma'][0]['constructor']
    assert mt['discrepancias_firma'][0]['diferencias'][0] == 'parametros: 2 en el diagrama y 1 en el codigo'


def test_constructores_secundarios_de_kotlin_y_de_csharp_con_this(tmp_path):
    p = modelo(str(tmp_path / 'm.mdj'), {'Cliente': [op('Cliente', [('nombre', 'String')]),
                                                     op('Cliente', [('nombre', 'String'), ('edad', 'int')])]})
    kt = fuentes(str(tmp_path / 'kt'), {'Cliente.kt': '''
        class Cliente {
            constructor(nombre: String) : this(nombre, 0)
            constructor(nombre: String, edad: Int) { }
        }'''})
    cs = fuentes(str(tmp_path / 'cs'), {'Cliente.cs': '''
        public class Cliente {
            public Cliente(string nombre) : this(nombre, 0) { }
            public Cliente(string nombre, int edad) { }
        }'''})
    for src in (kt, cs):
        r = comparar(p, src)
        assert metodos(r, 'Cliente')['coincidentes'] == ['Cliente', 'Cliente'] and r['porcentaje_sincronizacion'] == 100.0


def test_mensaje_al_constructor_en_una_secuencia_esta_implementado(tmp_path):
    p = str(tmp_path / 's.mdj')
    guardar_json(proyecto_vacio(), p)
    doc = M.Doc(p)
    pk = doc.find('Analisis')
    for n, st in (('Control', 'control'), ('Equipo', 'entity')):
        pk['ownedElements'].append({'_type': 'UMLClass', '_id': doc.new_id(), '_parent': M.ref(pk['_id']), 'name': n,
                                    'stereotype': M.ref(doc.stereotype_id(st))})
    doc.reindex()
    M.generar_secuencia(doc, 'cu_1_FB', [{'clave': 'c', 'tipo': 'Control'}, {'clave': 'e', 'tipo': 'Equipo'}],
                        [{'de': 'c', 'a': 'e', 'nombre': 'Equipo(nombre)'}, {'de': 'c', 'a': 'e', 'nombre': 'guardar()'}])
    doc.save(backup=False)
    src = fuentes(str(tmp_path / 'src'), {'X.java': '''
        class Control { void usar() { Equipo e = new Equipo("x"); e.guardar(); } }
        class Equipo { Equipo(String nombre) {} void guardar() {} }'''})
    r = ok(tool('staruml_comparar_codigo', archivo=p, diagrama='cu_1_FB', ruta_codigo=src))
    assert [m['metodo_implementado_en_destino'] for m in r['mensajes']] == [True, True]
    assert r['porcentaje_sincronizacion'] == 100.0


# --- el codigo que se genera del diagrama trae sus constructores ---

@pytest.mark.parametrize('lenguaje,esperado', [
    ('java', ['private EquipoBO() {}', 'public Cliente(String nombre) {}']),
    ('csharp', ['private EquipoBO()', 'public Cliente(string nombre)']),
    ('typescript', ['private constructor() {', 'constructor(nombre: string) {']),
    ('python', ['def __init__(self, nombre: str) -> None:']),
])
def test_generar_constructores_del_diagrama_y_volver_al_100(tmp_path, lenguaje, esperado):
    p = modelo(str(tmp_path / 'm.mdj'), {
        'EquipoBO': [op('EquipoBO', vis='private'), op('getInstance', ret='EquipoBO')],
        'Cliente': [op('Cliente', [('nombre', 'String')]), op('saludar', ret='String')]})
    out = str(tmp_path / lenguaje)
    r = ok(tool('staruml_diagrama_a_codigo', archivo=p, diagrama='cu_1', lenguaje=lenguaje, carpeta_salida=out))
    texto = '\n'.join(open(os.path.join(out, f), encoding='utf-8').read() for f in r['archivos'])
    for e in esperado:
        assert e in texto, (lenguaje, texto)
    # el constructor no sale ademas como metodo (antes Java tenia un metodo equipoBO() y C# uno EquipoBO_())
    assert 'equipoBO(' not in texto and 'EquipoBO_(' not in texto and 'def EquipoBO' not in texto
    if lenguaje == 'java':
        compilado = compilar_java(out)
        assert compilado is None or compilado[0], compilado[1]
    cmp = comparar(p, out, lenguaje)
    assert cmp['porcentaje_sincronizacion'] == 100.0, (lenguaje, cmp['detalles_por_clase'])
