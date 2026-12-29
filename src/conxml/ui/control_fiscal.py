"""Revisión periódica local mientras la ventana de ConXml está abierta."""
from collections import deque
from pathlib import Path
import sqlite3
import tkinter as tk

from conxml import estado_local, expediente, vencimientos
from conxml.catalog.db import Catalogo
from conxml.config import Config
from conxml.sat import buzon


class ControlFiscal:
    def __init__(self, app):
        self.app = app
        self.config = Config()
        self.entrada = self.config.base / "Entrada fiscal"
        self.vigencias = []
        self.resultados = {}
        self.procesados = {}
        self.cola = deque()
        self.error = ""
        self.plazo = estado_local.cargar().get("aviso_certificados", 30)
        if self.plazo not in vencimientos.PLAZOS:
            self.plazo = 30
        self._revision_buzon = None
        self._periodico = self.app.after(1500, self._ciclo)
        self._pendiente = None
        tk.Misc.bind(app, "<Destroy>", self._detener, add="+")

    def _detener(self, evento):
        if evento.widget is self.app:
            for tarea in (self._periodico, self._pendiente):
                if tarea:
                    self.app.after_cancel(tarea)

    def clientes(self):
        with Catalogo(self.app.db_path, solo_lectura=True) as db:
            return db.clientes_detalle()

    def _ciclo(self):
        try:
            if not self.app._ocupada and not self.cola:
                self.error = ""
                self.actualizar_buzon()
                self.actualizar()
                if self.entrada.is_dir():
                    self.examinar()
        except (sqlite3.Error, OSError) as exc:
            self.error = str(exc)
            self._notificar()
        finally:
            self._periodico = self.app.after(60000, self._ciclo)

    def actualizar_buzon(self):
        with Catalogo(self.app.db_path, solo_lectura=True) as cat:
            alertas = buzon.alertas(cat.conn)
            ultima = cat.conn.execute("SELECT max(id) FROM buzon_revisiones").fetchone()[0] if cat.conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='buzon_revisiones'").fetchone() else None
        total = len(alertas)
        self.app.avisos_fiscales["buzon"] = total
        if (ultima, total) != self._revision_buzon:
            self._revision_buzon = (ultima, total)
            if self.app._clave_pantalla == "buzon":
                self.app._pantalla_actual.al_mostrar()

    def actualizar(self):
        tipos = estado_local.cargar().get("tipos_certificados", {})
        try:
            clientes = self.clientes()
        except sqlite3.Error as exc:
            self.error = str(exc)
            self._notificar()
            return
        self.error = ""
        self.vigencias = vencimientos.revisar(self.config, clientes, self.plazo, tipos or {})
        cantidad = sum(v.estado in vencimientos.ALERTAS for v in self.vigencias)
        self.app.avisos_fiscales["vencimientos"] = cantidad
        self._notificar()

    def _notificar(self):
        self.pendientes_clasificacion = sum(
            r.estado == "Pendiente" for r in self.resultados.values())
        self.app.actualizar_avisos_fiscales()
        if self.app._clave_pantalla == "vencimientos":
            self.app._pantalla_actual.refrescar()

    def examinar(self, forzar=False):
        entradas = {p for p in self.entrada.iterdir()
                    if p.suffix.lower() in (".pdf", ".cer") and p.is_file() and not p.is_symlink()}
        for ruta in set(self.resultados) - entradas:
            if ruta.parent == self.entrada:
                self.resultados.pop(ruta)
                self.procesados.pop(ruta, None)
        self.agregar(sorted(entradas), forzar)

    def agregar(self, rutas, forzar=True):
        activa = bool(self.cola)
        en_cola = {ruta for ruta, _ in self.cola}
        for ruta in rutas:
            ruta = Path(ruta)
            if ruta in en_cola:
                continue
            try:
                info = ruta.stat()
                marca = info.st_size, info.st_mtime_ns
                if not forzar and self.procesados.get(ruta) == marca:
                    continue
                self.cola.append((ruta, marca))
            except OSError as exc:
                self.resultados[ruta] = expediente.Resultado(ruta, "Pendiente", str(exc))
        if not activa and self.cola:
            try:
                self._lote = self.clientes()
            except sqlite3.Error as exc:
                self.error = str(exc)
                self.cola.clear()
            else:
                self._pendiente = self.app.after(10, self._siguiente)
        self._notificar()

    def _siguiente(self):
        # PDFium comparte estado con el visor. Procesar de uno en uno en el hilo Tk.
        if self.app._ocupada:
            self._pendiente = self.app.after(500, self._siguiente)
            return
        self._pendiente = None
        ruta, marca = self.cola.popleft()
        resultado = expediente.archivar(self.config, self._lote, ruta)
        self.resultados.pop(ruta, None)
        self.resultados[ruta] = resultado
        self.procesados[ruta] = marca
        if self.cola:
            self._pendiente = self.app.after(10, self._siguiente)
        else:
            self.actualizar()
            if self.app._clave_pantalla in ("constancia", "opinion", "certificados"):
                self.app._pantalla_actual.al_mostrar()
