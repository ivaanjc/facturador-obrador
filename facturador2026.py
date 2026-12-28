"""
Facturación Obrador Belis — aplicación de escritorio (PC / Windows).

Misma funcionalidad que la versión original 1.0.2 del repositorio
ivaanjc/facturador-obrador, con un diseño renovado:

- Factura simplificada y ticket de venta en PDF de 80 x 220 mm.
- El contenido del PDF se mantiene dentro de 70 mm (de 5 a 75 mm),
  es decir, dentro del área imprimible real de 72 mm de la
  Epson TM-T20, para que la impresora no se coma los bordes.
- Gestión de clientes y productos guardados en clientes.json y
  productos.json, junto al ejecutable (compatibles con los de la
  versión anterior y con los de la app Android).
- Contador anual de facturas en config.json. El móvil es el maestro:
  el puente del PC actualiza ese archivo con el contador del móvil y
  esta aplicación lo relee sola (cada pocos segundos, al recuperar el
  foco y antes de generar), sin que el contador retroceda nunca.
- Actualización automática desde el botón «Buscar actualización»:
  descarga la nueva versión de GitHub, sustituye el ejecutable y
  reinicia la aplicación, sin tocar clientes, productos ni contador.
- Los PDF se guardan como en el móvil: en la carpeta de cada cliente
  directamente en el Escritorio (Escritorio\\<Cliente>\\), con nombre
  Factura_<Cliente>_<día>_<mes>_<año>.pdf (o Ticket_...), añadiendo
  _2, _3, etc. si ya existe un archivo con ese nombre ese día.
"""

import copy
import datetime
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.request

from fpdf import FPDF
from PySide6.QtCore import (
    QEvent,
    QPoint,
    QObject,
    QStandardPaths,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QCompleter,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# --- CONTROL DE VERSIONES Y ACTUALIZACIONES ---
VERSION_ACTUAL = "2.0.5"
URL_VERSION_REMOTA = (
    "https://raw.githubusercontent.com/ivaanjc/facturador-obrador/main/version.json"
)
URL_RELEASES_GITHUB = (
    "https://github.com/ivaanjc/facturador-obrador/releases/latest/download/"
    "facturador2026.exe"
)

EMISOR_POR_DEFECTO = (
    "Obrador Belis (Belen Contrera Tubio)\n"
    "NIF: 28923218M\n"
    "Nº Reg. Sanitario: 41930-00511\n"
    "Domicilio: Avenida Aljarafe 43, Bormujos"
)

CLIENTES_POR_DEFECTO = [{"nombre": "Cliente Mostrador", "nif": "", "domicilio": ""}]
PRODUCTOS_POR_DEFECTO = [
    {"desc": "Cafe con Leche", "precio": 1.50, "iva": 10},
    {"desc": "Tarta de Queso", "precio": 4.00, "iva": 10},
    {"desc": "Refresco", "precio": 2.00, "iva": 21},
]

# --- RESOLUCIÓN DE RUTAS ---
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
    ASSET_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    ASSET_DIR = BASE_DIR


def buscar_recurso(*nombres):
    """Busca un recurso (logo, icono) en las carpetas conocidas."""
    for carpeta in (ASSET_DIR, BASE_DIR):
        for nombre in nombres:
            ruta = os.path.join(carpeta, nombre)
            if os.path.exists(ruta):
                return ruta
    return os.path.join(BASE_DIR, nombres[0])


LOGO_FILE = buscar_recurso("logo.png", os.path.join("fuentes-letra", "logo.png"))
LOGO_MARCA_FILE = buscar_recurso("logo_marca.png", "logo.png")
ICO_FILE = buscar_recurso(
    "icono.ico", os.path.join("fuentes-letra", "icono.ico"), "icono.png"
)
FLECHA_FILE = buscar_recurso("flecha.png")

CLIENTES_FILE = os.path.join(BASE_DIR, "clientes.json")
PRODUCTOS_FILE = os.path.join(BASE_DIR, "productos.json")
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")


# --- PERSISTENCIA DE DATOS JSON ---
def cargar_json(ruta, datos_defecto):
    if not os.path.exists(ruta):
        guardar_json(ruta, copy.deepcopy(datos_defecto))
        return copy.deepcopy(datos_defecto)
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            contenido = f.read().strip()
            if not contenido:
                guardar_json(ruta, copy.deepcopy(datos_defecto))
                return copy.deepcopy(datos_defecto)
            return json.loads(contenido)
    except Exception as e:
        QMessageBox.warning(
            None,
            "Aviso de lectura",
            f"No se pudo leer '{os.path.basename(ruta)}': {e}.\n"
            "Se usarán datos temporales.",
        )
        return copy.deepcopy(datos_defecto)


def guardar_json(ruta, datos):
    try:
        directorio = os.path.dirname(ruta)
        if directorio:
            os.makedirs(directorio, exist_ok=True)
        temporal = ruta + ".tmp"
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(datos, f, indent=4, ensure_ascii=False)
        os.replace(temporal, ruta)
        return True
    except Exception as e:
        QMessageBox.critical(
            None,
            "Error al guardar",
            f"No se pudo guardar en '{os.path.basename(ruta)}': {e}",
        )
        return False


# --- UTILIDADES ---
def parse_version(v_str):
    try:
        limpio = str(v_str).strip().lstrip("v")
        return tuple(int(x) for x in limpio.split("."))
    except Exception:
        return (0, 0, 0)


def parse_numero(texto):
    return float(str(texto).strip().replace(",", "."))


def parse_iva(texto):
    valor = parse_numero(texto)
    if valor != int(valor):
        raise ValueError("El IVA debe ser un número entero")
    return int(valor)


def euros(valor):
    return f"{valor:.2f} €".replace(".", ",")


def texto_pdf(texto):
    """Deja el texto en caracteres que la fuente Helvetica del PDF admite."""
    texto = str(texto).replace("€", "EUR").replace("“", '"').replace("”", '"')
    texto = texto.replace("‘", "'").replace("’", "'").replace("–", "-")
    try:
        texto.encode("cp1252")
        return texto
    except UnicodeEncodeError:
        normalizado = unicodedata.normalize("NFKD", texto)
        return normalizado.encode("cp1252", "ignore").decode("cp1252")


def nombre_archivo_cliente(nombre_cli):
    nombre_base = nombre_cli.split("(")[0].strip() if nombre_cli else "Cliente"
    partes = [p for p in nombre_base.split() if p]
    nombre_con_guiones = "_".join(partes)
    limpio = "".join(
        c for c in nombre_con_guiones if c.isalnum() or c in ("_", "-")
    ).strip()
    return limpio or "Cliente"


def nombre_carpeta_cliente(nombre_cli):
    """Nombre de la carpeta del cliente en el Escritorio.

    Como en el móvil y en el puente: se conservan espacios y acentos
    y solo se sustituyen los caracteres que Windows no admite en un
    nombre de carpeta. Sin cliente, "Cliente Mostrador".
    """
    nombre_base = nombre_cli.split("(")[0].strip() if nombre_cli else ""
    invalidos = '<>:"/\\|?*'
    limpio = "".join(
        "_" if (c in invalidos or ord(c) < 32) else c for c in nombre_base
    ).strip().rstrip(". ")
    if not limpio:
        return "Cliente Mostrador"
    # Nombres reservados de Windows (CON, PRN, COM1, ...).
    reservados = {"CON", "PRN", "AUX", "NUL"} | {
        f"{prefijo}{i}" for prefijo in ("COM", "LPT") for i in range(1, 10)
    }
    if limpio.split(".")[0].upper() in reservados:
        limpio += "_"
    return limpio


def carpeta_escritorio():
    """Escritorio del usuario, aunque esté redirigido (OneDrive)."""
    ruta = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DesktopLocation
    )
    return ruta or BASE_DIR


def preparar_ruta_salida(nombre_cli, nombre_salida):
    """Ruta final del PDF: Escritorio\\<Cliente>\\<nombre>, sin pisar.

    Crea la carpeta del cliente en el Escritorio si no existe; si no
    se puede, guarda junto a la aplicación. Si ya hay un archivo con
    ese nombre (otra factura del mismo cliente el mismo día), añade
    _2, _3, etc. Devuelve (ruta, nombre_final, dónde_se_guarda).
    """
    carpeta_cliente = nombre_carpeta_cliente(nombre_cli)
    carpeta = os.path.join(carpeta_escritorio(), carpeta_cliente)
    donde = f"Escritorio\\{carpeta_cliente}"
    try:
        os.makedirs(carpeta, exist_ok=True)
    except OSError:
        carpeta = BASE_DIR
        donde = "la carpeta de la aplicación"
    ruta = os.path.join(carpeta, nombre_salida)
    if os.path.exists(ruta):
        raiz, extension = os.path.splitext(ruta)
        sufijo = 2
        while os.path.exists(f"{raiz}_{sufijo}{extension}"):
            sufijo += 1
        ruta = f"{raiz}_{sufijo}{extension}"
    return ruta, os.path.basename(ruta), donde


def calcular_totales(items):
    base = sum(i["subtotal"] for i in items)
    iva_total = sum(i["subtotal"] * (i["iva"] / 100) for i in items)
    desglose = {}
    for it in items:
        desglose[it["iva"]] = desglose.get(it["iva"], 0) + it["subtotal"]
    return base, iva_total, base + iva_total, desglose


# --- GENERADOR DE PDF (80 mm, pensado para la Epson TM-T20) ---
# Papel de 80 mm, área imprimible real de 72 mm (de 4 a 76 mm).
# Todo el contenido va de 5 a 75 mm (70 mm de ancho), con 1 mm de
# seguridad a cada lado dentro del área imprimible, para que los
# bordes y las líneas no se corten al imprimir.
ANCHO_PAGINA = 80
MARGEN_LATERAL = 5
ANCHO_CONTENIDO = ANCHO_PAGINA - 2 * MARGEN_LATERAL  # 70 mm
# Artículo, Cant, Precio, IVA, Total
ANCHOS_COLUMNAS = (25, 9.5, 13.5, 8, 14)


