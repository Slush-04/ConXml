# -*- mode: python ; coding: utf-8 -*-
# Spec de PyInstaller multiplataforma para ConXml:
#   - En Windows: genera conxml.exe (GUI) y conxml-cli.exe (consola)
#   - En macOS:   genera ConXml.app (GUI nativa .app) y conxml-cli (consola)
# Uso: python -m PyInstaller --noconfirm --clean conxml.spec

import os
import sys
import subprocess
import runpy
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# La compilación nunca necesita el llavero ni la clave privada del editor.
update_keys = runpy.run_path('src/conxml/update_trust.py')['TRUSTED_UPDATE_KEYS']
if not update_keys or any(not isinstance(value, bytes) or len(value) != 32 for value in update_keys.values()):
    raise RuntimeError('Falta configurar la clave pública de actualización; compilación abortada.')

excludes = ["pytest", "_pytest", "tests"]

ICONO_ICO = "src/conxml/ui/assets/logo_conxml.ico"
ICONO_PNG = "src/conxml/ui/assets/logo_conxml.png"
ICONO_ICNS = "src/conxml/ui/assets/logo_conxml.icns"

icono_principal = ICONO_ICNS if (sys.platform == "darwin" and os.path.exists(ICONO_ICNS)) else ICONO_ICO

datas_sat = [("src/conxml/sat/gsrsaovsslca2018.pem", "conxml/sat")]

datas_gui = datas_sat + [
    ("src/conxml/ui/assets/boton_*.png", "assets"),
    (ICONO_ICO, "assets"),
    (ICONO_PNG, "assets"),
    ("src/conxml/ui/assets/inicio.webp", "assets"),
    ("src/conxml/ui/assets/inicio_luz.webp", "assets"),
    ("src/conxml/ui/assets/inicio.wav", "assets"),
    ("src/conxml/ui/assets/introduccion.mp4", "assets"),
    ("src/conxml/ui/native/Introduccion.ps1", "assets"),
]
if os.path.exists(ICONO_ICNS):
    datas_gui.append((ICONO_ICNS, "assets"))

# Incluir recursos de CustomTkinter (fuentes, temas JSON)
datas_gui += collect_data_files("customtkinter")
datas_gui += collect_data_files("tzdata")

# En macOS no se recomienda UPX porque puede invalidar binarios Mach-O
usar_upx = False if sys.platform == "darwin" else True

binaries_gui = []
if sys.platform == "darwin":
    # PDFKit dibuja directamente el documento vectorial a resolución Retina.
    os.makedirs("build/native", exist_ok=True)
    visor_nativo = "build/native/conxml-pdf-viewer"
    subprocess.run(["xcrun", "swiftc", "-O", "-module-cache-path", "build/native/swift-cache",
                    "src/conxml/ui/native/VisorPDF.swift", "-o", visor_nativo], check=True)
    binaries_gui.append((visor_nativo, "assets"))
    intro_nativa = "build/native/conxml-intro-player"
    subprocess.run(["xcrun", "swiftc", "-O", "-module-cache-path", "build/native/swift-cache",
                    "src/conxml/ui/native/Introduccion.swift", "-o", intro_nativa], check=True)
    binaries_gui.append((intro_nativa, "assets"))

a_gui = Analysis(
    ["src/conxml/ui_main.py"],
    pathex=["src"],
    binaries=binaries_gui,
    datas=datas_gui,
    # ReportLab carga por nombre los tipos de código de barras al importar QR.
    hiddenimports=["customtkinter", "darkdetect", "conxml.update_trust", "PIL.WebPImagePlugin"] + collect_submodules("reportlab.graphics.barcode"),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

a_cli = Analysis(
    ["src/conxml/cli.py"],
    pathex=["src"],
    binaries=[],
    datas=datas_sat,
    hiddenimports=["conxml.update_trust"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

# Sustituir el módulo de política en el archivo Python de ambos ejecutables.
# Solo contiene URL y claves públicas; nunca empaquetar tokens ni claves privadas.
edition = os.environ.get("CONXML_EDITION", "trial")
if edition == "commercial":
    trial_config = os.environ.get("CONXML_COMMERCIAL_CONFIG")
else:
    trial_config = os.environ.get("CONXML_TRIAL_CONFIG", "config/licensing-trial.json")
if not trial_config or not os.path.isfile(trial_config):
    raise RuntimeError("Se requiere una política de licencia válida para distribuir ConXml.")
if trial_config:
    import runpy
    distribution = runpy.run_path("scripts/trial_distribution.py")
    policy = distribution["generate"](trial_config, f"build/{edition}/distribucion.py", edition)
    for analysis in (a_gui, a_cli):
        distribution["embed_policy"](analysis, policy)

pyz_gui = PYZ(a_gui.pure)
pyz_cli = PYZ(a_cli.pure)
from PyInstaller.archive.readers import ZlibArchiveReader
for archive in (pyz_gui, pyz_cli):
    embedded = {}
    code = ZlibArchiveReader(str(archive.name)).extract('conxml.update_trust')
    if code is None:
        raise RuntimeError('Falta la clave pública de actualización en el ejecutable.')
    exec(code, embedded)
    if embedded.get('TRUSTED_UPDATE_KEYS') != update_keys:
        raise RuntimeError('La clave pública empaquetada no coincide; compilación abortada.')
if trial_config:
    for archive in (pyz_gui, pyz_cli):
        distribution["verify_archive"](archive.name, policy)
    print(f"Política {edition} verificada en GUI y CLI.")

if sys.platform == "darwin":
    # Los bundles .app de macOS deben contener el layout onedir. Empaquetar
    # todo dentro de un ejecutable onefile provoca fallos de LaunchServices.
    exe_gui = EXE(
        pyz_gui,
        a_gui.scripts,
        [],
        exclude_binaries=True,
        name="conxml",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=usar_upx,
        console=False,
        icon=icono_principal,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
    coll_gui = COLLECT(
        exe_gui,
        a_gui.binaries,
        a_gui.datas,
        strip=False,
        upx=usar_upx,
        name="conxml",
    )
else:
    exe_gui = EXE(
        pyz_gui,
        a_gui.scripts,
        a_gui.binaries,
        a_gui.datas,
        [],
        name="conxml",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=usar_upx,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        icon=icono_principal,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )

exe_cli = EXE(
    pyz_cli,
    a_cli.scripts,
    a_cli.binaries,
    a_cli.datas,
    [],
    name="conxml-cli",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=usar_upx,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    icon=icono_principal,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

# En macOS empaquetamos el ejecutable gráfico como ConXml.app
if sys.platform == "darwin":
    app = BUNDLE(
        coll_gui,
        name="ConXml.app",
        icon=icono_principal if os.path.exists(icono_principal) else None,
        bundle_identifier="com.conxml.app",
        info_plist={
            "CFBundleName": "ConXml",
            "CFBundleDisplayName": "ConXml",
            "CFBundleIdentifier": "com.conxml.app",
            "CFBundleVersion": "0.2.32",
            "CFBundleShortVersionString": "0.2.32",
            "NSHighResolutionCapable": "True",
            "NSRequiresAquaSystemAppearance": "False",
            "LSMinimumSystemVersion": "10.15",
        },
    )
