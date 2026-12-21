"""Consultas paginadas del visor: SQLite limita filas; Tk no consulta la BD."""
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
import math
import sqlite3
from threading import Event

from conxml.boveda import MESES, MESES_LARGOS
from conxml.catalog.db import Catalogo, _COLUMNAS
from conxml.catalog import filas_visor as formato
from conxml.cfdi import catalogos

TAM_PAGINA = 150
CAMPOS_C = tuple(_COLUMNAS.split(', '))
CAMPOS_P = ('id', 'comprobante_uuid', 'fecha_pago', 'forma_pago', 'moneda', 'monto',
            'tipo_cambio', 'num_operacion', 'rfc_emisor_cta_ord', 'cta_ordenante', 'cta_beneficiario')
CAMPOS_D = ('id', 'pago_id', 'uuid_doc', 'moneda', 'num_parcialidad', 'imp_saldo_ant',
            'imp_pagado', 'imp_saldo_insoluto', 'serie', 'folio')


class ConsultaCancelada(Exception):
    """La lectura dejó de corresponder a la búsqueda del usuario."""


def fecha(valor):
    for patron in ('%d/%m/%y', '%d/%m/%Y', '%Y-%m-%d', '%Y-%m-%dT%H:%M'):
        try:
            return datetime.strptime(valor.strip(), patron).date().isoformat()
        except (ValueError, TypeError, AttributeError):
            pass
    return None


def numero(valor):
    try:
        valor = float(str(valor or '').strip().replace(',', '').replace('$', ''))
        return valor if math.isfinite(valor) else None
    except ValueError:
        return None


@dataclass(frozen=True)
class ConsultaVisor:
    cliente: str | None
    modo: str
    vista: str = 'conciliacion'
    criterio: str = 'UUID'
    texto: str = ''
    desde: str = ''
    hasta: str = ''
    monto: str = ''
    orden: str | None = None
    descendente: bool = False

    def __post_init__(self):
        if self.modo not in ('cfdi40', 'nomina', 'pagos') or self.clave not in formato.COLUMNAS:
            raise ValueError('Vista de comprobantes no permitida.')
        if self.orden is not None and self.orden not in formato.COLUMNAS[self.clave]:
            raise ValueError('Columna de orden no permitida.')

    @property
    def clave(self):
        return self.vista if self.modo == 'pagos' else self.modo

    @classmethod
    def capturar(cls, cliente, modo, vista, filtros, orden=None, descendente=False):
        criterio = filtros['criterio']
        return cls(cliente, modo, vista, criterio, filtros['campos'].get(criterio.lower(), ''),
                   filtros['desde'], filtros['hasta'], filtros['monto'], orden, descendente)

    def rango_pago(self):
        if self.modo != 'pagos' or self.criterio != 'Fecha':
            return {}
        inicio, fin = fecha(self.desde), fecha(self.hasta)
        if (self.desde and not inicio) or (self.hasta and not fin) or (inicio and fin and inicio > fin):
            return dict(desde_pago='9999-12-31', hasta_pago='0001-01-01')
        return {k: v for k, v in (('desde_pago', inicio), ('hasta_pago', fin)) if v}


@dataclass
class PaginaVisor:
    consulta: ConsultaVisor
    pagina: int
    total: int
    filas: list
    resumen: dict
    revision: tuple | None = None
    boveda: tuple[tuple[str, str, str], ...] = ()


class _SumaDecimal:
    def __init__(self):
        self.total = Decimal(0)

    def step(self, valor):
        if valor not in (None, ''):
            self.total += Decimal(str(valor))

    def finalize(self):
        return str(self.total)