class TicketPDF(FPDF):
    def __init__(self):
        super().__init__(orientation="P", unit="mm", format=(80, 220))
        self.set_auto_page_break(auto=True, margin=5)
        self.set_margins(MARGEN_LATERAL, 4, MARGEN_LATERAL)

    def _cabecera_tabla(self):
        self.set_font("Helvetica", "B", 8)
        titulos = ("Articulo", "Cant", "Precio", "IVA", "Total")
        alineaciones = ("L", "C", "R", "C", "R")
        for ancho, titulo, alineacion in zip(
            ANCHOS_COLUMNAS, titulos, alineaciones
        ):
            self.cell(ancho, 4.5, titulo, border="TB", align=alineacion)
        self.ln(5.5)

    def generar(
        self,
        es_factura,
        num_doc,
        emisor,
        cliente,
        items,
        base,
        total_iva,
        total,
        iva_desglose,
        ruta_salida,
    ):
        self.add_page()

        # 1. Logo, separado del encabezado
        if os.path.exists(LOGO_FILE):
            try:
                ancho_logo = 28
                x_centrado = (ANCHO_PAGINA - ancho_logo) / 2
                self.image(LOGO_FILE, x=x_centrado, w=ancho_logo)
                self.ln(3)
            except Exception:
                pass

        # 2. Título y fecha
        self.set_font("Helvetica", "B", 11)
        titulo = (
            f"FACTURA SIMPLIFICADA: {num_doc}"
            if es_factura
            else f"TICKET DE VENTA: {num_doc}"
        )
        self.multi_cell(ANCHO_CONTENIDO, 4.5, texto_pdf(titulo), align="C")
        self.ln(1)

        self.set_font("Helvetica", "", 8)
        fecha_hora = datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        self.cell(
            ANCHO_CONTENIDO, 4, f"Fecha: {fecha_hora}", ln=True, align="C"
        )
        self.ln(2)

        # 3. Emisor
        self.set_font("Helvetica", "B", 9)
        self.cell(ANCHO_CONTENIDO, 4.5, "DATOS DEL EMISOR", ln=True, border="B")
        self.set_font("Helvetica", "", 8.5)
        self.multi_cell(ANCHO_CONTENIDO, 4, texto_pdf(emisor))
        self.ln(2)

        # 4. Cliente (solo en factura)
        if es_factura and cliente.get("nombre"):
            self.set_font("Helvetica", "B", 9)
            self.cell(ANCHO_CONTENIDO, 4.5, "CLIENTE", ln=True, border="B")
            self.set_font("Helvetica", "", 8.5)
            info_cli = (
                f"{cliente['nombre']}\n"
                f"NIF/CIF: {cliente.get('nif', '')}\n"
                f"Dir: {cliente.get('domicilio', '')}"
            )
            self.multi_cell(ANCHO_CONTENIDO, 4, texto_pdf(info_cli))
            self.ln(2)

        # 5. Tabla de artículos
        self._cabecera_tabla()
        self.set_font("Helvetica", "", 8)
        for it in items:
            if self.get_y() > 195:
                self.add_page()
                self._cabecera_tabla()
                self.set_font("Helvetica", "", 8)

            x_ini, y_ini = self.get_x(), self.get_y()
            self.multi_cell(ANCHOS_COLUMNAS[0], 4, texto_pdf(it["desc"]))
            y_fin = self.get_y()

            self.set_xy(x_ini + ANCHOS_COLUMNAS[0], y_ini)
            self.cell(ANCHOS_COLUMNAS[1], 4, f"{it['cant']:.1f}", align="C")
            self.cell(ANCHOS_COLUMNAS[2], 4, f"{it['precio']:.2f}", align="R")
            self.cell(ANCHOS_COLUMNAS[3], 4, f"{it['iva']}%", align="C")
            self.cell(ANCHOS_COLUMNAS[4], 4, f"{it['total']:.2f}", align="R")
            self.set_y(max(y_fin, y_ini + 4.5))
            self.set_x(MARGEN_LATERAL)

        self.ln(2)
        self.line(MARGEN_LATERAL, self.get_y(), ANCHO_PAGINA - MARGEN_LATERAL, self.get_y())
        self.ln(2)

        if self.get_y() > 175:
            self.add_page()

        # 6. Totales
        self.set_font("Helvetica", "", 9)
        self.cell(42, 4.5, "Base Imponible:")
        self.cell(28, 4.5, f"{base:.2f} EUR", align="R", ln=True)
        self.cell(42, 4.5, "Cuota IVA:")
        self.cell(28, 4.5, f"{total_iva:.2f} EUR", align="R", ln=True)

        self.set_font("Helvetica", "B", 10)
        self.cell(42, 6, "TOTAL:")
        self.cell(28, 6, f"{total:.2f} EUR", align="R", ln=True)

        # 7. Desglose de IVA
        if iva_desglose:
            self.set_font("Helvetica", "", 7.5)
            self.ln(1)
            for tipo, b in sorted(iva_desglose.items()):
                c = b * (tipo / 100)
                self.cell(
                    ANCHO_CONTENIDO,
                    3.5,
                    f"IVA {tipo}%: Base {b:.2f} EUR | Cuota {c:.2f} EUR",
                    ln=True,
                )

        self.ln(4)
        self.set_font("Helvetica", "I", 8)
        self.cell(ANCHO_CONTENIDO, 4, "Gracias por su visita", align="C", ln=True)
        self.output(ruta_salida)



# --- DISEÑO ---
ESTILO = """
QWidget {
    font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    font-size: 14px;
    color: #2a1e17;
}
QMainWindow {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #fdf8ef, stop:0.55 #faf1e1, stop:1 #f3e6d2);
}
QDialog {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #fdf8ef, stop:1 #f5ead8);
}
QToolTip {
    background: #2a1e17; color: #faf5ee; border: none;
    padding: 6px 10px; border-radius: 6px; font-size: 12px;
}

/* Barra lateral */
#barraLateral {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #402a1b, stop:0.45 #2e1e12, stop:1 #1d110a);
    border: none;
    border-right: 3px solid #b7792b;
}
#lineaLateral {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 rgba(216, 185, 138, 0), stop:0.5 #c08a3e,
        stop:1 rgba(216, 185, 138, 0));
    max-height: 2px; min-height: 2px; border: none;
}
#lineaAcento {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #b7792b, stop:0.55 #d8a24a, stop:1 #2e7d4f);
    max-height: 4px; min-height: 4px; border: none; border-radius: 2px;
}
#marcaTitulo {
    font-family: Georgia, "Times New Roman", serif;
    font-size: 28px; font-weight: bold; color: #fdf6ea;
}
#marcaSubtitulo {
    font-size: 11px; font-weight: bold; color: #e6c58c;
    letter-spacing: 2px;
}
#logoMarca {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ffffff, stop:1 #f7ead2);
    border: 2px solid #c08a3e; border-radius: 20px; padding: 6px;
}
.etiquetaSeccion {
    font-size: 11px; font-weight: bold; color: #e6c58c;
    letter-spacing: 2px;
}
.etiquetaCampo { font-size: 13px; font-weight: bold; color: #f0e4d3; }
.notaLateral { font-size: 11px; color: #b9a58c; }

#selectorTipo {
    background: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(230, 197, 140, 0.35);
    border-radius: 16px;
}
#selectorTipo QPushButton {
    background: transparent; border: none; border-radius: 12px;
    color: #e8dcc8; font-weight: bold; font-size: 15px; padding: 10px 4px;
}
#selectorTipo QPushButton:checked {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #fffaf0, stop:1 #f3e0bd);
    color: #33241a;
}
#selectorTipo QPushButton:hover:!checked {
    background: rgba(255, 255, 255, 0.10);
}

#barraLateral QComboBox, #barraLateral QLineEdit, #barraLateral QTextEdit {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #463322, stop:1 #382716);
    border: 1px solid #6b4e35;
    border-radius: 14px;
    color: #fdf6ea;
    padding: 10px 13px;
    selection-background-color: #b7792b;
}
#barraLateral QComboBox:focus, #barraLateral QLineEdit:focus,
#barraLateral QTextEdit:focus {
    border: 1px solid #e0aa54; background: #4d3722;
}
#barraLateral QComboBox::drop-down { border: none; width: 30px; }
/* La flecha de los desplegables se añade en estilo_aplicacion():
   flecha.png si está, y si no (en el repositorio de GitHub no está)
   una flecha dibujada por código, para que se vea igual de bien. */
QComboBox QAbstractItemView {
    background: #ffffff; color: #2a1e17;
    border: 1px solid #e7dacb; border-radius: 10px; padding: 4px;
    selection-background-color: #f3e5cf; selection-color: #2a1e17;
    outline: none;
}

.botonEngranaje {
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 14px; color: #f0e4d3; font-size: 17px;
    min-width: 44px; max-width: 44px; min-height: 42px; max-height: 42px;
}
.botonEngranaje:hover {
    background: rgba(230, 197, 140, 0.22);
    border: 1px solid rgba(230, 197, 140, 0.55);
}

#botonAnadir {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #d29a3f, stop:1 #a86f22);
    border: 1px solid #e0aa54; border-radius: 16px;
    color: #ffffff; font-size: 16px; font-weight: bold; padding: 14px;
}
#botonAnadir:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #dfa94c, stop:1 #b87d2a);
}
#botonAnadir:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #a86f22, stop:1 #8f5d1a);
}

.botonFantasmaClaro {
    background: transparent;
    border: 1px solid rgba(230, 197, 140, 0.4);
    border-radius: 14px; color: #e8dcc8; padding: 10px;
    font-size: 13px;
}
.botonFantasmaClaro:hover { background: rgba(255, 255, 255, 0.08); }

/* Zona principal */
#tituloDocumento {
    font-family: Georgia, "Times New Roman", serif;
    font-size: 32px; font-weight: bold; color: #2a1e17;
}
#subtituloDocumento { font-size: 13px; color: #7d6750; }
#insigniaDocumento {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #8a5a1d, stop:1 #b7792b);
    border: 1px solid #d8a24a; border-radius: 16px;
    padding: 11px 18px; font-size: 15px; font-weight: bold; color: #fffaf0;
}
#tarjetaDocumento {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ffffff, stop:1 #fffaf2);
    border: 1px solid #ead9c3; border-radius: 24px;
}
#tituloArticulos { font-size: 18px; font-weight: bold; color: #2a1e17; }
#contadorArticulos {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #f9ecd2, stop:1 #f0dcb6);
    border: 1px solid #e3cda3; border-radius: 11px; padding: 4px 11px;
    font-size: 12px; font-weight: bold; color: #8a5a1d;
}
.cabeceraColumna {
    font-size: 11px; font-weight: bold; color: #a68d72; letter-spacing: 1px;
}
#zonaArticulos { background: transparent; border: none; }
#zonaArticulos > QWidget > QWidget { background: transparent; }
QScrollBar:vertical {
    background: transparent; width: 8px; margin: 0;
}
QScrollBar::handle:vertical {
    background: #d3b98d; border-radius: 4px; min-height: 30px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }

.filaArticulo {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ffffff, stop:1 #fdf4e4);
    border: 1px solid #f0dfc8; border-radius: 16px;
}
.filaArticulo:hover {
    background: #ffffff; border: 1px solid #d9b47c;
}
.nombreArticulo {
    background: transparent; border: none; text-align: left;
    font-size: 16px; font-weight: bold; color: #2a1e17; padding: 2px;
}
.nombreArticulo:hover { color: #8a5a1d; }
.detalleArticulo { font-size: 12px; color: #8a7663; }
.cantidadArticulo { font-size: 14px; font-weight: bold; color: #4a2e1f; }
.totalArticulo { font-size: 15px; font-weight: bold; color: #2a1e17; }
.botonCantidad {
    background: #ffffff; border: 1px solid #e3cda3; border-radius: 10px;
    font-size: 16px; font-weight: bold; color: #4a2e1f;
    min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px;
}
.botonCantidad:hover { background: #f7e7c8; border: 1px solid #c08a3e; }
.botonEliminarFila {
    background: transparent; border: none; border-radius: 9px;
    font-size: 14px; font-weight: bold; color: #c4a582;
    min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px;
}
.botonEliminarFila:hover { background: #fbeae6; color: #b3402e; }

#textoVacioTitulo { font-size: 16px; font-weight: bold; color: #6b5540; }
#textoVacio { font-size: 13px; color: #a68d72; }
.lineaSeparadora { background: #ead9c3; max-height: 1px; min-height: 1px; }
#tarjetaTotales {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #fdf3df, stop:1 #eaf3e6);
    border: 1px solid #e0cfa8; border-radius: 18px;
}
.etiquetaTotal { font-size: 14px; color: #8a7663; }
.valorTotal { font-size: 14px; font-weight: bold; color: #4a2e1f; }
#etiquetaTotalFinal {
    font-family: Georgia, "Times New Roman", serif;
    font-size: 20px; font-weight: bold; color: #2a1e17;
}
#valorTotalFinal {
    font-family: Georgia, "Times New Roman", serif;
    font-size: 30px; font-weight: bold; color: #256b43;
}
#botonLimpiar {
    background: #ffffff; border: 1px solid #e7c9c2; border-radius: 14px;
    color: #b3402e; font-weight: bold; padding: 12px 18px;
}
#botonLimpiar:hover { background: #fbeae6; }
#botonLimpiar:disabled { color: #d8c3b8; border-color: #efe3d3; }
#botonGenerar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #3a9a63, stop:1 #256b43);
    border: 1px solid #2e7d4f; border-radius: 16px;
    color: #ffffff; font-size: 17px; font-weight: bold; padding: 15px 34px;
}
#botonGenerar:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #45ab70, stop:1 #2c7a4d);
}
#botonGenerar:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #256b43, stop:1 #1e5836);
}
#botonGenerar:disabled {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ddd0ba, stop:1 #c9b896);
    border: 1px solid #cdbfa9; color: #fffaf0;
}
#barraEstado {
    font-size: 13px; color: #256b43; font-weight: bold;
    background: rgba(234, 243, 230, 0.85);
    border: 1px solid rgba(46, 125, 79, 0.25);
    border-radius: 10px; padding: 4px 12px;
}

/* Ventanas de gestión y avisos */
.tituloVentana {
    font-family: Georgia, "Times New Roman", serif;
    font-size: 24px; font-weight: bold; color: #2a1e17;
}
.subtituloVentana { font-size: 13px; color: #8a7663; }
.tarjeta {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ffffff, stop:1 #fffaf2);
    border: 1px solid #ead9c3; border-radius: 20px;
}
QDialog QLineEdit {
    background: #fdf8ef; border: 1px solid #e3cda3; border-radius: 13px;
    padding: 10px 12px; color: #2a1e17; min-height: 22px;
    selection-background-color: #f3e5cf;
}
QDialog QLineEdit:focus { border: 1px solid #c08a3e; background: #ffffff; }
.etiquetaFormulario { font-size: 13px; font-weight: bold; color: #6b5540; }
QListWidget {
    background: transparent; border: none; outline: none; font-size: 14px;
}
QListWidget::item {
    padding: 10px 11px; border-radius: 11px; color: #2a1e17;
}
QListWidget::item:hover { background: #f7efe2; }
QListWidget::item:selected { background: #f3e5cf; color: #4a2e1f; }
.botonPrincipal {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #d29a3f, stop:1 #a86f22);
    border: 1px solid #e0aa54; border-radius: 14px;
    color: #ffffff; font-weight: bold; font-size: 15px;
    padding: 12px; min-height: 22px;
}
.botonPrincipal:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #dfa94c, stop:1 #b87d2a);
}
.botonPeligro {
    background: #ffffff; border: 1px solid #e7c9c2; border-radius: 14px;
    color: #b3402e; font-weight: bold; padding: 11px; min-height: 22px;
}
.botonPeligro:hover { background: #fbeae6; }
.botonSecundario {
    background: #ffffff; border: 1px solid #e3cda3; border-radius: 14px;
    color: #6b5540; font-weight: bold; padding: 11px; min-height: 22px;
}
.botonSecundario:hover { background: #f7efe2; }
.estadoVentana { font-size: 13px; font-weight: bold; color: #6b8f71; }
QProgressBar {
    background: #efe3d3; border: none; border-radius: 8px;
    height: 14px; text-align: center; color: #4a2e1f;
    font-size: 11px; font-weight: bold;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, x2:1, stop:0 #d29a3f, stop:1 #2e7d4f);
    border-radius: 8px;
}

QMessageBox { background: #faf5ee; }
QMessageBox QLabel { color: #2a1e17; font-size: 14px; }
QMessageBox QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #d29a3f, stop:1 #a86f22);
    border: 1px solid #e0aa54; border-radius: 11px;
    color: #ffffff; font-weight: bold; padding: 8px 22px; min-width: 80px;
}
QMessageBox QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #dfa94c, stop:1 #b87d2a);
}
"""


