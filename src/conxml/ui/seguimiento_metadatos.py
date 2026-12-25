"""Temporizador de conciliación compartido entre las pantallas del cliente."""
from time import monotonic
from tkinter import messagebox

from conxml.config import Config
from conxml.conciliacion import SENTIDOS
from conxml.sat import metadatos
from conxml.visor_fiscal import MESES


RECOMENDACION_METADATOS = (
    "Frecuencia recomendada por ConXml\n"
    "• Mes en curso: una vez por semana.\n"
    "• Mes recién cerrado: una vez entre los días 1 y 5 del mes siguiente.\n"
    "• Meses ya conciliados: solo si hay cambios o cancelaciones.\n"
    "Antes de declarar, actualiza si necesitas confirmar cambios.\n"
    "Descargar XML no requiere volver a solicitar metadatos."
)


class SeguimientoMetadatos:
    def __init__(self, app):
        self.app = app
        self.activos = {}
        self.lotes = {}
        self.sesion = 0
        self.timer = None

    def detener(self):
        self.sesion += 1
        if self.timer is not None:
            self.app.after_cancel(self.timer)
            self.timer = None
        for revision in self.activos.values():
            revision.firma = None
        self.activos.clear()
        self.lotes.clear()

    def _programar(self, demora=60000):
        if self.activos and self.timer is None:
            self.timer = self.app.after(demora, self._turno)

    @staticmethod
    def clave(p):
        return p.cliente, p.rfc, p.mes[:4]

    def recibir_anual(self, revisiones, plan):
        if not revisiones or self.app._cierre_solicitado:
            return
        clave = self.clave(revisiones[0].periodo)
        if clave[0] != self.app.cliente_actual:
            return
        if len(revisiones) < len(plan.periodos):
            messagebox.showwarning("Metadatos del ejercicio", revisiones[0].mensaje, parent=self.app)
            return
        lote = self.lotes.setdefault(clave, {})
        for r in revisiones:
            lote[r.periodo] = None
        for p in plan.activos:
            if p in self.activos:
                lote[p] = None
        for p, estado in plan.bloqueados.items():
            lote[p] = (False, estado + " · Revisa Descargas SAT.")
        self.recibir(revisiones)

    def _avisar_lotes(self):
        for clave, lote in list(self.lotes.items()):
            if None in lote.values():
                continue
            del self.lotes[clave]
            listos = {sentido: [] for sentido in SENTIDOS}
            errores = {}
            for p in sorted(lote, key=lambda p: p.mes):
                ok, mensaje = lote[p]
                mes = MESES[int(p.mes[-2:])-1]
                if ok:
                    listos[p.direccion].append(mes)
                else:
                    errores.setdefault((p.direccion, mensaje), []).append(mes)
            texto = f"{clave[1]} · {clave[2]}"
            cantidad = sum(len(meses) for meses in listos.values())
            if cantidad:
                texto += f"\nMetadatos listos ({cantidad})"
            for sentido, meses in listos.items():
                if meses:
                    texto += f"\n{sentido} ({len(meses)}) · " + ", ".join(meses)
            if errores:
                detalle = [f"{sentido} · {', '.join(meses)} · {mensaje}"
                           for (sentido, mensaje), meses in errores.items()]
                messagebox.showwarning("Revisar solicitudes del ejercicio",
                                       texto + "\n\n" + "\n".join(detalle), parent=self.app)
            else:
                messagebox.showinfo("Metadatos listos", texto, parent=self.app)

    def recibir(self, revisiones, *, avisar=True):
        avisos = []
        for r in revisiones:
            if r.periodo.cliente != self.app.cliente_actual or self.app._cierre_solicitado:
                r.firma = None
                continue
            anterior = self.activos.pop(r.periodo, None)
            if anterior is not None and anterior is not r:
                anterior.firma = None
            if r.firma is not None:
                self.activos[r.periodo] = r
            elif r.periodo in self.lotes.get(self.clave(r.periodo), {}):
                self.lotes[self.clave(r.periodo)][r.periodo] = (r.lista, r.mensaje)
            elif avisar:
                avisos.append(r)
        self._avisar_lotes()
        if not self.activos:
            self.detener()
        self._programar()
        if avisos:
            texto = "\n".join(f"{r.periodo.mes} · {r.periodo.direccion} · {r.mensaje}" for r in avisos)
            if all(r.lista for r in avisos):
                messagebox.showinfo("Metadatos listos", texto, parent=self.app)
            else:
                messagebox.showwarning("Conciliación SAT", texto, parent=self.app)

    def _turno(self):
        self.timer = None
        app = self.app
        if app._cierre_solicitado or any(p.cliente != app.cliente_actual for p in self.activos):
            self.detener()
            return
        for r in self.activos.values():
            if r.vence <= monotonic():
                r.firma = None
        if app._ocupada or app.grab_current() is not None:
            self._programar(5000)
            return
        lote = list(self.activos.values())
        if not lote:
            return

        def trabajo():
            for revision in lote:
                metadatos.revisar(Config(), revision)
            return lote

        def recibir(resultados):
            vigentes = [r for r in resultados if self.activos.get(r.periodo) is r]
            if not vigentes or app._cierre_solicitado:
                self.detener()
                return
            self.recibir(vigentes)
            app.actualizar_cotejo()
            pantalla = app._pantalla_actual
            if pantalla is app._pantallas.get("cotejo"):
                if getattr(pantalla, "en_fiscal", False):
                    visor = pantalla.fiscal
                    if any(visor.corresponde(r.periodo) and r.firma is None for r in vigentes):
                        visor.cargar(conservar_detalle=True)
                elif pantalla.control_visible() and any(
                    r.firma is None and r.periodo.mes[:4] == pantalla.anio.get()
                    and r.periodo.direccion in pantalla.resumen for r in vigentes
                ):
                    pantalla.cargar("ver")
                elif any(r.periodo in pantalla.periodos_visibles for r in vigentes):
                    if any(r.firma is None for r in vigentes):
                        pantalla.cargar("ver")
                    else:
                        pantalla.actualizar_estado()
            elif pantalla is app._pantallas.get("descargas") and any(r.firma is None for r in vigentes):
                pantalla.al_mostrar()

        if not app.ejecutar(trabajo, recibir, "Consultando metadatos del SAT…"):
            self.detener()
