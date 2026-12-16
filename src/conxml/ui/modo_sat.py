"""Selector compartido por las fichas y la cola de trámites."""
import customtkinter as ctk

from conxml.ui import theme as th
from conxml.ui.widgets import BarraAdaptable, PanelCard, texto_adaptable

AUTO = "Automática"
SEMI = "Semiautomática"


class ModoSAT(PanelCard):
    def __init__(self, parent, cambiar):
        super().__init__(parent)
        self.cambiar = cambiar
        barra = BarraAdaptable(self)
        barra.pack(fill="x", padx=16, pady=(12, 4))
        barra.agregar(ctk.CTkLabel(barra, text="Modo de descarga", text_color=th.TEXTO,
                                  font=(th.FUENTE, 14, "bold")))
        self.selector = barra.agregar(ctk.CTkSegmentedButton(
            barra, values=[AUTO, SEMI], height=34, command=self.elegir,
            font=(th.FUENTE, 13, "bold"), fg_color=th.BORDE,
            unselected_color=th.TEXTO_SECUNDARIO, unselected_hover_color=th.TEXTO,
            selected_color=th.PRIMARIO, selected_hover_color=th.PRIMARIO_HOVER,
            text_color="white"))
        self.ayuda = ctk.CTkLabel(self, text="", anchor="w", justify="left", text_color=th.TEXTO_SECUNDARIO)
        self.ayuda.pack(fill="x", padx=16, pady=(0, 10))
        texto_adaptable(self.ayuda, self, 36)
        self.elegir(AUTO, avisar=False)

    def elegir(self, modo, avisar=True):
        self.selector.set(modo)
        self.ayuda.configure(text=(
            "Ingresa la contraseña de la e.firma en ConXml para cada trámite. Solo intervienes en el portal si se solicita verificación."
            if modo == AUTO else
            "Inicia sesión en el navegador del SAT para cada trámite. ConXml genera el PDF, verifica el RFC y lo archiva."
        ))
        if avisar:
            self.cambiar()

    @property
    def automatica(self):
        return self.selector.get() == AUTO