# Ajustes de diseño para pantallas pequeñas o con la escala de
# Windows subida (p. ej. un portátil de 13,3" a 1280x720 lógicos):
# mismos controles y textos legibles, con menos aire alrededor.
# Se aplica encima de ESTILO solo en modo compacto.
ESTILO_COMPACTO = """
#marcaTitulo { font-size: 22px; }
#logoMarca { border-radius: 14px; padding: 4px; }
#selectorTipo QPushButton { font-size: 14px; padding: 7px 4px; }
#barraLateral QComboBox, #barraLateral QLineEdit,
#barraLateral QTextEdit { padding: 7px 10px; border-radius: 11px; }
.botonEngranaje {
    min-width: 38px; max-width: 38px; min-height: 36px; max-height: 36px;
    border-radius: 11px; font-size: 15px;
}
#botonAnadir { font-size: 15px; padding: 10px; border-radius: 13px; }
.botonFantasmaClaro { padding: 7px; border-radius: 11px; }
#tituloDocumento { font-size: 25px; }
#insigniaDocumento { padding: 8px 14px; font-size: 14px; border-radius: 13px; }
#tarjetaDocumento { border-radius: 18px; }
#tituloArticulos { font-size: 16px; }
#tarjetaTotales { border-radius: 14px; }
#etiquetaTotalFinal { font-size: 17px; }
#valorTotalFinal { font-size: 24px; }
#botonLimpiar { padding: 9px 14px; border-radius: 12px; }
#botonGenerar { font-size: 16px; padding: 11px 24px; border-radius: 13px; }
"""


def _ruta_flecha_desplegable():
    """Flecha de los desplegables: flecha.png si está junto a la app
    y, si no (en un clon de GitHub no está), una dibujada por código
    en un PNG temporal, para que el diseño no dependa de ese archivo."""
    if os.path.exists(FLECHA_FILE):
        return FLECHA_FILE
    ruta = os.path.join(tempfile.gettempdir(), "facturador-flecha.png")
    pix = QPixmap(30, 30)
    pix.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(pix)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    lapiz = QPen(QColor("#e6c58c"), 4)
    lapiz.setCapStyle(Qt.PenCapStyle.RoundCap)
    lapiz.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pintor.setPen(lapiz)
    pintor.drawPolyline([QPoint(7, 11), QPoint(15, 19), QPoint(23, 11)])
    pintor.end()
    pix.save(ruta)
    return ruta


def estilo_aplicacion():
    """Hoja de estilos completa, con la flecha de los desplegables."""
    estilo = ESTILO
    ruta = _ruta_flecha_desplegable().replace("\\", "/")
    estilo += (
        '#barraLateral QComboBox::down-arrow {'
        f' image: url("{ruta}"); width: 15px; height: 15px;'
        " margin-right: 7px; }"
    )
    return estilo


def etiqueta(texto, clase=None, nombre=None):
    lbl = QLabel(texto)
    if clase:
        lbl.setProperty("class", clase)
    if nombre:
        lbl.setObjectName(nombre)
    return lbl


def pixmap_logo(ruta, ancho, alto):
    pix = QPixmap(ruta)
    if pix.isNull():
        return pix
    return pix.scaled(
        ancho, alto, Qt.KeepAspectRatio, Qt.SmoothTransformation
    )


def aplicar_sombra(widget, desenfoque=28, desplazamiento=6, opacidad=44):
    """Sombra suave y cálida para tarjetas y pastillas destacadas."""
    sombra = QGraphicsDropShadowEffect(widget)
    sombra.setBlurRadius(desenfoque)
    sombra.setOffset(0, desplazamiento)
    sombra.setColor(QColor(74, 46, 31, opacidad))
    widget.setGraphicsEffect(sombra)


# --- COMPROBACIÓN DE ACTUALIZACIONES ---
NOMBRE_EXE = "facturador2026.exe"
NOMBRE_EXE_NUEVO = "facturador2026.nuevo.exe"


def url_descarga_actualizacion(url_publicada):
    """URL directa del .exe a descargar para actualizar."""
    url = str(url_publicada or "").strip()
    if url.lower().startswith("https://") and url.lower().endswith(".exe"):
        return url
    return URL_RELEASES_GITHUB


def descargar_actualizacion(url, destino, sha256=None, progreso=None):
    """Descarga el nuevo ejecutable y lo verifica antes de darlo por bueno.

    Comprueba que es un ejecutable de Windows (cabecera MZ) y, si
    version.json publica su SHA-256, que coincide exactamente.
    """
    parcial = destino + ".descargando"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
    )
    hasher = hashlib.sha256()
    descargado = 0
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            total = int(response.headers.get("Content-Length") or 0)
            with open(parcial, "wb") as f:
                while True:
                    bloque = response.read(262144)
                    if not bloque:
                        break
                    f.write(bloque)
                    hasher.update(bloque)
                    descargado += len(bloque)
                    if progreso is not None:
                        porcentaje = (
                            int(descargado * 100 / total) if total else -1
                        )
                        progreso(porcentaje)
        if descargado == 0:
            raise ValueError("La descarga llegó vacía.")
        with open(parcial, "rb") as f:
            if f.read(2) != b"MZ":
                raise ValueError(
                    "Lo descargado no es un ejecutable de Windows válido."
                )
        if sha256 and hasher.hexdigest().lower() != str(sha256).strip().lower():
            raise ValueError(
                "La descarga no coincide con la firma SHA-256 publicada; "
                "se ha descartado por seguridad."
            )
        os.replace(parcial, destino)
        return destino
    except Exception:
        try:
            os.remove(parcial)
        except OSError:
            pass
        raise


def contenido_script_actualizacion(ruta_nueva, destino):
    """Script que espera a que la app se cierre, sustituye el .exe
    por el nuevo y vuelve a abrir la aplicación."""
    nueva = ruta_nueva.replace("%", "%%")
    actual = destino.replace("%", "%%")
    carpeta = destino.replace("/", "\\").rsplit("\\", 1)[0].replace("%", "%%")
    return (
        "@echo off\r\n"
        "setlocal\r\n"
        # PyInstaller (onefile) deja variables de entorno que apuntan
        # a la carpeta temporal de la versión que se está cerrando.
        # Si el .exe nuevo las hereda, intenta cargar sus DLL desde
        # esa carpeta ya borrada y da error de DLL al abrirse solo
        # (a mano funciona). Se limpian antes de relanzar.
        "set _PYI_APPLICATION_HOME_DIR=\r\n"
        "set _PYI_ARCHIVE_FILE=\r\n"
        "set _PYI_PARENT_PROCESS_LEVEL=\r\n"
        "set _PYI_SPLASH_IPC=\r\n"
        "set _MEIPASS2=\r\n"
        "set PYTHONHOME=\r\n"
        "set PYTHONPATH=\r\n"
        "set intentos=0\r\n"
        ":esperar\r\n"
        "timeout /t 1 /nobreak >nul\r\n"
        f'move /y "{nueva}" "{actual}" >nul 2>nul\r\n'
        "if not errorlevel 1 goto listo\r\n"
        "set /a intentos+=1\r\n"
        "if %intentos% LSS 30 goto esperar\r\n"
        ":listo\r\n"
        f'start "" /d "{carpeta}" "{actual}"\r\n'
        'del "%~f0"\r\n'
    )


