"""Representación PDF local del XML original, individual o ZIP por lote."""
from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from lxml import etree
from reportlab.lib import colors
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import BaseDocTemplate, Frame, LongTable, PageTemplate, Paragraph, Spacer, TableStyle

from conxml.cfdi.parser import NSMAP, parse_comprobante


def nombre_pdf(uuid: str) -> str:
    return re.sub(r'[^A-Za-z0-9_-]', '_', uuid) + '.pdf'


def url_verificacion(root, uuid: str) -> str | None:
    """Expresión del QR de CFDI según Anexo 20 (sin consultar la red)."""
    from decimal import Decimal
    from urllib.parse import urlencode
    emisor = root.find('cfdi:Emisor', NSMAP)
    receptor = root.find('cfdi:Receptor', NSMAP)
    sello = root.get('Sello', '')
    if not uuid or emisor is None or receptor is None or len(sello) < 8:
        return None
    if not emisor.get('Rfc') or not receptor.get('Rfc') or root.get('Total') is None:
        return None
    total = format(Decimal(root.get('Total')), 'f')
    if '.' in total:
        total = total.rstrip('0').rstrip('.')
    return 'https://verificacfdi.facturaelectronica.sat.gob.mx/default.aspx?' + urlencode(
        {'id': uuid, 're': emisor.get('Rfc'), 'rr': receptor.get('Rfc'), 'tt': total, 'fe': sello[-8:]})


def cadena_timbre(timbre) -> str | None:
    """Secuencia TFD 1.1 del Anexo 20; no sustituye validación de firmas."""
    claves = ('Version', 'UUID', 'FechaTimbrado', 'RfcProvCertif', 'Leyenda', 'SelloCFD', 'NoCertificadoSAT')
    if timbre is None or timbre.get('Version') != '1.1':
        return None
    if any(not timbre.get(k) for k in claves if k != 'Leyenda'):
        return None
    return '||' + '|'.join(' '.join(timbre.get(k).split()) for k in claves if timbre.get(k)) + '||'


