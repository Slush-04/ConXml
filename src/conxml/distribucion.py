"""Política incluida en el paquete. No se lee desde datos, backups ni variables de entorno.

Este archivo solo se usa al ejecutar desde fuentes. El empaquetado exige una
política trial o commercial, comprobada en los dos ejecutables.
"""
MODE = 'development'
SERVICE_URL = ''
TRUSTED_KEYS: dict[str, bytes] = {}
