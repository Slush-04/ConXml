import pytest

from conxml.sat.lector_buzon import pendientes_notificaciones

URL = "https://agr.siat.sat.gob.mx/PTSC/notificacionElectronica/faces/Pages/principalNotificaciones.jsf?showMessages=false"
RFC = "AAA010101AAA"
BASE = [f"Destinatario: {RFC}", "8 Total de notificaciones:", "Notificaciones:"]


@pytest.mark.parametrize("n", [0, 1, 17])
def test_ignora_total_historico(n):
    assert pendientes_notificaciones(URL, BASE + [f"Pendientes ({n})", "Notificados"], RFC) == n


@pytest.mark.parametrize("extra", [[], ["Pendientes"], ["Pendientes (-1)"], ["Pendientes (0)", "Pendientes (1)"],
                                  ["Pendientes (0)", "Destinatario: BBB020202BBB"]])
def test_nunca_infiere_cero(extra):
    with pytest.raises(ValueError):
        pendientes_notificaciones(URL, BASE + extra, RFC)


@pytest.mark.parametrize("url,rfc", [(URL, "BBB020202BBB"), (URL.replace("https:", "http:"), RFC),
                                     (URL.replace("gob.mx", "gob.mx.example.org"), RFC)])
def test_rechaza_origen_o_cliente_distinto(url, rfc):
    with pytest.raises(ValueError):
        pendientes_notificaciones(url, BASE + ["Pendientes (0)"], rfc)