def generar_pdf(xml: Path, destino: Path) -> Path:
    """Representación local con la distribución vertical del visualizador SAT."""
    from reportlab.graphics.shapes import Drawing
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.platypus import Table, KeepTogether
    from conxml.cfdi.catalogos import FORMA_PAGO, METODO_PAGO, REGIMEN_FISCAL

    if Path(xml).resolve() == Path(destino).resolve() or Path(destino).suffix.lower() != '.pdf':
        raise ValueError('Elige un archivo .pdf distinto del XML original.')
    c = parse_comprobante(xml)
    root = etree.parse(str(xml), etree.XMLParser(resolve_entities=False, no_network=True)).getroot()
    timbre = root.find('.//tfd:TimbreFiscalDigital', NSMAP)
    azul = colors.black
    gris = colors.HexColor('#c5c5c5')
    borde = colors.HexColor('#555555')
    pagina = (648, 792)
    ancho = pagina[0] - 56
    estilos = getSampleStyleSheet()
    cuerpo = ParagraphStyle('FacturaTexto', parent=estilos['BodyText'], fontSize=8, leading=10, spaceAfter=0, textColor=colors.black, splitLongWords=True)
    pequeno = ParagraphStyle('FacturaSello', parent=cuerpo, fontSize=6.5, leading=8)
    heading = ParagraphStyle('FacturaSeccion', parent=cuerpo, fontSize=10, leading=12, textColor=azul, spaceBefore=10, spaceAfter=8, fontName='Helvetica-Bold', keepWithNext=True)
    story = []

    def texto(valor, estilo=cuerpo):
        return Paragraph(escape(str(valor)).replace('\n', '<br/>'), estilo)

    def campo(nombre, valor):
        return Paragraph(f'<b>{escape(nombre)}:</b> {escape(str(valor or "No especificado"))}', cuerpo)

    def tabla(filas, anchos=None, encabezado=False, lineas=True, estilo_encabezado=None, estilo_celda=None):
        t = LongTable([[v if hasattr(v, 'wrap') or isinstance(v, list) else texto(v, (estilo_encabezado if i == 0 and encabezado else estilo_celda) or cuerpo) for v in fila] for i, fila in enumerate(filas)], colWidths=anchos or (ancho * .3, ancho * .7), repeatRows=int(encabezado), splitInRow=1, hAlign='LEFT')
        estilo = [('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 6), ('RIGHTPADDING', (0, 0), (-1, -1), 6), ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]
        if lineas:
            estilo.append(('LINEBELOW', (0, 0), (-1, -1), .3, borde))
        if encabezado:
            estilo += [('BACKGROUND', (0, 0), (-1, 0), gris), ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#fafbfc')])]
        t.setStyle(TableStyle(estilo))
        story.append(t)
        return t

    def seccion(nombre):
        story.append(Paragraph(escape(nombre), heading))

    tipos = {'I': 'Ingreso', 'E': 'Egreso', 'T': 'Traslado', 'P': 'Pago', 'N': 'Nómina'}
    emisor = root.find('cfdi:Emisor', NSMAP)
    receptor = root.find('cfdi:Receptor', NSMAP)
    def attr(el, key):
        return el.get(key, '') if el is not None else ''
    def etiqueta(nombre):
        return Paragraph('<b>' + escape(nombre) + ':</b>', cuerpo)
    usos = {'G01':'Adquisición de mercancías','G02':'Devoluciones, descuentos o bonificaciones','G03':'Gastos en general','I01':'Construcciones','I02':'Mobiliario y equipo de oficina por inversiones','I03':'Equipo de transporte','I04':'Equipo de cómputo y accesorios','I05':'Dados, troqueles, moldes, matrices y herramental','I06':'Comunicaciones telefónicas','I07':'Comunicaciones satelitales','I08':'Otra maquinaria y equipo','CP01':'Pagos','CN01':'Nómina','S01':'Sin efectos fiscales'}
    def descripcion(catalogo, codigo):
        return catalogo.get(codigo, codigo or '')

    izquierda = [('RFC emisor', attr(emisor,'Rfc')), ('Nombre emisor',attr(emisor,'Nombre')), ('Folio',root.get('Folio')), ('RFC receptor',attr(receptor,'Rfc')), ('Nombre receptor',attr(receptor,'Nombre')), ('Código postal del receptor',attr(receptor,'DomicilioFiscalReceptor')), ('Régimen fiscal receptor',descripcion(REGIMEN_FISCAL,attr(receptor,'RegimenFiscalReceptor'))), ('Uso CFDI',descripcion(usos,attr(receptor,'UsoCFDI')))]
    derecha = [('Folio fiscal',c.uuid or 'Sin timbre'), ('No. de serie del CSD',root.get('NoCertificado')), ('Serie',root.get('Serie')), ('Código postal, fecha y hora de emisión', f'{root.get("LugarExpedicion", "")} {root.get("Fecha", "").replace("T", " ")}'), ('Efecto de comprobante',tipos.get(c.tipo_comprobante,c.tipo_comprobante)), ('Régimen fiscal',descripcion(REGIMEN_FISCAL,attr(emisor,'RegimenFiscal'))), ('Exportación',{'01': 'No aplica'}.get(root.get('Exportacion'),root.get('Exportacion')))]

    def bloque_campos(campos, anchos):
        t = Table([(etiqueta(k), texto(v or '')) for k, v in campos], colWidths=anchos)
        t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'), ('LEFTPADDING',(0,0),(-1,-1),0), ('RIGHTPADDING',(0,0),(-1,-1),5), ('TOPPADDING',(0,0),(-1,-1),1), ('BOTTOMPADDING',(0,0),(-1,-1),2)]))
        return t

    tabla([(bloque_campos(izquierda,(86,174)),bloque_campos(derecha,(150,176)))], (266,326), lineas=False)
    conceptos = root.findall('cfdi:Conceptos/cfdi:Concepto', NSMAP)
    def dinero(valor):
        from decimal import Decimal, InvalidOperation
        if valor is None or valor == '':
            return ''
        try:
            numero = Decimal(valor)
            decimales = max(2, -numero.as_tuple().exponent)
            return f'{numero:,.{decimales}f}'
        except InvalidOperation:
            return str(valor)

    def porcentaje(valor):
        from decimal import Decimal
        numero = format(Decimal(valor) * 100, 'f')
        entero, _, fraccion = numero.partition('.')
        return entero + '.' + fraccion.rstrip('0').ljust(2, '0') + '%'

    if conceptos:
        seccion('Conceptos')
        estilo_cabecera = ParagraphStyle('CabeceraConceptos', parent=cuerpo, fontName='Helvetica-Bold', fontSize=6, leading=7.5, alignment=1)
        estilo_celda = ParagraphStyle('CeldaConceptos', parent=cuerpo, fontSize=6, leading=7.5, alignment=1)
        estilo_descripcion = ParagraphStyle('DescripcionConcepto', parent=estilo_celda, alignment=0)
        importe_concepto = ParagraphStyle('ImporteConcepto', parent=estilo_celda, alignment=2)
        anchos = [64,57,43,52,78,67,69,55,107]
        cabecera = ('Clave del producto y/o servicio','No. identificación','Cantidad','Clave de unidad','Unidad','Valor unitario','Importe','Descuento','Objeto impuesto')
        filas = [[texto(v, estilo_cabecera) for v in cabecera]]
        reglas = [('VALIGN',(0,0),(-1,-1),'TOP'), ('LEFTPADDING',(0,0),(-1,-1),3), ('RIGHTPADDING',(0,0),(-1,-1),3), ('TOPPADDING',(0,0),(-1,-1),2), ('BOTTOMPADDING',(0,0),(-1,-1),2), ('BACKGROUND',(0,0),(-1,0),gris), ('GRID',(0,0),(-1,0),.5,borde)]
        for el in conceptos:
            inicio = len(filas)
            pedimentos = el.xpath('.//cfdi:InformacionAduanera/@NumeroPedimento',namespaces=NSMAP)
            prediales = el.xpath('./cfdi:CuentaPredial/@Numero',namespaces=NSMAP)
            datos = (el.get('ClaveProdServ',''),el.get('NoIdentificacion',''),el.get('Cantidad',''),el.get('ClaveUnidad',''),el.get('Unidad',''),el.get('ValorUnitario',''),el.get('Importe',''),el.get('Descuento',''),{'02':'Sí objeto de impuesto.'}.get(el.get('ObjetoImp'),el.get('ObjetoImp','')))
            filas.append([texto(dinero(v), importe_concepto) if i in (5, 6, 7) else texto(v, estilo_celda)
                          for i, v in enumerate(datos)])
            impuestos_concepto = [('Impuesto','Tipo','Base','Tipo Factor','Tasa o Cuota','Importe')]
            for impuesto in el.xpath('./cfdi:Impuestos/*/*', namespaces=NSMAP):
                nombre = {'001':'ISR','002':'IVA','003':'IEPS'}.get(impuesto.get('Impuesto'),impuesto.get('Impuesto',''))
                tasa = impuesto.get('TasaOCuota','')
                if tasa and impuesto.get('TipoFactor') == 'Tasa':
                    tasa = porcentaje(tasa)
                impuestos_concepto.append((nombre,{'Retencion':'Retención'}.get(etree.QName(impuesto).localname,etree.QName(impuesto).localname),dinero(impuesto.get('Base')),impuesto.get('TipoFactor',''),tasa,dinero(impuesto.get('Importe'))))
            tax_width = sum(anchos[5:]) - 6
            tax = LongTable([[texto(v,estilo_cabecera if j == 0 else estilo_celda) for v in fila] for j, fila in enumerate(impuestos_concepto)], colWidths=[tax_width*x for x in (.14,.16,.17,.16,.19,.18)], repeatRows=1, splitInRow=1)
            tax.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),1),('RIGHTPADDING',(0,0),(-1,-1),1),('TOPPADDING',(0,0),(-1,-1),2),('BOTTOMPADDING',(0,0),(-1,-1),2)]))
            desc = texto(el.get('Descripcion',''), estilo_descripcion)
            filas.append([texto('Descripción',estilo_cabecera),desc,'','','',tax if len(impuestos_concepto)>1 else '','','',''])
            reglas.extend([
                ('GRID',(0,inicio),(-1,inicio),.5,borde),
                ('SPAN',(1,inicio+1),(4,inicio+1)), ('SPAN',(5,inicio+1),(8,inicio+1)),
                ('BACKGROUND',(0,inicio+1),(0,inicio+1),gris),
                ('BOX',(0,inicio+1),(4,inicio+1),.5,borde), ('LINEAFTER',(0,inicio+1),(0,inicio+1),.5,borde),
            ])
            if max(desc.wrap(sum(anchos[1:5])-6,700)[1],tax.wrap(tax_width,700)[1]) + 60 < 560:
                reglas.append(('NOSPLIT',(0,inicio),(-1,inicio + (3 if pedimentos or prediales else 1))))
            if not pedimentos and not prediales:
                continue
            filas.append([texto('Número de pedimento',estilo_cabecera),'',texto('Número de cuenta predial',estilo_cabecera),'','','','','',''])
            filas.append([texto(' / '.join(pedimentos),estilo_celda),'',texto(' / '.join(prediales),estilo_celda),'','','','','',''])
            reglas.extend([
                ('SPAN',(0,inicio+2),(1,inicio+2)), ('SPAN',(2,inicio+2),(3,inicio+2)),
                ('SPAN',(0,inicio+3),(1,inicio+3)), ('SPAN',(2,inicio+3),(3,inicio+3)),
                ('BACKGROUND',(0,inicio+2),(3,inicio+2),gris),
                ('GRID',(0,inicio+2),(3,inicio+3),.5,borde),
                ('SPAN',(4,inicio+2),(8,inicio+3)),
            ])
        conceptos_tabla = LongTable(filas, colWidths=anchos, repeatRows=1, splitInRow=1, hAlign='LEFT')
        conceptos_tabla.setStyle(TableStyle(reglas))
        story.append(conceptos_tabla)

    story.append(Spacer(1, 7))
    info = [('Moneda', {'MXN':'Peso Mexicano','USD':'Dólar estadounidense','EUR':'Euro','XXX':'Sin moneda'}.get(root.get('Moneda'),root.get('Moneda'))), ('Forma de pago', FORMA_PAGO.get(root.get('FormaPago'),root.get('FormaPago'))), ('Método de pago', METODO_PAGO.get(root.get('MetodoPago'),root.get('MetodoPago')))]
    for k in ('TipoCambio', 'CondicionesDePago'):
        if root.get(k):
            info.append(({'TipoCambio':'Tipo de cambio','CondicionesDePago':'Condiciones de pago'}[k], root.get(k)))
    numero = ParagraphStyle('Numero', parent=cuerpo, alignment=2)
    def total_fila(nombre, valor):
        return [etiqueta(nombre), texto(valor, numero)]
    totales = [total_fila('Subtotal', '$ ' + dinero(str(c.subtotal)))]
    if c.descuento:
        totales.append(total_fila('Descuento', '$ ' + dinero(str(c.descuento))))
    impuestos = root.find('cfdi:Impuestos', NSMAP)
    if impuestos is not None:
        for el in impuestos.xpath('./*/*'):
            nombre = {'001':'ISR','002':'IVA','003':'IEPS'}.get(el.get('Impuesto'), el.get('Impuesto',''))
            label = f'{"Impuestos trasladados" if etree.QName(el).localname == "Traslado" else "Impuestos retenidos"} {nombre}'
            if el.get('TasaOCuota'):
                label += ' ' + porcentaje(el.get('TasaOCuota'))
            totales.append(total_fila(label, '$ ' + dinero(el.get('Importe')) if el.get('Importe') is not None else el.get('TipoFactor')))
    locales = root.findall('cfdi:Complemento/{http://www.sat.gob.mx/implocal}ImpuestosLocales', NSMAP)
    tipos_locales = [
        ('TrasladosLocales', 'ImpLocTrasladado', 'TasadeTraslado', 'TotaldeTraslados', 'Traslado'),
        ('RetencionesLocales', 'ImpLocRetenido', 'TasadeRetencion', 'TotaldeRetenciones', 'Retención'),
    ]
    for local in locales:
        for nodo, _, _, atributo, tipo in tipos_locales:
            valor = local.get(atributo)
            if valor and (local.findall('{*}' + nodo) or dinero(valor).strip('0.') != ''):
                totales.append(total_fila(tipo + ' local', '$ ' + dinero(valor)))
    destacado = ParagraphStyle('ImporteTotal', parent=numero, fontName='Helvetica-Bold', fontSize=9)
    totales.append([etiqueta('Total'), texto('$ ' + dinero(str(c.total)), destacado)])
    resumen = Table(totales, colWidths=(ancho*.35-6,ancho*.14-6))
    resumen.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),2),('BOTTOMPADDING',(0,0),(-1,-1),2)]))
    resumen.setStyle(TableStyle([('LINEABOVE',(0,-1),(-1,-1),.65,borde),
                                 ('TOPPADDING',(0,-1),(-1,-1),4)]))
    tabla([(bloque_campos(info,(100,ancho*.51-112)), resumen)], (ancho*.51, ancho*.49), lineas=False)
    story.append(Spacer(1, 8))
    for local in locales:
        seccion('Impuestos locales')
        filas_locales = [('Tipo', 'Impuesto local', 'Tasa', 'Importe')]
        for nodo, impuesto, tasa, _, tipo in tipos_locales:
            for item in local.findall('{*}' + nodo):
                valor = item.get(tasa)
                filas_locales.append((tipo, item.get(impuesto, ''), valor + '%' if valor else '',
                                       texto(dinero(item.get('Importe')), numero)))
        cabecera_local = ParagraphStyle('TituloLocal', parent=cuerpo, fontName='Helvetica-Bold')
        def tabla_local(filas, anchos):
            t = tabla(filas, anchos, encabezado=True, estilo_encabezado=cabecera_local)
            t.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.4,borde), ('VALIGN',(0,0),(-1,-1),'MIDDLE')]))
        tabla_local([('Versión', 'Total de retenciones', 'Total de traslados'),
                     (local.get('version', local.get('Version', '')), texto(dinero(local.get('TotaldeRetenciones')), numero),
                      texto(dinero(local.get('TotaldeTraslados')), numero))], (72, 138, 130))
        if len(filas_locales) > 1:
            story.append(Spacer(1, 5))
            tabla_local(filas_locales, (86, 118, 54, 82))
        story.append(Spacer(1, 13))

    def detalle(el, path=''):
        if not isinstance(el.tag, str):
            return
        local = etree.QName(el).localname
        path = f'{path} / {local}' if path else local
        datos = '   |   '.join(f'{k}: {v}' for k,v in el.attrib.items())
        if el.text and el.text.strip():
            datos += ' ' + el.text.strip()
        if datos:
            tabla([(path, datos)])
        for hijo in el:
            detalle(hijo, path)

    # Conservar complementos, relaciones y atributos adicionales sin volcar el timbre dos veces.
    extras = [(k,v) for k,v in root.attrib.items() if not k.startswith('{') and k not in {'Version','Serie','Folio','Fecha','Sello','Certificado','NoCertificado','SubTotal','Descuento','Moneda','Total','TipoDeComprobante','Exportacion','MetodoPago','FormaPago','LugarExpedicion','TipoCambio','CondicionesDePago'}]
    if extras:
        seccion('Datos adicionales del comprobante')
        tabla(extras)
    for el, conocidos in ((emisor, {'Rfc','Nombre','RegimenFiscal'}), (receptor, {'Rfc','Nombre','DomicilioFiscalReceptor','RegimenFiscalReceptor','UsoCFDI'})):
        if el is not None:
            extra = [(k,v) for k,v in el.attrib.items() if k not in conocidos]
            if extra:
                seccion('Datos adicionales: ' + etree.QName(el).localname)
                tabla(extra)
    for i, el in enumerate(conceptos,1):
        extra = [(k,v) for k,v in el.attrib.items() if k not in {'Cantidad','Unidad','ClaveUnidad','ClaveProdServ','Descripcion','ValorUnitario','Importe','Descuento','ObjetoImp','NoIdentificacion'}]
        if extra:
            seccion(f'Concepto {i}: datos adicionales')
            tabla(extra)
        for hijo in el:
            if isinstance(hijo.tag,str) and etree.QName(hijo).localname not in {'Impuestos','InformacionAduanera','CuentaPredial'}:
                seccion(f'Concepto {i}: información adicional')
                detalle(hijo)
    for hijo in root:
        if not isinstance(hijo.tag,str):
            continue
        local = etree.QName(hijo).localname
        if local == 'Complemento':
            for complemento in hijo:
                if complemento not in locales and isinstance(complemento.tag,str) and complemento.tag != '{' + NSMAP['tfd'] + '}TimbreFiscalDigital':
                    seccion('Complemento: ' + etree.QName(complemento).localname)
                    detalle(complemento)
        elif local not in {'Emisor','Receptor','Conceptos','Impuestos'}:
            seccion(local)
            detalle(hijo)

    url = url_verificacion(root, c.uuid)
    qr = texto('QR no disponible: faltan datos en el XML.', pequeno)
    if url:
        widget = QrCodeWidget(url, barLevel='M')
        x0,y0,x1,y1 = widget.getBounds()
        qr = Drawing(96,96, transform=[96/(x1-x0),0,0,96/(y1-y0),-x0*96/(x1-x0),-y0*96/(y1-y0)])
        qr.add(widget)
    inicio_sellos = len(story)
    for nombre, valor in [('Sello digital del CFDI', root.get('Sello')), ('Sello digital del SAT', attr(timbre,'SelloSAT'))]:
        etiqueta_sello = Paragraph('<b>' + escape(nombre) + ':</b>', cuerpo)
        contenido = texto(valor or 'No disponible en el XML', pequeno)
        story.extend([KeepTogether([etiqueta_sello, contenido]), Spacer(1,8)])
    metadata = Table([[campo('RFC del proveedor de certificación',attr(timbre,'RfcProvCertif')), campo('Fecha y hora de certificación',attr(timbre,'FechaTimbrado').replace('T', ' '))], [campo('No. de serie del certificado SAT',attr(timbre,'NoCertificadoSAT')), texto('')]], colWidths=((ancho-120)*.53,(ancho-120)*.47))
    metadata.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),2),('BOTTOMPADDING',(0,0),(-1,-1),2)]))
    certificacion = [Paragraph('<b>Cadena original del complemento de certificación digital del SAT:</b>', cuerpo), texto(cadena_timbre(timbre) or 'No disponible en el XML', pequeno), Spacer(1,6), metadata]
    bloque = Table([[qr, certificacion]], colWidths=(115,ancho-115), hAlign='LEFT')
    bloque.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),5)]))
    if bloque.wrap(ancho, pagina[1])[1] < 350:
        story.append(KeepTogether([bloque]))
    else:
        story.append(qr)
        story.extend(certificacion)

    # Evitar que los dos sellos de una factura normal queden en páginas distintas.
    def desplegar(f):
        if isinstance(f, KeepTogether):
            return [nieto for hijo in f._content for nieto in desplegar(hijo)]
        return [f]
    firma = [f for bloque_firma in story[inicio_sellos:] for f in desplegar(bloque_firma)]
    if sum(f.wrap(ancho,pagina[1])[1] for f in firma) < 580:
        story[inicio_sellos:] = [KeepTogether(firma)]

    def continuacion(canvas, doc):
        if doc.page <= 1:
            return
        cabecera = Table([[
            campo('RFC emisor', attr(emisor,'Rfc')),
            campo('Folio fiscal', c.uuid or 'Sin timbre'),
        ]], colWidths=(266,326))
        cabecera.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP')]))
        _, alto = cabecera.wrap(ancho, 40)
        cabecera.drawOn(canvas, 28, pagina[1] - 36 - alto)

    class LienzoPaginado(Canvas):
        """Segunda pasada para escribir el total real de páginas en cada pie."""
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._paginas = []

        def showPage(self):
            self._paginas.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total_paginas = len(self._paginas)
            for estado in self._paginas:
                self.__dict__.update(estado)
                self.setFillColor(colors.black)
                self.setFont('Helvetica-Bold', 7.5)
                self.drawCentredString(pagina[0]/2, 36, 'Este documento es una representación impresa de un CFDI')
                self.setFont('Helvetica', 7.5)
                self.drawRightString(pagina[0]-34, 30, f'Página {self._pageNumber} de {total_paginas}')
                super().showPage()
            super().save()

    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd, temporal = tempfile.mkstemp(prefix='.pdf-', suffix='.pdf', dir=destino.parent)
    os.close(fd)
    try:
        documento = BaseDocTemplate(
            temporal, pagesize=pagina, title=f'CFDI {c.uuid or ""}',
            author='ConXml', subject='Representación local del XML original',
        )
        documento.addPageTemplates([
            PageTemplate('primera', [Frame(22,58,604,700)], autoNextPageTemplate='continuacion'),
            PageTemplate('continuacion', [Frame(22,58,604,670)], onPage=continuacion),
        ])
        documento.build(story, canvasmaker=LienzoPaginado)
        os.replace(temporal, destino)
    finally:
        Path(temporal).unlink(missing_ok=True)
    return destino