def aplicar_actualizacion(ruta_nueva):
    """Instala el ejecutable descargado y reinicia la aplicación.

    Solo se sustituye el .exe: clientes.json, productos.json y
    config.json quedan intactos.
    """
    if sys.platform != "win32":
        raise RuntimeError(
            "La actualización automática solo está disponible en Windows."
        )
    if getattr(sys, "frozen", False):
        # El .exe en uso no se puede sobrescribir: un script espera a
        # que la aplicación se cierre, lo sustituye y la reabre.
        destino = sys.executable
        script = os.path.join(
            tempfile.gettempdir(), "actualizar-facturador-obrador.bat"
        )
        with open(script, "w", encoding="utf-8", newline="") as f:
            f.write(contenido_script_actualizacion(ruta_nueva, destino))
        subprocess.Popen(
            ["cmd", "/c", script],
            creationflags=(
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "DETACHED_PROCESS", 0)
            ),
            close_fds=True,
        )
    else:
        # Ejecutando el código fuente: se instala el .exe nuevo junto
        # a los datos y se abre directamente.
        destino = os.path.join(BASE_DIR, NOMBRE_EXE)
        os.replace(ruta_nueva, destino)
        subprocess.Popen([destino], close_fds=True)
    app = QApplication.instance()
    if app is not None:
        app.quit()


class DescargadorActualizacion(QObject):
    progreso = Signal(int)
    terminado = Signal(object, object)  # ruta descargada, error

    def __init__(self, url, destino, sha256=None):
        super().__init__()
        self.url = url
        self.destino = destino
        self.sha256 = sha256

    def ejecutar(self):
        try:
            ruta = descargar_actualizacion(
                self.url,
                self.destino,
                sha256=self.sha256,
                progreso=self.progreso.emit,
            )
            self.terminado.emit(ruta, None)
        except Exception as e:
            self.terminado.emit(None, e)


class ComprobadorActualizacion(QObject):
    terminado = Signal(object, object, object, object)  # versión, url, sha256, error

    def ejecutar(self):
        try:
            url = f"{URL_VERSION_REMOTA}?nocache={int(time.time())}"
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                    "Cache-Control": "no-cache",
                    "Pragma": "no-cache",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
            self.terminado.emit(
                str(data.get("version", "")).strip(),
                data.get("url"),
                data.get("sha256"),
                None,
            )
        except Exception as e:  # sin conexión, etc.
            self.terminado.emit(None, None, None, e)


class VentanaAvisoActualizacion(QDialog):
    """Avisa de la nueva versión y la instala automáticamente."""

    def __init__(self, master, version_remota, url_destino=None, sha256=None):
        super().__init__(master)
        self.master_app = master
        self.version_remota = version_remota
        self.url_descarga = url_descarga_actualizacion(url_destino)
        self.sha256 = sha256
        self.descargando = False
        self._hilo_descarga = None
        self._descargador = None

        self.setWindowTitle("Actualización disponible")
        self.setFixedSize(470, 405)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 22)
        layout.setSpacing(10)

        logo = QLabel()
        logo.setAlignment(Qt.AlignCenter)
        pix = pixmap_logo(LOGO_MARCA_FILE, 110, 72)
        if not pix.isNull():
            logo.setPixmap(pix)
        layout.addWidget(logo)

        titulo = etiqueta("¡Nueva versión disponible!")
        titulo.setProperty("class", "tituloVentana")
        titulo.setAlignment(Qt.AlignCenter)
        layout.addWidget(titulo)

        tarjeta = QFrame()
        tarjeta.setProperty("class", "tarjeta")
        aplicar_sombra(tarjeta, desenfoque=22, desplazamiento=4, opacidad=36)
        tarjeta_layout = QVBoxLayout(tarjeta)
        tarjeta_layout.setContentsMargins(18, 12, 18, 12)
        for texto, valor, destacada in (
            ("Versión instalada:", f"v{VERSION_ACTUAL}", False),
            ("Nueva versión:", f"v{self.version_remota}", True),
        ):
            fila = QHBoxLayout()
            fila.addWidget(QLabel(texto))
            fila.addStretch()
            lbl_valor = QLabel(valor)
            lbl_valor.setStyleSheet(
                "font-weight: bold; color: %s;"
                % ("#8a5a1d" if destacada else "#8a7663")
            )
            fila.addWidget(lbl_valor)
            tarjeta_layout.addLayout(fila)
        layout.addWidget(tarjeta)

        subtitulo = etiqueta(
            "Al pulsar «Actualizar ahora» se descarga e instala sola "
            "y la aplicación se reinicia. Tus clientes, productos y "
            "el contador de facturas no se tocan.",
            clase="subtituloVentana",
        )
        subtitulo.setAlignment(Qt.AlignCenter)
        subtitulo.setWordWrap(True)
        layout.addWidget(subtitulo)

        self.barra_progreso = QProgressBar()
        self.barra_progreso.setRange(0, 100)
        self.barra_progreso.setValue(0)
        self.barra_progreso.hide()
        layout.addWidget(self.barra_progreso)

        self.lbl_estado = etiqueta("", clase="estadoVentana")
        self.lbl_estado.setAlignment(Qt.AlignCenter)
        self.lbl_estado.setWordWrap(True)
        layout.addWidget(self.lbl_estado)
        layout.addStretch()

        botones = QHBoxLayout()
        self.btn_mas_tarde = QPushButton("Más tarde")
        self.btn_mas_tarde.setProperty("class", "botonSecundario")
        self.btn_mas_tarde.clicked.connect(self.reject)
        self.btn_actualizar = QPushButton("Actualizar ahora")
        self.btn_actualizar.setProperty("class", "botonPrincipal")
        self.btn_actualizar.clicked.connect(self._descargar_e_instalar)
        botones.addWidget(self.btn_mas_tarde)
        botones.addWidget(self.btn_actualizar)
        layout.addLayout(botones)

    def _descargar_e_instalar(self):
        if self.descargando:
            return
        self.descargando = True
        self.btn_mas_tarde.setEnabled(False)
        self.btn_actualizar.setEnabled(False)
        self.btn_actualizar.setText("Descargando…")
        self.barra_progreso.setRange(0, 0)  # hasta saber el tamaño
        self.barra_progreso.show()
        self.lbl_estado.setText(
            f"Descargando la versión {self.version_remota}…"
        )

        destino = os.path.join(BASE_DIR, NOMBRE_EXE_NUEVO)
        self._hilo_descarga = QThread(self)
        self._descargador = DescargadorActualizacion(
            self.url_descarga, destino, sha256=self.sha256
        )
        self._descargador.moveToThread(self._hilo_descarga)
        self._hilo_descarga.started.connect(self._descargador.ejecutar)
        self._descargador.progreso.connect(self._al_progresar)
        self._descargador.terminado.connect(self._al_terminar_descarga)
        self._descargador.terminado.connect(self._hilo_descarga.quit)
        self._hilo_descarga.finished.connect(self._limpiar_hilo_descarga)
        self._hilo_descarga.start()

    def _al_progresar(self, porcentaje):
        if porcentaje >= 0:
            self.barra_progreso.setRange(0, 100)
            self.barra_progreso.setValue(porcentaje)

    def _limpiar_hilo_descarga(self):
        if self._descargador is not None:
            self._descargador.deleteLater()
        if self._hilo_descarga is not None:
            self._hilo_descarga.deleteLater()
        self._descargador = None
        self._hilo_descarga = None

    def _al_terminar_descarga(self, ruta_descargada, error):
        self.descargando = False
        if error is not None:
            self.barra_progreso.hide()
            self.lbl_estado.setText(
                f"No se pudo descargar la actualización: {error}"
            )
            self.btn_mas_tarde.setEnabled(True)
            self.btn_actualizar.setEnabled(True)
            self.btn_actualizar.setText("Reintentar")
            return
        self.barra_progreso.setRange(0, 100)
        self.barra_progreso.setValue(100)
        self.lbl_estado.setText(
            "Descarga lista. Instalando y reiniciando la aplicación…"
        )
        try:
            aplicar_actualizacion(ruta_descargada)
        except Exception as e:
            self.lbl_estado.setText(
                f"Se descargó, pero no se pudo instalar: {e}"
            )
            self.btn_mas_tarde.setEnabled(True)
            self.btn_actualizar.setEnabled(True)
            self.btn_actualizar.setText("Reintentar")

    def closeEvent(self, evento):
        if self.descargando:
            evento.ignore()
        else:
            super().closeEvent(evento)


