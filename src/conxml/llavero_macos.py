"""Actualización en sitio de una contraseña genérica del llavero de macOS."""
import ctypes as ct
from contextlib import ExitStack
from ctypes.util import find_library

_ptr = ct.c_void_p
_cf = ct.CDLL(find_library("CoreFoundation"))
_sec = ct.CDLL(find_library("Security"))


def _func(lib, nombre, resultado, *args):
    fn = getattr(lib, nombre)
    fn.argtypes = args
    fn.restype = resultado
    return fn


_release = _func(_cf, "CFRelease", None, _ptr)
_string = _func(_cf, "CFStringCreateWithCString", _ptr, _ptr, ct.c_char_p, ct.c_uint32)
_data = _func(_cf, "CFDataCreate", _ptr, _ptr, ct.c_char_p, ct.c_long)
_dict = _func(_cf, "CFDictionaryCreateMutable", _ptr, _ptr, ct.c_long, _ptr, _ptr)
_set = _func(_cf, "CFDictionarySetValue", None, _ptr, _ptr, _ptr)
_update = _func(_sec, "SecItemUpdate", ct.c_int32, _ptr, _ptr)
_add = _func(_sec, "SecItemAdd", ct.c_int32, _ptr, _ptr)


def _key(nombre):
    return _ptr.in_dll(_sec, nombre)


def guardar(servicio, cuenta, valor):
    """No borrar el registro anterior si macOS rechaza la escritura."""
    with ExitStack() as stack:
        def reservar(objeto):
            if not objeto:
                raise MemoryError()
            stack.callback(_release, objeto)
            return objeto

        # Sin callbacks, los objetos pertenecen a la pila hasta terminar la llamada.
        consulta = reservar(_dict(None, 0, None, None))
        cambios = reservar(_dict(None, 0, None, None))
        _set(consulta, _key("kSecClass"), _key("kSecClassGenericPassword"))
        for campo, texto in (("kSecAttrService", servicio), ("kSecAttrAccount", cuenta)):
            _set(consulta, _key(campo), reservar(_string(None, texto.encode(), 0x08000100)))
        datos = valor.encode()
        secreto = reservar(_data(None, datos, len(datos)))
        _set(cambios, _key("kSecValueData"), secreto)
        estado = _update(consulta, cambios)
        if estado == -25300:  # errSecItemNotFound
            _set(consulta, _key("kSecValueData"), secreto)
            estado = _add(consulta, None)
        if estado:
            raise OSError(estado, "macOS rechazó la escritura en el llavero")