@dataclass
class ResultadoPDFLote:
    ruta: Path
    generados: int = 0
    errores: list[dict] = field(default_factory=list)


def exportar_lote(xmls: list[Path], destino: Path) -> ResultadoPDFLote:
    resultado = ResultadoPDFLote(Path(destino))
    destino = Path(destino)
    if destino.suffix.lower() != '.zip':
        raise ValueError('El destino del lote debe ser un archivo .zip.')
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='conxml-pdfs-') as temporal:
        stage = Path(temporal)
        archivos = []
        vistos = set()
        for xml in dict.fromkeys(xmls):
            try:
                c = parse_comprobante(xml)
                if not c.uuid:
                    raise ValueError('El comprobante no tiene UUID.')
                if c.uuid in vistos:
                    continue
                nombre = nombre_pdf(c.uuid)
                generar_pdf(xml, stage / nombre)
                vistos.add(c.uuid)
                archivos.append(nombre)
                resultado.generados += 1
            except Exception as exc:
                resultado.errores.append({'xml': str(xml), 'error': str(exc)})
        if not archivos:
            raise ValueError('No se pudo generar ningún PDF. ' + '; '.join(e['error'] for e in resultado.errores[:3]))
        with zipfile.ZipFile(stage / 'lote.zip', 'w', zipfile.ZIP_DEFLATED) as z:
            for nombre in archivos:
                z.write(stage / nombre, nombre)
            if resultado.errores:
                z.writestr('errores.json', json.dumps(resultado.errores, ensure_ascii=False, indent=2))
        fd, tmp_zip = tempfile.mkstemp(prefix='.pdf-lote-', suffix='.zip', dir=destino.parent)
        os.close(fd)
        try:
            import shutil
            shutil.copyfile(stage / 'lote.zip', tmp_zip)
            os.replace(tmp_zip, destino)
        finally:
            Path(tmp_zip).unlink(missing_ok=True)
    return resultado