# --- GESTIÓN DE CLIENTES Y PRODUCTOS ---
class GestionModal(QDialog):
    """Ventana de gestión; sirve para clientes y para productos."""

    CONFIGURACION = {
        "clientes": {
            "titulo": "Gestión de clientes",
            "subtitulo": "Se guardan en clientes.json, junto a la aplicación.",
            "lista": "Clientes registrados",
            "buscar": "Buscar cliente…",
            "campos": [
                ("nombre", "Nombre / Razón social"),
                ("nif", "NIF / CIF"),
                ("domicilio", "Domicilio fiscal"),
            ],
        },
        "productos": {
            "titulo": "Gestión de productos",
            "subtitulo": "Se guardan en productos.json, junto a la aplicación.",
            "lista": "Productos registrados",
            "buscar": "Buscar producto…",
            "campos": [
                ("desc", "Descripción / Nombre"),
                ("precio", "Precio base (€)"),
                ("iva", "IVA % (ej.: 10 o 21)"),
            ],
        },
    }

    def __init__(self, master_app, tipo):
        super().__init__(master_app)
        self.master_app = master_app
        self.tipo = tipo
        self.config = self.CONFIGURACION[tipo]
        self.idx_seleccionado = None
        self.entradas = {}

        self.setWindowTitle(self.config["titulo"])
        self.resize(800, 610)
        self.setMinimumSize(720, 560)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(14)

        layout.addWidget(etiqueta(self.config["titulo"], clase="tituloVentana"))
        layout.addWidget(
            etiqueta(self.config["subtitulo"], clase="subtituloVentana")
        )

        columnas = QHBoxLayout()
        columnas.setSpacing(16)

        # Lista con buscador
        tarjeta_lista = QFrame()
        tarjeta_lista.setProperty("class", "tarjeta")
        aplicar_sombra(tarjeta_lista, desenfoque=24, desplazamiento=5, opacidad=38)
        lista_layout = QVBoxLayout(tarjeta_lista)
        lista_layout.setContentsMargins(16, 14, 16, 14)
        lista_layout.setSpacing(10)
        lista_layout.addWidget(
            etiqueta(self.config["lista"], clase="etiquetaFormulario")
        )
        self.buscador = QLineEdit()
        self.buscador.setPlaceholderText(self.config["buscar"])
        self.buscador.textChanged.connect(self.recargar_lista)
        lista_layout.addWidget(self.buscador)
        self.lista = QListWidget()
        self.lista.itemClicked.connect(self._al_pulsar_item)
        lista_layout.addWidget(self.lista, stretch=1)
        columnas.addWidget(tarjeta_lista, stretch=1)

        # Formulario
        tarjeta_form = QFrame()
        tarjeta_form.setProperty("class", "tarjeta")
        aplicar_sombra(tarjeta_form, desenfoque=24, desplazamiento=5, opacidad=38)
        form_layout = QVBoxLayout(tarjeta_form)
        form_layout.setContentsMargins(18, 14, 18, 16)
        form_layout.setSpacing(8)
        form_layout.addWidget(
            etiqueta("Datos", clase="etiquetaFormulario")
        )
        for clave, texto in self.config["campos"]:
            form_layout.addWidget(etiqueta(texto, clase="etiquetaFormulario"))
            entrada = QLineEdit()
            entrada.setPlaceholderText(texto)
            self.entradas[clave] = entrada
            form_layout.addWidget(entrada)

        self.lbl_estado = etiqueta("", clase="estadoVentana")
        self.lbl_estado.setWordWrap(True)
        form_layout.addWidget(self.lbl_estado)
        form_layout.addStretch()

        btn_guardar = QPushButton("Guardar / Actualizar")
        btn_guardar.setProperty("class", "botonPrincipal")
        btn_guardar.clicked.connect(self.guardar)
        form_layout.addWidget(btn_guardar)

        btn_eliminar = QPushButton("Eliminar seleccionado")
        btn_eliminar.setProperty("class", "botonPeligro")
        btn_eliminar.clicked.connect(self.eliminar)
        form_layout.addWidget(btn_eliminar)

        btn_limpiar = QPushButton("Nuevo / Limpiar formulario")
        btn_limpiar.setProperty("class", "botonSecundario")
        btn_limpiar.clicked.connect(self.limpiar_form)
        form_layout.addWidget(btn_limpiar)

        columnas.addWidget(tarjeta_form, stretch=1)
        layout.addLayout(columnas, stretch=1)

        btn_cerrar = QPushButton("Cerrar")
        btn_cerrar.setProperty("class", "botonSecundario")
        btn_cerrar.clicked.connect(self.accept)
        fila_cerrar = QHBoxLayout()
        fila_cerrar.addStretch()
        fila_cerrar.addWidget(btn_cerrar)
        layout.addLayout(fila_cerrar)

        self.recargar_lista()

    @property
    def datos(self):
        return getattr(self.master_app, self.tipo)

    @property
    def archivo(self):
        return CLIENTES_FILE if self.tipo == "clientes" else PRODUCTOS_FILE

    def texto_item(self, dato):
        if self.tipo == "clientes":
            return dato.get("nombre", "Sin nombre")
        return (
            f"{dato.get('desc', 'Sin descripción')} "
            f"({euros(float(dato.get('precio', 0)))} · IVA {dato.get('iva', 10)}%)"
        )

    def recargar_lista(self):
        filtro = self.buscador.text().strip().lower()
        self.lista.clear()
        for idx, dato in enumerate(self.datos):
            texto = self.texto_item(dato)
            if filtro and filtro not in texto.lower():
                continue
            item = QListWidgetItem(texto)
            item.setData(Qt.UserRole, idx)
            self.lista.addItem(item)
            if idx == self.idx_seleccionado:
                self.lista.setCurrentItem(item)

    def _al_pulsar_item(self, item):
        self.seleccionar(item.data(Qt.UserRole))

    def seleccionar(self, idx):
        if idx is None or not (0 <= idx < len(self.datos)):
            return
        self.idx_seleccionado = idx
        dato = self.datos[idx]
        for clave, entrada in self.entradas.items():
            entrada.setText(str(dato.get(clave, "")))
        self.lbl_estado.setText("Editando el elemento seleccionado.")

    def _leer_formulario(self):
        if self.tipo == "clientes":
            nombre = self.entradas["nombre"].text().strip()
            if not nombre:
                QMessageBox.warning(
                    self, "Atención", "El nombre es obligatorio."
                )
                return None
            return {
                "nombre": nombre,
                "nif": self.entradas["nif"].text().strip(),
                "domicilio": self.entradas["domicilio"].text().strip(),
            }
        desc = self.entradas["desc"].text().strip()
        try:
            precio = parse_numero(self.entradas["precio"].text())
            iva = parse_iva(self.entradas["iva"].text())
            if not desc or precio < 0 or iva < 0:
                raise ValueError
        except ValueError:
            QMessageBox.critical(
                self,
                "Error",
                "Comprueba que la descripción exista y que el precio "
                "y el IVA sean válidos.",
            )
            return None
        return {"desc": desc, "precio": precio, "iva": iva}

    def guardar(self):
        nuevo = self._leer_formulario()
        if nuevo is None:
            return
        editando = (
            self.idx_seleccionado is not None
            and 0 <= self.idx_seleccionado < len(self.datos)
        )
        if editando:
            # Se conservan los demás campos que ya tuviera
            # (por ejemplo, teléfono o correo de la app Android).
            fusionado = dict(self.datos[self.idx_seleccionado])
            fusionado.update(nuevo)
            self.datos[self.idx_seleccionado] = fusionado
            idx_guardado = self.idx_seleccionado
        else:
            self.datos.append(nuevo)
            idx_guardado = len(self.datos) - 1

        if guardar_json(self.archivo, self.datos):
            nombre = nuevo.get("nombre") or nuevo.get("desc")
            self.master_app.actualizar_combos()
            self.idx_seleccionado = idx_guardado
            self.recargar_lista()
            self.lbl_estado.setText(
                f"«{nombre}» guardado en {os.path.basename(self.archivo)}."
            )

    def eliminar(self):
        if self.idx_seleccionado is None or not (
            0 <= self.idx_seleccionado < len(self.datos)
        ):
            QMessageBox.warning(
                self, "Atención", "Selecciona un elemento de la lista."
            )
            return
        dato = self.datos[self.idx_seleccionado]
        nombre = dato.get("nombre") or dato.get("desc", "")
        respuesta = QMessageBox.question(
            self,
            "Confirmar",
            f"¿Eliminar «{nombre}»?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if respuesta != QMessageBox.Yes:
            return
        del self.datos[self.idx_seleccionado]
        guardar_json(self.archivo, self.datos)
        self.master_app.actualizar_combos()
        self.limpiar_form()
        self.recargar_lista()
        self.lbl_estado.setText(f"«{nombre}» eliminado.")

    def limpiar_form(self):
        self.idx_seleccionado = None
        for entrada in self.entradas.values():
            entrada.clear()
        self.lista.clearSelection()
        self.lbl_estado.setText("")



# --- APLICACIÓN PRINCIPAL ---
class FacturadorApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Facturación Obrador Belis · v{VERSION_ACTUAL}")
        self._compacto = None
        self._muy_compacto = None
        # La ventana inicial cabe en el área útil de la pantalla
        # (sin contar la barra de tareas) y nunca supera 1220x780.
        # En portátiles pequeños o con la escala de Windows subida
        # (p. ej. 1920x1080 al 150% = 1280x720 lógicos) arranca más
        # pequeña y en modo compacto, en vez de salirse por abajo.
        pantalla = QApplication.primaryScreen()
        if pantalla is not None:
            util = pantalla.availableGeometry()
            ancho = min(1220, util.width())
            alto = min(780, util.height())
            self.setMinimumSize(min(920, util.width()),
                                min(540, util.height()))
            self.resize(ancho, alto)
            self.move(util.x() + max(0, (util.width() - ancho) // 2),
                      util.y() + max(0, (util.height() - alto) // 2))
        else:
            self.setMinimumSize(920, 540)
            self.resize(1220, 780)
        if os.path.exists(ICO_FILE):
            self.setWindowIcon(QIcon(ICO_FILE))

        # Cargar datos desde los archivos JSON
        self.clientes = cargar_json(CLIENTES_FILE, CLIENTES_POR_DEFECTO)
        self.productos = cargar_json(PRODUCTOS_FILE, PRODUCTOS_POR_DEFECTO)
        if not isinstance(self.clientes, list):
            self.clientes = copy.deepcopy(CLIENTES_POR_DEFECTO)
        if not isinstance(self.productos, list):
            self.productos = copy.deepcopy(PRODUCTOS_POR_DEFECTO)

        anio_actual = datetime.date.today().year
        self.config_data = cargar_json(
            CONFIG_FILE, {"ultimo_num": 0, "anio": anio_actual}
        )
        if not isinstance(self.config_data, dict):
            self.config_data = {"ultimo_num": 0, "anio": anio_actual}
        try:
            anio_guardado = int(self.config_data.get("anio", anio_actual))
        except (TypeError, ValueError):
            anio_guardado = anio_actual
        try:
            ultimo_guardado = max(
                0, int(self.config_data.get("ultimo_num", 0))
            )
        except (TypeError, ValueError):
            ultimo_guardado = 0
        if anio_guardado < anio_actual:
            # Año nuevo: el contador vuelve a empezar, conservando
            # cualquier otro dato que hubiera en config.json. Si el
            # archivo ya va por un año posterior (lo ha puesto el
            # móvil, que es el maestro), se respeta tal cual: el
            # contador nunca retrocede.
            anio_guardado = anio_actual
            ultimo_guardado = 0
            self.config_data["anio"] = anio_guardado
            self.config_data["ultimo_num"] = ultimo_guardado
            guardar_json(CONFIG_FILE, self.config_data)
        self.config_data["anio"] = anio_guardado
        self.config_data["ultimo_num"] = ultimo_guardado

        # Restos de una actualización anterior que no llegó a instalarse
        for resto in (NOMBRE_EXE_NUEVO, NOMBRE_EXE_NUEVO + ".descargando"):
            try:
                os.remove(os.path.join(BASE_DIR, resto))
            except OSError:
                pass

        self.items_factura = []
        self.es_factura = True
        self._hilo_actualizacion = None
        self._comprobador = None

        self.crear_interfaz()
        self._aplicar_modo_compacto(self._es_compacto())
        self.actualizar_combos()
        self.refrescar_tabla()
        self._actualizar_cabecera_documento()

        # El móvil es el maestro del contador: el puente actualiza
        # config.json cuando el móvil factura, y aquí se relee cada
        # pocos segundos para ponerse al día sin cerrar la aplicación.
        self._temporizador_contador = QTimer(self)
        self._temporizador_contador.timeout.connect(
            self._releer_contador_desde_disco
        )
        self._temporizador_contador.start(3000)

        # Comprobar actualizaciones en silencio al inicio
        QTimer.singleShot(
            1000, lambda: self.comprobar_actualizacion(manual=False)
        )

    # ---------- construcción de la interfaz ----------
    def crear_interfaz(self):
        central = QWidget()
        self.setCentralWidget(central)
        raiz = QHBoxLayout(central)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)
        raiz.addWidget(self._crear_barra_lateral())
        raiz.addWidget(self._crear_zona_principal(), stretch=1)

    def _crear_barra_lateral(self):
        barra = QFrame()
        barra.setObjectName("barraLateral")
        barra.setFixedWidth(384)
        self.barra_lateral = barra
        layout = QVBoxLayout(barra)
        self.layout_barra = layout
        layout.setContentsMargins(26, 24, 26, 22)
        layout.setSpacing(12)

        # Marca
        fila_marca = QHBoxLayout()
        fila_marca.setSpacing(14)
        logo = QLabel()
        logo.setObjectName("logoMarca")
        logo.setFixedSize(76, 64)
        logo.setAlignment(Qt.AlignCenter)
        pix = pixmap_logo(LOGO_MARCA_FILE, 62, 52)
        if not pix.isNull():
            logo.setPixmap(pix)
        self.logo_marca = logo
        fila_marca.addWidget(logo)
        textos_marca = QVBoxLayout()
        textos_marca.setSpacing(1)
        textos_marca.addWidget(etiqueta("Obrador Belis", nombre="marcaTitulo"))
        textos_marca.addWidget(
            etiqueta("FACTURACIÓN", nombre="marcaSubtitulo")
        )
        fila_marca.addLayout(textos_marca)
        fila_marca.addStretch()
        layout.addLayout(fila_marca)
        linea_marca = QFrame()
        linea_marca.setObjectName("lineaLateral")
        layout.addWidget(linea_marca)
        layout.addSpacing(2)

        # Tipo de documento
        layout.addWidget(etiqueta("TIPO DE DOCUMENTO", clase="etiquetaSeccion"))
        selector = QFrame()
        selector.setObjectName("selectorTipo")
        selector_layout = QHBoxLayout(selector)
        selector_layout.setContentsMargins(4, 4, 4, 4)
        selector_layout.setSpacing(4)
        self.btn_modo_factura = QPushButton("Factura")
        self.btn_modo_ticket = QPushButton("Ticket")
        for boton in (self.btn_modo_factura, self.btn_modo_ticket):
            boton.setCheckable(True)
            boton.setCursor(Qt.PointingHandCursor)
            selector_layout.addWidget(boton)
        self.btn_modo_factura.setChecked(True)
        grupo = QButtonGroup(self)
        grupo.setExclusive(True)
        grupo.addButton(self.btn_modo_factura)
        grupo.addButton(self.btn_modo_ticket)
        self.btn_modo_factura.clicked.connect(lambda: self._cambiar_tipo(True))
        self.btn_modo_ticket.clicked.connect(lambda: self._cambiar_tipo(False))
        layout.addWidget(selector)

        # Emisor
        layout.addWidget(etiqueta("EMISOR", clase="etiquetaSeccion"))
        self.txt_emisor = QTextEdit()
        self.txt_emisor.setPlainText(EMISOR_POR_DEFECTO)
        self.txt_emisor.setFixedHeight(110)
        layout.addWidget(self.txt_emisor)

        # Cliente
        layout.addWidget(etiqueta("CLIENTE", clase="etiquetaSeccion"))
        fila_cliente = QHBoxLayout()
        fila_cliente.setSpacing(8)
        self.combo_clientes = self._crear_combo()
        fila_cliente.addWidget(self.combo_clientes, stretch=1)
        btn_gest_cli = QPushButton("⚙")
        btn_gest_cli.setProperty("class", "botonEngranaje")
        btn_gest_cli.setToolTip("Gestionar clientes")
        btn_gest_cli.setCursor(Qt.PointingHandCursor)
        btn_gest_cli.clicked.connect(
            lambda: GestionModal(self, "clientes").exec()
        )
        fila_cliente.addWidget(btn_gest_cli)
        layout.addLayout(fila_cliente)

        # Producto
        layout.addWidget(etiqueta("AÑADIR PRODUCTO", clase="etiquetaSeccion"))
        fila_producto = QHBoxLayout()
        fila_producto.setSpacing(8)
        self.combo_productos = self._crear_combo()
        self.combo_productos.currentTextChanged.connect(
            self.auto_completar_producto
        )
        fila_producto.addWidget(self.combo_productos, stretch=1)
        btn_gest_prod = QPushButton("⚙")
        btn_gest_prod.setProperty("class", "botonEngranaje")
        btn_gest_prod.setToolTip("Gestionar productos")
        btn_gest_prod.setCursor(Qt.PointingHandCursor)
        btn_gest_prod.clicked.connect(
            lambda: GestionModal(self, "productos").exec()
        )
        fila_producto.addWidget(btn_gest_prod)
        layout.addLayout(fila_producto)

        # Cantidad, precio e IVA
        fila_campos = QHBoxLayout()
        fila_campos.setSpacing(10)
        self.entry_cant = self._campo_con_etiqueta(
            fila_campos, "Cantidad", "1"
        )
        self.entry_precio = self._campo_con_etiqueta(
            fila_campos, "Precio (€)", ""
        )
        self.entry_iva = self._campo_con_etiqueta(fila_campos, "IVA (%)", "")
        for entrada in (self.entry_cant, self.entry_precio, self.entry_iva):
            entrada.returnPressed.connect(self.agregar_item)
        layout.addLayout(fila_campos)

        btn_add = QPushButton("+  Añadir a la lista")
        self.btn_add = btn_add
        btn_add.setObjectName("botonAnadir")
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.clicked.connect(self.agregar_item)
        layout.addWidget(btn_add)

        layout.addStretch()

        nota_impresora = etiqueta(
            "Ticket de 80 mm preparado para la Epson TM-T20\n"
            "(área imprimible de 72 mm, sin bordes cortados).",
            clase="notaLateral",
        )
        nota_impresora.setWordWrap(True)
        self.nota_impresora = nota_impresora
        layout.addWidget(nota_impresora)

        self.btn_check_update = QPushButton("Buscar actualización")
        self.btn_check_update.setProperty("class", "botonFantasmaClaro")
        self.btn_check_update.setCursor(Qt.PointingHandCursor)
        self.btn_check_update.clicked.connect(
            lambda: self.comprobar_actualizacion(manual=True)
        )
        layout.addWidget(self.btn_check_update)

        nota_version = etiqueta(
            f"Versión {VERSION_ACTUAL}", clase="notaLateral"
        )
        nota_version.setAlignment(Qt.AlignCenter)
        layout.addWidget(nota_version)
        return barra

    # ---------- modo compacto (pantallas pequeñas) ----------
    def _es_compacto(self):
        """Compacto si la ventana es baja o estrecha: pantallas de
        portátil pequeño o con la escala de Windows subida."""
        return self.width() < 1180 or self.height() < 760

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        if not hasattr(self, "barra_lateral"):
            return
        compacto = self._es_compacto()
        muy_compacto = compacto and self.height() < 600
        if compacto != self._compacto or muy_compacto != self._muy_compacto:
            self._aplicar_modo_compacto(compacto, muy_compacto)
        # Con el alto muy justo, el subtítulo sobra: fuera.
        self.subtitulo_documento.setVisible(self.height() >= 640)

    def _aplicar_modo_compacto(self, compacto, muy_compacto=False):
        """Compacta o restaura el diseño según el tamaño.

        Mismos controles y flujo; en compacto la barra lateral es
        más estrecha, el emisor más bajo, la nota de la impresora
        se oculta y márgenes, espaciados y paddings se reducen
        para que todo quepa sin solaparse en pantallas lógicas
        pequeñas (1366x768, o 1920x1080 con escala al 150%).
        """
        self._compacto = compacto
        self._muy_compacto = muy_compacto
        if compacto:
            self.barra_lateral.setFixedWidth(320)
            self.layout_barra.setContentsMargins(18, 14, 18, 12)
            self.layout_barra.setSpacing(8)
            self.logo_marca.setFixedSize(58, 48)
            pix = pixmap_logo(LOGO_MARCA_FILE, 46, 38)
            if not pix.isNull():
                self.logo_marca.setPixmap(pix)
            self.txt_emisor.setFixedHeight(64)
            self.nota_impresora.setVisible(False)
            self.layout_zona.setContentsMargins(18, 14, 18, 10)
            self.layout_zona.setSpacing(9)
            self.layout_tarjeta.setContentsMargins(16, 12, 16, 12)
            self.layout_tarjeta.setSpacing(8)
            self.fila_inferior.setSpacing(14)
            self.layout_totales.setContentsMargins(14, 8, 14, 8)
            self.layout_totales.setSpacing(2)
            self.lbl_base.setMinimumWidth(90)
            self.lbl_iva.setMinimumWidth(90)
            self.lbl_estado.setFixedHeight(24)
            if muy_compacto:
                # Alto muy justo (ventana mínima): un poco más de
                # recorte para que ningún campo quede aplastado.
                self.layout_barra.setContentsMargins(16, 10, 16, 8)
                self.layout_barra.setSpacing(6)
                self.logo_marca.setFixedSize(52, 42)
                pix = pixmap_logo(LOGO_MARCA_FILE, 40, 32)
                if not pix.isNull():
                    self.logo_marca.setPixmap(pix)
                self.txt_emisor.setFixedHeight(54)
            self.setStyleSheet(estilo_aplicacion() + ESTILO_COMPACTO)
        else:
            self.barra_lateral.setFixedWidth(384)
            self.layout_barra.setContentsMargins(26, 24, 26, 22)
            self.layout_barra.setSpacing(12)
            self.logo_marca.setFixedSize(76, 64)
            pix = pixmap_logo(LOGO_MARCA_FILE, 62, 52)
            if not pix.isNull():
                self.logo_marca.setPixmap(pix)
            self.txt_emisor.setFixedHeight(110)
            self.nota_impresora.setVisible(True)
            self.layout_zona.setContentsMargins(30, 26, 30, 18)
            self.layout_zona.setSpacing(13)
            self.layout_tarjeta.setContentsMargins(24, 20, 24, 20)
            self.layout_tarjeta.setSpacing(12)
            self.fila_inferior.setSpacing(24)
            self.layout_totales.setContentsMargins(20, 12, 20, 12)
            self.layout_totales.setSpacing(3)
            self.lbl_base.setMinimumWidth(110)
            self.lbl_iva.setMinimumWidth(110)
            self.lbl_estado.setFixedHeight(28)
            self.setStyleSheet("")
        self.subtitulo_documento.setVisible(self.height() >= 640)

    def _crear_combo(self):
        combo = QComboBox()
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.NoInsert)
        combo.setMaxVisibleItems(14)
        combo.lineEdit().setPlaceholderText("Escribe para buscar…")
        completer = QCompleter(combo.model(), combo)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        combo.setCompleter(completer)
        return combo

    def _campo_con_etiqueta(self, layout_padre, texto, valor_inicial):
        columna = QVBoxLayout()
        columna.setSpacing(5)
        columna.addWidget(etiqueta(texto, clase="etiquetaCampo"))
        entrada = QLineEdit()
        entrada.setText(valor_inicial)
        entrada.setAlignment(Qt.AlignCenter)
        columna.addWidget(entrada)
        layout_padre.addLayout(columna, stretch=1)
        return entrada

    def _crear_zona_principal(self):
        zona = QWidget()
        layout = QVBoxLayout(zona)
        self.layout_zona = layout
        layout.setContentsMargins(30, 26, 30, 18)
        layout.setSpacing(13)

        cabecera = QHBoxLayout()
        titulos = QVBoxLayout()
        titulos.setSpacing(2)
        titulos.addWidget(
            etiqueta("Documento", nombre="tituloDocumento")
        )
        hoy = datetime.date.today().strftime("%d/%m/%Y")
        subtitulo = etiqueta(
            f"Hoy, {hoy} · El PDF se guarda en la carpeta del cliente "
            "en el Escritorio y se abre al generarlo.",
            nombre="subtituloDocumento",
        )
        subtitulo.setWordWrap(True)
        self.subtitulo_documento = subtitulo
        titulos.addWidget(subtitulo)
        cabecera.addLayout(titulos)
        cabecera.addStretch()
        self.lbl_num_doc = etiqueta("", nombre="insigniaDocumento")
        aplicar_sombra(self.lbl_num_doc, desenfoque=18, desplazamiento=4, opacidad=52)
        cabecera.addWidget(self.lbl_num_doc, alignment=Qt.AlignVCenter)
        layout.addLayout(cabecera)

        linea_acento = QFrame()
        linea_acento.setObjectName("lineaAcento")
        layout.addWidget(linea_acento)

        tarjeta = QFrame()
        tarjeta.setObjectName("tarjetaDocumento")
        aplicar_sombra(tarjeta, desenfoque=34, desplazamiento=8, opacidad=42)
        tarjeta_layout = QVBoxLayout(tarjeta)
        self.layout_tarjeta = tarjeta_layout
        tarjeta_layout.setContentsMargins(24, 20, 24, 20)
        tarjeta_layout.setSpacing(12)

        fila_articulos = QHBoxLayout()
        fila_articulos.addWidget(
            etiqueta("Artículos", nombre="tituloArticulos")
        )
        fila_articulos.addStretch()
        self.lbl_contador = etiqueta("0 artículos", nombre="contadorArticulos")
        fila_articulos.addWidget(self.lbl_contador)
        tarjeta_layout.addLayout(fila_articulos)

        cabecera_columnas = QHBoxLayout()
        cabecera_columnas.setContentsMargins(14, 0, 14, 0)
        cabecera_columnas.setSpacing(10)
        for texto, ancho, alineacion in (
            ("ARTÍCULO", 0, Qt.AlignLeft),
            ("CANTIDAD", 118, Qt.AlignCenter),
            ("TOTAL", 96, Qt.AlignRight),
            ("", 32, Qt.AlignRight),
        ):
            lbl = etiqueta(texto, clase="cabeceraColumna")
            lbl.setAlignment(alineacion | Qt.AlignVCenter)
            if ancho:
                lbl.setFixedWidth(ancho)
                cabecera_columnas.addWidget(lbl)
            else:
                cabecera_columnas.addWidget(lbl, stretch=1)
        tarjeta_layout.addLayout(cabecera_columnas)

        self.zona_scroll = QScrollArea()
        self.zona_scroll.setObjectName("zonaArticulos")
        self.zona_scroll.setWidgetResizable(True)
        self.zona_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        contenedor = QWidget()
        self.layout_items = QVBoxLayout(contenedor)
        self.layout_items.setContentsMargins(0, 0, 4, 0)
        self.layout_items.setSpacing(8)
        self.layout_items.addStretch()
        self.zona_scroll.setWidget(contenedor)
        tarjeta_layout.addWidget(self.zona_scroll, stretch=1)

        separador = QFrame()
        separador.setProperty("class", "lineaSeparadora")
        tarjeta_layout.addWidget(separador)

        # Totales y acciones
        fila_inferior = QHBoxLayout()
        self.fila_inferior = fila_inferior
        fila_inferior.setSpacing(24)

        self.btn_limpiar = QPushButton("Limpiar lista")
        self.btn_limpiar.setObjectName("botonLimpiar")
        self.btn_limpiar.setCursor(Qt.PointingHandCursor)
        self.btn_limpiar.clicked.connect(self.limpiar_items)
        fila_inferior.addWidget(
            self.btn_limpiar, alignment=Qt.AlignBottom
        )
        fila_inferior.addStretch()

        tarjeta_totales = QFrame()
        tarjeta_totales.setObjectName("tarjetaTotales")
        aplicar_sombra(
            tarjeta_totales, desenfoque=20, desplazamiento=4, opacidad=34
        )
        totales = QVBoxLayout(tarjeta_totales)
        self.layout_totales = totales
        totales.setContentsMargins(20, 12, 20, 12)
        totales.setSpacing(3)
        self.lbl_base = QLabel()
        self.lbl_iva = QLabel()
        for texto, lbl in (
            ("Base imponible", self.lbl_base),
            ("Cuota IVA", self.lbl_iva),
        ):
            fila = QHBoxLayout()
            fila.addWidget(etiqueta(texto, clase="etiquetaTotal"))
            fila.addStretch()
            lbl.setProperty("class", "valorTotal")
            lbl.setAlignment(Qt.AlignRight)
            lbl.setMinimumWidth(110)
            fila.addWidget(lbl)
            totales.addLayout(fila)
        fila_total = QHBoxLayout()
        fila_total.addWidget(etiqueta("Total", nombre="etiquetaTotalFinal"))
        fila_total.addStretch()
        self.lbl_total_final = etiqueta("0,00 €", nombre="valorTotalFinal")
        self.lbl_total_final.setAlignment(Qt.AlignRight)
        fila_total.addWidget(self.lbl_total_final)
        totales.addLayout(fila_total)
        fila_inferior.addWidget(
            tarjeta_totales, alignment=Qt.AlignBottom
        )

        self.btn_pdf = QPushButton("Generar PDF")
        self.btn_pdf.setObjectName("botonGenerar")
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.clicked.connect(self.generar_documento)
        fila_inferior.addWidget(self.btn_pdf, alignment=Qt.AlignBottom)

        tarjeta_layout.addLayout(fila_inferior)
        layout.addWidget(tarjeta, stretch=1)

        self.lbl_estado = etiqueta("", nombre="barraEstado")
        self.lbl_estado.setFixedHeight(28)
        layout.addWidget(self.lbl_estado)
        return zona


    # ---------- estado y datos ----------
    def get_num_factura(self):
        return (
            f"{self.config_data['anio']}/"
            f"{(self.config_data['ultimo_num'] + 1):03d}"
        )

    def _releer_contador_desde_disco(self):
        """Adopta el contador de config.json si va por delante.

        El móvil es el maestro: el puente del PC escribe en
        config.json el contador del móvil, y esta aplicación se pone
        al día releyéndolo. La fusión nunca va hacia atrás:

        - Archivo con un año mayor que el de memoria: se adopta con
          su ultimo_num (incluido el caso de que el archivo ya esté
          en el año de hoy y la memoria siga en el anterior).
        - Mismo año: se adopta el ultimo_num mayor de los dos.
        - Archivo con un año menor: se ignora.
        - Si hoy ya es un año posterior a ambos, el contador empieza
          de nuevo en 0 para el año de hoy.

        No escribe el archivo (eso solo ocurre al generar una
        factura) y, si el archivo no existe o está a medio escribir,
        conserva el contador en memoria en silencio y se reintenta
        en la siguiente pasada. Devuelve True si el contador cambia.
        """
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                datos_archivo = json.load(f)
            if not isinstance(datos_archivo, dict):
                return False
            anio_archivo = int(datos_archivo["anio"])
            ultimo_archivo = max(0, int(datos_archivo["ultimo_num"]))
        except Exception:
            return False

        anio_memoria = int(self.config_data.get("anio", anio_archivo))
        ultimo_memoria = max(
            0, int(self.config_data.get("ultimo_num", 0))
        )

        if anio_archivo > anio_memoria:
            anio_nuevo, ultimo_nuevo = anio_archivo, ultimo_archivo
        elif anio_archivo == anio_memoria:
            anio_nuevo = anio_memoria
            ultimo_nuevo = max(ultimo_memoria, ultimo_archivo)
        else:
            anio_nuevo, ultimo_nuevo = anio_memoria, ultimo_memoria

        anio_hoy = datetime.date.today().year
        if anio_hoy > anio_nuevo:
            anio_nuevo, ultimo_nuevo = anio_hoy, 0

        if (anio_nuevo, ultimo_nuevo) == (anio_memoria, ultimo_memoria):
            return False

        self.config_data["anio"] = anio_nuevo
        self.config_data["ultimo_num"] = ultimo_nuevo
        # Conservar cualquier otro dato que trajera el archivo y que
        # no esté ya en memoria, para no perderlo al guardar.
        for clave, valor in datos_archivo.items():
            if clave not in ("anio", "ultimo_num"):
                self.config_data.setdefault(clave, valor)
        if hasattr(self, "lbl_num_doc"):
            self._actualizar_cabecera_documento()
        return True

    def changeEvent(self, evento):
        super().changeEvent(evento)
        # Al volver a esta ventana, ponerse al día con el contador
        # que el móvil haya dejado en config.json.
        if (
            evento.type() == QEvent.Type.ActivationChange
            and self.isActiveWindow()
        ):
            self._releer_contador_desde_disco()

    def _actualizar_cabecera_documento(self):
        if self.es_factura:
            self.lbl_num_doc.setText(
                f"Factura simplificada · {self.get_num_factura()}"
            )
        else:
            self.lbl_num_doc.setText("Ticket de venta · automático")

    def _cambiar_tipo(self, es_factura):
        self.es_factura = es_factura
        self._actualizar_cabecera_documento()

    def mostrar_estado(self, texto):
        self.lbl_estado.setText(texto)
        QTimer.singleShot(6000, lambda: self.lbl_estado.setText(""))

    def actualizar_combos(self):
        cliente_actual = self.combo_clientes.currentText()
        producto_actual = self.combo_productos.currentText()

        nombres_cli = [c.get("nombre", "") for c in self.clientes]
        self.combo_clientes.blockSignals(True)
        self.combo_clientes.clear()
        self.combo_clientes.addItems(nombres_cli)
        self.combo_clientes.setCurrentText(
            cliente_actual
            if cliente_actual in nombres_cli
            else (nombres_cli[0] if nombres_cli else "")
        )
        self.combo_clientes.blockSignals(False)

        nombres_prod = [p.get("desc", "") for p in self.productos]
        self.combo_productos.blockSignals(True)
        self.combo_productos.clear()
        self.combo_productos.addItems(nombres_prod)
        self.combo_productos.setCurrentText(
            producto_actual
            if producto_actual in nombres_prod
            else (nombres_prod[0] if nombres_prod else "")
        )
        self.combo_productos.blockSignals(False)
        self.auto_completar_producto(self.combo_productos.currentText())

    def auto_completar_producto(self, desc):
        prod = next((p for p in self.productos if p.get("desc") == desc), None)
        if prod:
            self.entry_precio.setText(str(prod.get("precio", 0.0)))
            self.entry_iva.setText(str(prod.get("iva", 10)))

    # ---------- artículos del documento ----------
    def agregar_item(self):
        try:
            desc = self.combo_productos.currentText().strip()
            cant = parse_numero(self.entry_cant.text())
            precio = parse_numero(self.entry_precio.text())
            iva = parse_iva(self.entry_iva.text())
            if not desc or cant <= 0 or precio < 0 or iva < 0:
                raise ValueError
        except ValueError:
            QMessageBox.critical(
                self,
                "Error",
                "Comprueba que la cantidad, el precio y el IVA "
                "sean números válidos.",
            )
            return

        subtotal = cant * precio
        total = subtotal * (1 + iva / 100)
        existente = next(
            (
                it
                for it in self.items_factura
                if it["desc"] == desc
                and it["precio"] == precio
                and it["iva"] == iva
            ),
            None,
        )
        if existente:
            existente["cant"] += cant
            existente["subtotal"] += subtotal
            existente["total"] += total
        else:
            self.items_factura.append(
                {
                    "desc": desc,
                    "cant": cant,
                    "precio": precio,
                    "iva": iva,
                    "subtotal": subtotal,
                    "total": total,
                }
            )
        self.refrescar_tabla()
        self.entry_cant.setText("1")
        self.mostrar_estado(f"«{desc}» añadido al documento.")

    def _recalcular_item(self, item):
        item["subtotal"] = item["cant"] * item["precio"]
        item["total"] = item["subtotal"] * (1 + item["iva"] / 100)

    def sumar_item(self, idx):
        if 0 <= idx < len(self.items_factura):
            self.items_factura[idx]["cant"] += 1.0
            self._recalcular_item(self.items_factura[idx])
            self.refrescar_tabla()

    def restar_item(self, idx):
        if 0 <= idx < len(self.items_factura):
            item = self.items_factura[idx]
            if item["cant"] > 1:
                item["cant"] -= 1.0
                self._recalcular_item(item)
            else:
                del self.items_factura[idx]
            self.refrescar_tabla()

    def eliminar_item(self, idx):
        if 0 <= idx < len(self.items_factura):
            del self.items_factura[idx]
            self.refrescar_tabla()

    def limpiar_items(self):
        self.items_factura.clear()
        self.refrescar_tabla()

    def refrescar_tabla(self):
        # Vaciar la lista visual (conservando el muelle final)
        while self.layout_items.count() > 1:
            elemento = self.layout_items.takeAt(0)
            widget = elemento.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        base, iva_total, total_final, _ = calcular_totales(self.items_factura)

        if not self.items_factura:
            vacio = QWidget()
            vacio_layout = QVBoxLayout(vacio)
            margen_vacio = 12 if self._compacto else 34
            vacio_layout.setContentsMargins(0, margen_vacio, 0, margen_vacio)
            vacio_layout.setSpacing(6)
            logo = QLabel()
            logo.setAlignment(Qt.AlignCenter)
            pix = pixmap_logo(
                LOGO_MARCA_FILE,
                84 if self._compacto else 120,
                58 if self._compacto else 82,
            )
            if not pix.isNull():
                logo.setPixmap(pix)
            vacio_layout.addWidget(logo)
            titulo = etiqueta(
                "Todavía no hay artículos", nombre="textoVacioTitulo"
            )
            titulo.setAlignment(Qt.AlignCenter)
            vacio_layout.addWidget(titulo)
            texto = etiqueta(
                "Elige un producto a la izquierda y pulsa "
                "«Añadir a la lista».",
                nombre="textoVacio",
            )
            texto.setAlignment(Qt.AlignCenter)
            vacio_layout.addWidget(texto)
            self.layout_items.insertWidget(0, vacio)
        else:
            for idx, item in enumerate(self.items_factura):
                self.layout_items.insertWidget(
                    idx, self._crear_fila_articulo(idx, item)
                )

        cantidad_total = sum(i["cant"] for i in self.items_factura)
        if cantidad_total == int(cantidad_total):
            texto_cantidad = str(int(cantidad_total))
        else:
            texto_cantidad = f"{cantidad_total:.1f}".replace(".", ",")
        self.lbl_contador.setText(
            f"{texto_cantidad} unidad"
            + ("es" if cantidad_total != 1 else "")
        )
        self.lbl_base.setText(euros(base))
        self.lbl_iva.setText(euros(iva_total))
        self.lbl_total_final.setText(euros(total_final))
        self.btn_pdf.setEnabled(bool(self.items_factura))
        self.btn_limpiar.setEnabled(bool(self.items_factura))

    def _crear_fila_articulo(self, idx, item):
        fila = QFrame()
        fila.setProperty("class", "filaArticulo")
        fila.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        layout = QHBoxLayout(fila)
        layout.setContentsMargins(14, 10, 10, 10)
        layout.setSpacing(10)

        textos = QVBoxLayout()
        textos.setSpacing(1)
        btn_nombre = QPushButton(item["desc"])
        btn_nombre.setProperty("class", "nombreArticulo")
        btn_nombre.setToolTip("Pulsa para sumar uno")
        btn_nombre.setCursor(Qt.PointingHandCursor)
        btn_nombre.clicked.connect(lambda _=False, i=idx: self.sumar_item(i))
        textos.addWidget(btn_nombre)
        textos.addWidget(
            etiqueta(
                f"{euros(item['precio'])} + IVA {item['iva']}%",
                clase="detalleArticulo",
            )
        )
        layout.addLayout(textos, stretch=1)

        controles = QHBoxLayout()
        controles.setSpacing(6)
        btn_menos = QPushButton("−")
        btn_menos.setProperty("class", "botonCantidad")
        btn_menos.setCursor(Qt.PointingHandCursor)
        btn_menos.clicked.connect(lambda _=False, i=idx: self.restar_item(i))
        controles.addWidget(btn_menos)
        cant = item["cant"]
        texto_cant = (
            str(int(cant)) if cant == int(cant) else f"{cant:.1f}".replace(".", ",")
        )
        lbl_cant = etiqueta(texto_cant, clase="cantidadArticulo")
        lbl_cant.setAlignment(Qt.AlignCenter)
        lbl_cant.setFixedWidth(34)
        controles.addWidget(lbl_cant)
        btn_mas = QPushButton("+")
        btn_mas.setProperty("class", "botonCantidad")
        btn_mas.setCursor(Qt.PointingHandCursor)
        btn_mas.clicked.connect(lambda _=False, i=idx: self.sumar_item(i))
        controles.addWidget(btn_mas)
        contenedor_controles = QWidget()
        contenedor_controles.setLayout(controles)
        contenedor_controles.setFixedWidth(118)
        layout.addWidget(contenedor_controles)

        lbl_total = etiqueta(euros(item["total"]), clase="totalArticulo")
        lbl_total.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lbl_total.setFixedWidth(96)
        layout.addWidget(lbl_total)

        btn_eliminar = QPushButton("✕")
        btn_eliminar.setProperty("class", "botonEliminarFila")
        btn_eliminar.setToolTip("Quitar de la lista")
        btn_eliminar.setCursor(Qt.PointingHandCursor)
        btn_eliminar.clicked.connect(
            lambda _=False, i=idx: self.eliminar_item(i)
        )
        layout.addWidget(btn_eliminar)
        return fila

    # ---------- generación del documento ----------
    def generar_documento(self):
        # Ponerse al día con el contador del móvil (config.json)
        # antes de calcular el número de este documento.
        self._releer_contador_desde_disco()
        if not self.items_factura:
            QMessageBox.warning(
                self, "Atención", "Añade al menos un producto a la lista."
            )
            return

        es_factura = self.es_factura
        emisor = self.txt_emisor.toPlainText().strip()
        nombre_cli = self.combo_clientes.currentText().strip()
        cliente_obj = next(
            (c for c in self.clientes if c.get("nombre") == nombre_cli),
            {"nombre": nombre_cli},
        )

        # La relectura ya ha aplicado el cambio de año si el archivo
        # se podía leer. Si no se podía (o no existía) y el contador
        # en memoria sigue en un año anterior, empieza el año de hoy
        # en memoria; el archivo solo se escribe al generar factura.
        anio_actual = datetime.date.today().year
        if int(self.config_data.get("anio", anio_actual)) < anio_actual:
            self.config_data["anio"] = anio_actual
            self.config_data["ultimo_num"] = 0
        anio_factura = int(self.config_data.get("anio", anio_actual))

        contador_actual = self.config_data.get("ultimo_num", 0) + 1
        contador_str = f"{contador_actual:03d}"
        nombre_cliente = nombre_archivo_cliente(nombre_cli)

        # Nombre con la fecha de hoy: Factura_<Cliente>_28_12_2026.pdf
        fecha_archivo = datetime.date.today().strftime("%d_%m_%Y")
        if es_factura:
            num_doc = f"{anio_factura}/{contador_str}"
            nombre_salida = (
                f"Factura_{nombre_cliente}_{fecha_archivo}.pdf"
            )
        else:
            num_doc = datetime.datetime.now().strftime("%H%M%S")
            nombre_salida = (
                f"Ticket_{nombre_cliente}_{fecha_archivo}.pdf"
            )

        # Como en el móvil: en la carpeta del cliente en el
        # Escritorio, con _2, _3, etc. si ya hay uno de hoy.
        ruta_salida, nombre_salida, donde_se_guarda = preparar_ruta_salida(
            nombre_cli, nombre_salida
        )

        base, iva_total, total_final, iva_grupos = calcular_totales(
            self.items_factura
        )

        try:
            pdf = TicketPDF()
            pdf.generar(
                es_factura,
                num_doc,
                emisor,
                cliente_obj,
                self.items_factura,
                base,
                iva_total,
                total_final,
                iva_grupos,
                ruta_salida,
            )
        except Exception as e:
            QMessageBox.critical(
                self, "Error", f"No se pudo generar el PDF: {e}"
            )
            return

        if es_factura:
            # Si el móvil ha facturado mientras se generaba el PDF,
            # su contador puede ir ya por delante: adoptarlo antes de
            # guardar para no escribir un número menor en el archivo.
            self._releer_contador_desde_disco()
            if int(self.config_data.get("anio", anio_factura)) == anio_factura:
                self.config_data["ultimo_num"] = max(
                    int(self.config_data.get("ultimo_num", 0)),
                    contador_actual,
                )
            guardar_json(CONFIG_FILE, self.config_data)
            self._actualizar_cabecera_documento()

        self.limpiar_items()
        self.mostrar_estado(
            f"Documento generado: {nombre_salida} · "
            f"Guardado en {donde_se_guarda}"
        )

        try:
            if sys.platform == "win32":
                os.startfile(ruta_salida)  # noqa: S606 (Windows)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", ruta_salida])
            else:
                subprocess.Popen(["xdg-open", ruta_salida])
        except Exception:
            QMessageBox.information(
                self,
                "Documento generado",
                f"Se ha guardado «{nombre_salida}» en {donde_se_guarda}.",
            )

    # ---------- actualizaciones ----------
    def comprobar_actualizacion(self, manual=False):
        if self._hilo_actualizacion is not None:
            return
        self._manual_actualizacion = manual
        if manual:
            self.btn_check_update.setEnabled(False)
            self.btn_check_update.setText("Buscando…")
        self._hilo_actualizacion = QThread(self)
        self._comprobador = ComprobadorActualizacion()
        self._comprobador.moveToThread(self._hilo_actualizacion)
        self._hilo_actualizacion.started.connect(self._comprobador.ejecutar)
        self._comprobador.terminado.connect(self._al_comprobar_actualizacion)
        self._comprobador.terminado.connect(self._hilo_actualizacion.quit)
        self._hilo_actualizacion.finished.connect(
            self._limpiar_hilo_actualizacion
        )
        self._hilo_actualizacion.start()

    def _limpiar_hilo_actualizacion(self):
        if self._comprobador is not None:
            self._comprobador.deleteLater()
        if self._hilo_actualizacion is not None:
            self._hilo_actualizacion.deleteLater()
        self._comprobador = None
        self._hilo_actualizacion = None

    def _al_comprobar_actualizacion(
        self, version_remota, url_nuevo_exe, sha256, error
    ):
        manual = getattr(self, "_manual_actualizacion", False)
        self.btn_check_update.setEnabled(True)
        self.btn_check_update.setText("Buscar actualización")
        if error is not None:
            if manual:
                QMessageBox.critical(
                    self,
                    "Error de conexión",
                    "No se pudo comprobar el estado de actualización:\n"
                    f"{error}",
                )
            return
        if version_remota and parse_version(version_remota) > parse_version(
            VERSION_ACTUAL
        ):
            VentanaAvisoActualizacion(
                self, version_remota, url_nuevo_exe, sha256=sha256
            ).exec()
        elif manual:
            QMessageBox.information(
                self,
                "Sin actualizaciones",
                f"Ya tienes la versión más reciente (v{VERSION_ACTUAL}).",
            )


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Facturación Obrador Belis")
    app.setStyleSheet(estilo_aplicacion())
    fuente = QFont("Segoe UI", 11)
    app.setFont(fuente)
    if os.path.exists(ICO_FILE):
        app.setWindowIcon(QIcon(ICO_FILE))
    ventana = FacturadorApp()
    ventana.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
