"""Empaqueta únicamente los archivos públicos de la web para alojamiento estático."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_FILES = ('index.html', 'styles.css', 'app.js', 'config.js')
ASSET_TYPES = {'.png', '.jpg', '.jpeg', '.webp', '.svg', '.ico', '.mp4', '.webm', '.woff', '.woff2', '.css', '.js'}
MAX_FILE = 25 * 1024 * 1024


def package(source: Path, output: Path) -> int:
    if source.is_symlink() or (source / 'assets').is_symlink() or not (source / 'assets').is_dir():
        raise ValueError('La carpeta de recursos públicos debe existir y no ser un enlace.')
    if output.resolve().is_relative_to(source.resolve()):
        raise ValueError('El paquete de salida debe quedar fuera de la carpeta web.')
    files = [source / name for name in PUBLIC_FILES]
    for path in (source / 'assets').rglob('*'):
        if path.is_symlink():
            raise ValueError('La web no puede incluir enlaces a otros archivos o carpetas.')
        if path.name == ".DS_Store":
            continue
        if path.is_file():
            if path.suffix.lower() not in ASSET_TYPES:
                raise ValueError(f'Tipo de recurso no permitido: {path.name}')
            files.append(path)
    for path in files:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
            raise ValueError(f'Recurso ausente, enlazado o mayor a 25 MiB: {path.name}')
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.conxml-web-', suffix='.zip', dir=output.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                archive.write(path, path.relative_to(source).as_posix())
        os.replace(temporary, output)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/conxml-web.zip')
    args = parser.parse_args()
    count = package(ROOT / 'web', args.output)
    print(f'Web lista: {args.output.resolve()} ({count} archivos públicos).')


if __name__ == '__main__':
    main()
