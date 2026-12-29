"""Sonda desechable de benchmark_inicio. Nunca se incluye en la app de distribución."""
import json
import os
from pathlib import Path
import sys
import time
import traceback


def pico_mib():
    if sys.platform == "win32":
        import ctypes as c

        class Contadores(c.Structure):
            _fields_ = [("tamano", c.c_ulong), ("fallos", c.c_ulong),
                        ("pico", c.c_size_t), ("resto", c.c_size_t * 7)]

        contador = Contadores()
        contador.tamano = c.sizeof(contador)
        if not c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1), c.byref(contador), contador.tamano):
            raise c.WinError()
        return contador.pico / 2**20
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == "darwin" else 1024)


def ejecutar(caso, cero):
    from conxml.config import Config
    from conxml.ui import app, inicio, licencias

    primera = caso == "activacion"
    tiempos = {"caso": caso}
    cuadros = {}
    pantallas = []
    errores = []

    def ahora():
        return time.perf_counter() - cero

    class ServicioPrueba:
        required = True
        error = "Activación pendiente. Introduce tu código de licencia."
        vigente = not primera

        def start(self):
            pass

        def allowed(self):
            return self.vigente

        def pending_notice(self):
            return None

        def sync(self, codigo):
            assert codigo == "a" * 43 and not self.vigente
            self.vigente = True

    cliente = ServicioPrueba()
    licencias.get_client = lambda: cliente
    if primera:
        app.ubicacion_lista = lambda: False

        def elegir(_):
            tiempos["carpeta_s"] = ahora()
            return True
        app.preparar_ubicacion = elegir

    leer = app.leer_clientes

    def leer_catalogo(ruta):
        if caso == "lenta":
            time.sleep(5)
        clientes = leer(ruta)
        assert len(clientes) == (0 if primera else 1)
        tiempos["catalogo_s"] = ahora()
        return clientes

    app.leer_clientes = leer_catalogo

    class Medida(inicio.PantallaInicio):
        def __init__(self, raiz):
            assert cliente.vigente and not pantallas
            super().__init__(raiz)
            assert self.ventana is not None
            tiempos.update(bienvenida_s=ahora(), cuadros_archivo=self.animacion.n_frames,
                           sonido_iniciado=self.detener_audio is not None, tamano=self.tamano)
            self.cpu = time.process_time()
            pantallas.append(self)

        def _dibujar(self, imagen):
            super()._dibujar(imagen)
            if imagen is self.animacion:
                cuadros.setdefault(imagen.tell(), (ahora(), imagen.info["timestamp"]))

        def _esperar(self, t):
            tiempos.setdefault("indicador_s", ahora())
            super()._esperar(t)

        def _al_destruir(self, evento):
            if evento.widget is self.ventana:
                tiempos["fin_s"] = ahora()
                tiempos["antes_fundido_s"] = self.fundido - self.inicio
                tiempos["fundido_s"] = time.monotonic() - self.fundido
                tiempos["cpu_bienvenida_s"] = time.process_time() - self.cpu
            super()._al_destruir(evento)

    app.PantallaInicio = Medida
    bucle = app.ctk.CTk.mainloop

    def observar(raiz):
        def error(tipo, exc, traza):
            errores.append("".join(traceback.format_exception(tipo, exc, traza)))
            raiz.destroy()

        def comprobar():
            vista = raiz._license_view
            if primera and "licencia_s" not in tiempos and vista.window and vista.window.winfo_viewable():
                assert not pantallas and not Config().db_path.exists()
                tiempos["licencia_s"] = ahora()
                vista.code.delete(0, "end")
                vista.code.insert(0, "a" * 43)
                vista.activate.invoke()
            if pantallas and pantallas[0].ventana is None and raiz.winfo_viewable():
                if raiz._selector_inicial.winfo_viewable() and raiz.grab_current() is None:
                    tiempos["selector_s"] = ahora()
                    tiempos["cpu_proceso_s"] = time.process_time()
                    tiempos["pico_mib"] = pico_mib()
                    raiz.destroy()
                    return
            raiz.after(12, comprobar)

        raiz.report_callback_exception = error
        raiz.after(1, comprobar)
        raiz.after(20000, lambda: error(TimeoutError, TimeoutError("Selector no disponible"), None))
        bucle(raiz)

    app.ctk.CTk.mainloop = observar
    app.main()
    if errores:
        raise RuntimeError(errores[0])
    assert "selector_s" in tiempos and tiempos["antes_fundido_s"] >= 4
    assert ("indicador_s" in tiempos) == (caso == "lenta")
    if primera:
        assert tiempos["licencia_s"] < tiempos["bienvenida_s"] < tiempos["carpeta_s"]
    else:
        assert tiempos["catalogo_s"] < tiempos["fin_s"]
    # La pausa final del logotipo y los cuadros repetidos no son pérdidas.
    tiempos["cuadros_dibujados"] = len(cuadros)
    retrasos = sorted((instante - tiempos["bienvenida_s"]) * 1000 - marca
                      for instante, marca in cuadros.values())
    tiempos["demora_p95_ms"] = retrasos[int(.95 * (len(retrasos) - 1))]
    tiempos["demora_max_ms"] = max(retrasos)
    return {k: round(v, 3) if isinstance(v, float) else v for k, v in tiempos.items()}


if __name__ == "__main__":
    caso, archivo, cero = sys.argv[1:]
    ruta = Path(archivo)
    assert all(Path(os.environ[f"CONXML_{k}_DIR"]).parent == ruta.parent for k in ("DATA", "LOG", "UPDATES"))
    try:
        datos = ejecutar(caso, float(cero))
    except Exception:
        datos = {"error": traceback.format_exc()}
    ruta.write_text(json.dumps(datos), encoding="utf-8")