class LectorVisor:
    def __init__(self, catalogo: Catalogo, consulta: ConsultaVisor, cancelado: Event | None = None, *, cache=None):
        self.cat, self.conn, self.q = catalogo, catalogo.conn, consulta
        self.cancelado = cancelado or Event()
        self._cache_consultas = {} if cache is None else cache
        self.conn.row_factory = sqlite3.Row
        self.conn.set_progress_handler(lambda: int(self.cancelado.is_set()), 1000)
        self.conn.create_aggregate('cx_suma', 1, _SumaDecimal)
        self.conn.create_function('cx_tipo', 1, lambda v: -1 if v is None or not str(v).strip() else (1 if numero(v) is not None else 0))
        self.conn.create_function('cx_orden', 1, lambda v: numero(v) if numero(v) is not None else str(v or '').strip().casefold())
        self.conn.create_function('cx_contiene', 2, lambda v, t: int(str(t).casefold() in str(v or '').casefold()))
        self.conn.create_function('cx_describir', 2, lambda nombre, valor: catalogos.describir(getattr(catalogos, nombre), valor))
        self._preparar_sql()
        self._cache_valores = {}
        self.conn.create_function('cx_columna', -1, self._columna_calculada)

    def comprobar(self):
        if self.cancelado.is_set():
            raise ConsultaCancelada()

    def _ejecutar(self, sql, params=()):
        self.comprobar()
        try:
            return self.conn.execute(sql, params)
        except sqlite3.OperationalError:
            if self.cancelado.is_set():
                raise ConsultaCancelada() from None
            raise

    def _preparar_sql(self):
        q = self.q
        # NOT MATERIALIZED permite al planificador usar los índices y LIMIT sin
        # copiar el catálogo completo a una tabla temporal por cada página.
        as_cte = ' AS NOT MATERIALIZED ' if sqlite3.sqlite_version_info >= (3, 35) else ' AS '
        cols = ', '.join('? AS cliente' if c == 'cliente' else f'c.{c}' for c in CAMPOS_C)
        self.params = [q.cliente, q.cliente, q.cliente]
        activos = (
            f'SELECT {cols} FROM seleccion_boveda s JOIN comprobantes c ON c.uuid=s.uuid '
            'WHERE s.cliente=? AND EXISTS '
            '(SELECT 1 FROM comprobantes_clientes cc WHERE cc.uuid=c.uuid AND cc.cliente=?)'
        )
        if q.rango_pago():
            activos = (f'SELECT {cols} FROM comprobantes_clientes s JOIN comprobantes c ON c.uuid=s.uuid '
                       'WHERE s.cliente=?')
            self.params.pop()
        pagos_where, pagos_params = self.cat._filtros_pagos(q.cliente, True, **q.rango_pago())
        self.params += pagos_params
        self._cte_count = len(self.params)
        self.cte = ('WITH activos' + as_cte + '(' + activos + '), pagos_activos' + as_cte
                    + '(SELECT p.* FROM pagos p JOIN comprobantes c ON c.uuid=p.comprobante_uuid'
                    + pagos_where + ') ')
        self.componentes = [('c', CAMPOS_C)]
        self.relacion = 'activos c'
        self.where = {'cfdi40': "c.tipo_comprobante IN ('I','E','T')", 'nomina': "c.tipo_comprobante='N'",
                      'facturas_ppd': "c.tipo_comprobante IN ('I','E') AND c.metodo_pago='PPD'"}.get(q.clave, "c.tipo_comprobante='P'")
        if q.clave in ('pagos', 'doctos', 'conciliacion'):
            self.relacion += ' JOIN pagos_activos p ON p.comprobante_uuid=c.uuid'
            self.componentes.append(('p', CAMPOS_P))
        if q.clave in ('doctos', 'conciliacion'):
            self.relacion += " JOIN doctos_relacionados d ON d.pago_id=p.id LEFT JOIN activos f ON f.uuid=d.uuid_doc AND f.tipo_comprobante IN ('I','E')"
            self.componentes += [('d', CAMPOS_D), ('f', CAMPOS_C)]
        self.doc_scope = ('FROM doctos_relacionados dd JOIN pagos_activos pp ON pp.id=dd.pago_id '
                          'WHERE dd.uuid_doc=c.uuid')
        self.extra = {}
        if q.clave == 'cfdi40':
            self.extra['cotejo'] = """COALESCE((SELECT r.estado FROM cotejo_resultado r
                JOIN clientes cl ON cl.clave=r.cliente AND cl.rfc=r.rfc
                WHERE r.cliente=c.cliente AND r.periodo=substr(c.fecha,1,7)
                AND r.direccion=CASE WHEN c.emisor_rfc=r.rfc THEN 'Emitidos' ELSE 'Recibidos' END
                AND r.uuid=upper(c.uuid) LIMIT 1),'Sin revisar')"""
        if q.clave == 'facturas_ppd':
            self.extra = self._extras_ppd()
        elif q.clave == 'facturas_p':
            self.extra = dict(num_pagos='(SELECT COUNT(*) FROM pagos_activos pp WHERE pp.comprobante_uuid=c.uuid)',
                              monto_pagos="(SELECT COALESCE(SUM(CAST(pp.monto AS REAL)),0.0) FROM pagos_activos pp WHERE pp.comprobante_uuid=c.uuid)")
        elif q.clave == 'pagos':
            self.extra = dict(num_doctos='(SELECT COUNT(*) FROM doctos_relacionados dd WHERE dd.pago_id=p.id)')
        self.campos = [(f'{alias}.{c}', f'{alias}_{c}') for alias, cols in self.componentes for c in cols]
        self.campos += [(expr, 'x_' + c) for c, expr in self.extra.items()]
        self.identidad = 'd.id' if q.clave in ('conciliacion', 'doctos') else ('p.id' if q.clave == 'pagos' else 'c.uuid')
        self.estable = ('p.fecha_pago, p.id, d.num_parcialidad, d.id' if q.clave in ('conciliacion', 'doctos')
                        else ('p.fecha_pago, p.id' if q.clave == 'pagos' else 'c.fecha, c.uuid'))
        self._aplicar_filtros()

    def _extras_ppd(self):
        return dict(num_doctos=f'(SELECT COUNT(*) {self.doc_scope})',
                    pagado=f'(SELECT COALESCE(SUM(CAST(dd.imp_pagado AS REAL)),0.0) {self.doc_scope})',
                    saldo_ultimo=f'(SELECT CAST(dd.imp_saldo_insoluto AS REAL) {self.doc_scope} '
                    'ORDER BY COALESCE(dd.num_parcialidad,0) DESC, pp.fecha_pago, pp.id, dd.id LIMIT 1)')

    def _aplicar_filtros(self):
        q = self.q
        if q.criterio in ('UUID', 'RFC', 'Serie', 'Folio') and q.texto.strip():
            campo = q.criterio.lower()
            if campo == 'rfc':
                self.where += " AND (UPPER(COALESCE(c.emisor_rfc,'')) LIKE UPPER(?) OR UPPER(COALESCE(c.receptor_rfc,'')) LIKE UPPER(?))"
                self.params += ['%' + q.texto.strip() + '%'] * 2
            else:
                self.where += f" AND UPPER(COALESCE(c.{campo},'')) LIKE UPPER(?)"
                self.params.append('%' + q.texto.strip() + '%')
                if campo in formato.COLUMNAS[q.clave]:
                    self.where += f' AND cx_contiene({self.expresion(campo)},?)'
                    self.params.append(q.texto.strip())
        if q.criterio == 'Fecha':
            inicio, fin = fecha(q.desde), fecha(q.hasta)
            if (q.desde and not inicio) or (q.hasta and not fin) or (inicio and fin and inicio > fin):
                self.where += ' AND 0'
            elif q.modo == 'pagos' and (inicio or fin):
                self.where += (' AND (EXISTS (SELECT 1 FROM pagos_activos pp WHERE pp.comprobante_uuid=c.uuid) '
                               'OR EXISTS (SELECT 1 FROM doctos_relacionados dd JOIN pagos_activos pp ON pp.id=dd.pago_id WHERE dd.uuid_doc=c.uuid))')
            else:
                if inicio:
                    self.where += ' AND c.fecha >= ?'
                    self.params.append(inicio)
                if fin:
                    self.where += " AND c.fecha < date(?, '+1 day')"
                    self.params.append(fin)
        if q.criterio == 'Monto' and q.monto.strip():
            monto = numero(q.monto)
            if monto is None:
                self.where += ' AND 0'
            else:
                expr = ('COALESCE(CAST(NULLIF(f.total,\'\') AS REAL),CAST(NULLIF(p.monto,\'\') AS REAL))'
                        if q.clave == 'conciliacion' else ('CAST(NULLIF(p.monto,\'\') AS REAL)' if q.clave in ('pagos', 'doctos')
                        else 'CAST(NULLIF(c.total,\'\') AS REAL)'))
                self.where += f' AND {expr}=?'
                self.params.append(monto)

    def expresion(self, clave):
        expr = formato.EXPRESIONES[self.q.clave].get(clave)
        if expr is not None:
            for campo, sql in self.extra.items():
                expr = expr.replace('{' + campo + '}', sql)
            return expr
        argumentos = ','.join(expr for expr, _ in self.campos)
        return f"cx_columna('{clave}',{argumentos})"

    def _formatear_argumentos(self, valores):
        self.comprobar()
        fila = {nombre: valor for (_, nombre), valor in zip(self.campos, valores)}
        return self._formatear(fila)

    def _columna_calculada(self, clave, *valores):
        if valores not in self._cache_valores:
            if len(self._cache_valores) >= 128:
                del self._cache_valores[next(iter(self._cache_valores))]
            self._cache_valores[valores] = self._formatear_argumentos(valores)
        return self._cache_valores[valores][formato.COLUMNAS[self.q.clave].index(clave)]

    def _formatear(self, fila):
        partes = {alias: {c: fila[f'{alias}_{c}'] for c in cols} for alias, cols in self.componentes}
        c = partes['c']
        p, d, f = partes.get('p'), partes.get('d'), partes.get('f')
        if p is not None:
            p['cliente'] = c['cliente']
        if f is not None and f['uuid'] is None:
            f = None
        extra = {c: fila['x_' + c] for c in self.extra}
        fn = getattr(formato, self.q.clave)
        if self.q.clave == 'cfdi40':
            c.update(extra)
        if self.q.clave in ('cfdi40', 'nomina'):
            return fn(c)
        if self.q.clave in ('conciliacion', 'doctos'):
            return fn(c, p, d, f)
        if self.q.clave == 'pagos':
            return fn(c, p, extra)
        return fn(c, extra)

    def pagina(self, indice=0, tamano=TAM_PAGINA, *, anterior: PaginaVisor | None = None):
        if indice < 0 or not 1 <= tamano <= 1000:
            raise ValueError('Página o tamaño no permitido.')
        propia = not self.conn.in_transaction
        if propia:
            self.conn.execute('BEGIN')
        try:
            return self._pagina(indice, tamano, anterior)
        finally:
            if propia:
                self.conn.rollback()

    def _calculo(self, clave, calcular, revision):
        if revision is None:
            return calcular()
        if clave not in self._cache_consultas:
            valor = calcular()
            self.comprobar()
            if len(self._cache_consultas) >= 16:
                del self._cache_consultas[next(iter(self._cache_consultas))]
            self._cache_consultas[clave] = valor
        return self._cache_consultas[clave]

    def _pagina(self, indice, tamano, anterior):
        revision = self.cat.revision_datos()
        reutilizable = revision is not None and anterior and anterior.revision == revision and anterior.consulta == self.q
        consulta_conteo = replace(self.q, orden=None, descendente=False)
        total = anterior.total if reutilizable else self._calculo(
            ('conteo', revision, consulta_conteo),
            lambda: self._ejecutar(self.cte + 'SELECT COUNT(*) FROM ' + self.relacion + ' WHERE ' + self.where,
                                  self.params).fetchone()[0], revision,
        )
        indice = min(indice, max(0, (total - 1) // tamano))
        orden = self.estable
        if self.q.orden:
            expr = self.expresion(self.q.orden)
            sentido = 'DESC' if self.q.descendente else 'ASC'
            orden = f'cx_tipo({expr}) {sentido}, cx_orden({expr}) {sentido}, ' + orden
        columnas = ','.join(f'{expr} AS {nombre}' for expr, nombre in self.campos)
        cursor = self._ejecutar(self.cte + f'SELECT {self.identidad} AS identidad, {columnas} FROM '
                               + self.relacion + ' WHERE ' + self.where + ' ORDER BY ' + orden + ' LIMIT ? OFFSET ?',
                               [*self.params, tamano, indice * tamano])
        filas = []
        for i, raw in enumerate(cursor):
            self.comprobar()
            filas.append((str(raw['identidad']), self._formatear(raw), ('impar' if (indice * tamano + i) % 2 else 'par',)))
        alcance = ((self.q.cliente, 'pagos', tuple(sorted(self.q.rango_pago().items())))
                   if self.q.modo == 'pagos' else consulta_conteo)
        resumen = anterior.resumen if reutilizable else self._calculo(('resumen', revision, alcance), self.resumen, revision)
        self.comprobar()
        boveda = anterior.boveda if reutilizable else self._calculo(
            ('boveda', revision, self.q.cliente), self._resumen_boveda, revision)
        return PaginaVisor(self.q, indice, total, filas, resumen, revision, boveda)

    def _resumen_boveda(self):
        filas = self._ejecutar("""
            SELECT DISTINCT substr(c.fecha,1,7) AS periodo,
                   CASE WHEN c.emisor_rfc = cl.rfc THEN 'Emitidas'
                        WHEN c.receptor_rfc = cl.rfc THEN 'Recibidas'
                        ELSE 'Sin clasificar' END AS direccion
            FROM seleccion_boveda s JOIN comprobantes c ON c.uuid = s.uuid
            LEFT JOIN clientes cl ON cl.clave = s.cliente
            WHERE s.cliente = ? ORDER BY 1, 2
        """, (self.q.cliente,))
        periodos = {}
        for periodo, direccion in filas:
            anio, _, mes = periodo.partition("-")
            if mes.isdecimal() and 1 <= int(mes) <= 12:
                periodos.setdefault((direccion, anio), []).append(int(mes))
        return tuple(
            (direccion, MESES_LARGOS[meses[0] - 1] if len(meses) == 1 else
             "-".join(MESES[m - 1] for m in meses), anio)
            for (direccion, anio), meses in periodos.items()
        )

    def uuids(self):
        return {fila[0] for fila in self._ejecutar(self.cte + 'SELECT DISTINCT c.uuid FROM '
                                                + self.relacion + ' WHERE ' + self.where, self.params)}

    def documentos(self, uuids=None):
        # Solo las operaciones explícitas (PDF vista/validación) recorren todos
        # los identificadores; no se conservan en el modelo de la tabla.
        identificadores = sorted(self.uuids() if uuids is None else set(uuids))
        encontrados = []
        for i in range(0, len(identificadores), 500):
            lote = identificadores[i:i + 500]
            sql = self.cte + 'SELECT c.* FROM activos c WHERE c.uuid IN (' + ','.join('?' for _ in lote) + ') ORDER BY c.fecha,c.uuid'
            # Los filtros de la relación no se usan al recuperar UUID elegidos.
            parametros_cte = self.params[:self._num_params_cte()]
            encontrados.extend(dict(r) for r in self._ejecutar(sql, [*parametros_cte, *lote]))
        return encontrados

    def _num_params_cte(self):
        return self._cte_count

    def resumen(self):
        if self.q.modo == 'pagos':
            return self._resumen_pagos()
        etiquetas = dict(ingresos='Total Ingresos', egresos='Total Egresos', traslados='Total Traslados',
                         ppd='Total PPD', pue='Total PUE', total='Total XML')
        datos = {modo: {k: [0, Decimal(0), titulo] for k, titulo in etiquetas.items()}
                 for modo in ('Totales', 'Vigentes', 'Cancelados')}
        grupos = self._ejecutar(self.cte + 'SELECT c.tipo_comprobante,c.metodo_pago,c.estatus,COUNT(*),cx_suma(c.total) FROM '
                               + self.relacion + ' WHERE ' + self.where + ' GROUP BY 1,2,3', self.params)
        for tipo, metodo, estado, count, monto in grupos:
            claves = ['total']
            if tipo in ('I', 'E', 'T'):
                claves.append(dict(I='ingresos', E='egresos', T='traslados')[tipo])
            if metodo in ('PPD', 'PUE'):
                claves.append(metodo.lower())
            for modo in ('Totales', *({'Vigente': ('Vigentes',), 'Cancelado': ('Cancelados',)}.get(estado, ()))):
                for clave in claves:
                    datos[modo][clave][0] += count
                    datos[modo][clave][1] += Decimal(monto or '0')
        return {modo: {k: (n, float(m), titulo) for k, (n, m, titulo) in valores.items()} for modo, valores in datos.items()}

    def _resumen_pagos(self):
        # Las tarjetas de pagos conservan su alcance: toda la selección y su
        # periodo de Pago:FechaPago, independientemente de la página/vista.
        params = self.params[:self._num_params_cte()]
        rango = self.q.rango_pago()
        alcance = '' if not rango else (' WHERE EXISTS (SELECT 1 FROM pagos_activos pp WHERE pp.comprobante_uuid=c.uuid) '
                 'OR EXISTS (SELECT 1 FROM doctos_relacionados dd JOIN pagos_activos pp ON pp.id=dd.pago_id WHERE dd.uuid_doc=c.uuid)')
        cte = self.cte + ', comprobantes_resumen AS (SELECT c.* FROM activos c' + alcance + ') '
        resultados = {}
        def indicador(clave, titulo, sql):
            n, monto = self._ejecutar(cte + sql, params).fetchone()
            resultados[clave] = (n, float(monto or 0), titulo)
        indicador('fact_ppd', 'Facturas PPD', "SELECT COUNT(*),cx_suma(total) FROM comprobantes_resumen WHERE tipo_comprobante IN ('I','E') AND metodo_pago='PPD'")
        indicador('fact_p', 'Facturas P', "SELECT COUNT(*),cx_suma(total) FROM comprobantes_resumen WHERE tipo_comprobante='P'")
        indicador('pagos', 'Pagos', 'SELECT COUNT(*),cx_suma(monto) FROM pagos_activos')
        indicador('doctos', 'Doctos Relacionados', 'SELECT COUNT(*),cx_suma(d.imp_pagado) FROM doctos_relacionados d JOIN pagos_activos p ON p.id=d.pago_id')
        extras = self._extras_ppd()
        estado = f"CASE WHEN {extras['num_doctos']}=0 THEN 'no_pagadas' WHEN COALESCE({extras['saldo_ultimo']},0)<=0.01 THEN 'tot_pagadas' ELSE 'parc_pagadas' END"
        grupos = self._ejecutar(cte + f'SELECT {estado},COUNT(*),cx_suma(c.total) FROM comprobantes_resumen c '
                               "WHERE c.tipo_comprobante IN ('I','E') AND c.metodo_pago='PPD' GROUP BY 1", params)
        por_estado = {k: (n, float(m or 0)) for k, n, m in grupos}
        for clave, titulo in (('no_pagadas', 'No pagadas'), ('tot_pagadas', 'Totalmente pagadas'), ('parc_pagadas', 'Parcialmente pagadas')):
            resultados[clave] = (*por_estado.get(clave, (0, 0.0)), titulo)
        return resultados
