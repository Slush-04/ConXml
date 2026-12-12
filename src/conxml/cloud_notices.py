"""Bandeja persistente de avisos cloud; confirmar solo después de guardar/mostrar."""
from __future__ import annotations

import json
import threading
from uuid import UUID

from conxml.monitoreo import save_record


def identifier(value):
    return isinstance(value, str) and str(UUID(value)) == value


class NoticeInbox:
    def __init__(self, directory):
        self.path = directory / 'cloud-notices.json'
        self.lock = threading.RLock()
        self.rows = {}
        try:
            with self.path.open('rb') as stream:
                raw = stream.read(1048577)
            if len(raw) > 1048576:
                raise ValueError('Bandeja demasiado grande')
            rows = json.loads(raw)
            if not isinstance(rows, list) or len(rows) > 100:
                raise ValueError('Bandeja inválida')
            for row in rows:
                self.validate(row)
                if type(row.get('displayed')) is not bool or row['id'] in self.rows:
                    raise ValueError('Bandeja inválida')
                self.rows[row['id']] = row
        except FileNotFoundError:
            pass
        except (ValueError, TypeError, UnicodeError):
            # La bandeja no concede permisos. No bloquear licencias por este archivo;
            # los avisos no confirmados se volverán a entregar desde el servidor.
            self.rows = {}

    @staticmethod
    def validate(row):
        if (not isinstance(row, dict) or not identifier(row.get('id')) or
                not isinstance(row.get('text'), str) or not 1 <= len(row['text']) <= 1000 or
                any(ord(c) < 32 or ord(c) == 127 for c in row['text']) or
                type(row.get('expires_at')) is not int or not 0 < row['expires_at'] <= 253402300799):
            raise ValueError('Aviso cloud inválido')

    def accept(self, response, sent, now):
        if response is None:
            return
        if (not isinstance(response, dict) or response.get('schema') != 1 or
                not isinstance(response.get('messages'), list) or len(response['messages']) > 3 or
                not isinstance(response.get('acknowledged'), list) or len(response['acknowledged']) > 20):
            raise ValueError('Respuesta de avisos inválida')
        for row in response['messages']:
            self.validate(row)
        if any(not identifier(i) for i in response['acknowledged']):
            raise ValueError('Confirmación inválida')
        confirmed = set(response['acknowledged']) & {a['id'] for a in sent if a['state'] == 'displayed'}
        with self.lock:
            rows = {i: dict(r) for i, r in self.rows.items() if i not in confirmed and r['expires_at'] > now}
            for row in response['messages']:
                if row['expires_at'] > now and row['id'] not in rows and row['id'] not in confirmed:
                    rows[row['id']] = {**row, 'displayed': False}
            if len(rows) > 100:
                raise ValueError('Bandeja llena')
            save_record(list(rows.values()), self.path)
            self.rows = rows

    def acknowledgments(self):
        with self.lock:
            # Dar prioridad a las confirmaciones finales para liberar la cola.
            rows = sorted(self.rows.values(), key=lambda r: not r['displayed'])[:20]
            return [{'id': r['id'], 'state': 'displayed' if r['displayed'] else 'received'} for r in rows]

    def pending(self, now):
        with self.lock:
            return next((dict(r) for r in self.rows.values() if not r['displayed'] and r['expires_at'] > now), None)

    def displayed(self, identifier):
        with self.lock:
            rows = {i: dict(r) for i, r in self.rows.items()}
            if identifier in rows:
                rows[identifier]['displayed'] = True
                save_record(list(rows.values()), self.path)
                self.rows = rows
