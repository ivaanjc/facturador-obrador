# Facturación Obrador Belis — PC (v2.0.5)

Nueva versión de escritorio de la aplicación del repositorio
`ivaanjc/facturador-obrador`, con la **misma funcionalidad** que la
versión 1.0.2 y un diseño renovado, más bonito y más fácil de usar
(degradado cálido en la barra lateral, tarjetas con sombra suave,
totales destacados y filas de artículos con efecto al pasar el ratón).
La ventana se adapta a pantallas pequeñas y a la escala de Windows:
en portátiles de 13,3" o con la escala subida arranca en un modo
compacto ordenado, con los mismos controles.

## Qué hace (igual que antes)

- **Factura simplificada** con contador anual automático
  (`2026/001`, `2026/002`, …) o **ticket de venta**, a elegir arriba
  a la izquierda. El contador se sincroniza con el móvil, que es el
  maestro (ver «Sincronización con el móvil» más abajo).
- Datos del **emisor** editables.
- **Clientes** y **productos** con buscador y ventana de gestión
  (botón ⚙): guardar, actualizar y eliminar. Se guardan en
  `clientes.json` y `productos.json`, en el mismo formato de siempre,
  así que sirven los archivos de la versión anterior y los de la
  app Android.
- Añadir productos con **cantidad, precio e IVA**; si repites un
  producto se suma a la misma línea. En la lista puedes sumar y
  restar con **+ / −**, pulsar el nombre para sumar uno y quitar
  líneas con **✕**.
- **Base imponible, cuota de IVA y total** siempre a la vista.
- **Generar PDF** de 80 × 220 mm con el logo, desglose de IVA y el
  nombre con la fecha de hoy
  (`Factura_<cliente>_<día>_<mes>_<año>.pdf`, p. ej.
  `Factura_Silem_28_12_2026.pdf`; para ticket, `Ticket_...`). Como
  en el móvil, el PDF se guarda en la **carpeta de cada cliente
  directamente en el Escritorio** (`Escritorio\<Cliente>\`, creando
  la carpeta si no existe) y se abre automáticamente. Si ese día ya
  hay una factura de ese cliente, el siguiente archivo lleva `_2`
  al final, luego `_3`, etc., sin sobrescribir nunca.
- **Actualización automática**: al pulsar **«Buscar actualización»**
  (y también avisa sola al abrir si hay una nueva), la aplicación
  descarga la nueva versión de GitHub, la instala y se reinicia,
  sin tocar `clientes.json`, `productos.json` ni `config.json`.
  La descarga se verifica con su firma SHA-256 antes de instalarla.

## Dónde se guardan los PDF

Igual que en la app del móvil: cada PDF va a la carpeta de su
cliente directamente en el Escritorio, por ejemplo
`Escritorio\Silem\Factura_Silem_28_12_2026.pdf`. La carpeta se crea
sola la primera vez, conserva espacios y acentos del nombre del
cliente, y si no hay cliente se usa `Cliente Mostrador`. El
Escritorio se localiza aunque esté redirigido a OneDrive. Una
segunda factura del mismo cliente el mismo día se guarda como
`Factura_Silem_28_12_2026_2.pdf`, la tercera con `_3`, y así
sucesivamente; lo mismo vale para los tickets con su prefijo
`Ticket_`. Al generarlo, el PDF se abre y la barra de estado dice
en qué carpeta ha quedado guardado.

## Impresora Epson TM-T20 (bordes del ticket)

El papel es de 80 mm, pero el área imprimible real de la TM-T20 es
de **72 mm**. Por eso todo el contenido del PDF va entre **5 y 75 mm**
(70 mm de ancho), dentro del área imprimible y con 1 mm de seguridad
a cada lado: ni las líneas ni la columna «Total» quedan pegadas al
borde. El logo va separado del encabezado y la letra tiene el tamaño
de la versión original.

Al imprimir el PDF en Windows, deja estos ajustes:

- Impresora: la **Epson TM-T20**.
- Papel: **80 × 220 mm** (o rollo de 80 mm, según el driver).
- Escala: **100 % / tamaño real**. No uses «Ajustar a la página»,
  porque encoge el ticket.
- Márgenes: ninguno o los mínimos que permita el visor de PDF.

## Cómo usarla en Windows

### Opción recomendada: crear el .exe

1. Descomprime esta carpeta en el ordenador.
2. Haz doble clic en **`Compilar EXE.bat`** y espera a que termine
   (la primera vez descarga lo necesario; necesita internet y Python
   instalado).
3. El ejecutable queda en **`dist\facturador2026.exe`**, junto a
   `clientes.json` y `productos.json`.

### Opción rápida: abrirla sin compilar

Haz doble clic en **`Abrir aplicacion.bat`**. La primera vez prepara
todo (tarda unos minutos) y después abre directamente.

## ⚠️ Antes de usarla en la tienda: tus datos y el contador

La aplicación guarda los datos en los archivos JSON que están **junto
al ejecutable**. Para no perder nada ni repetir números de factura:

1. Copia tus **`clientes.json`**, **`productos.json`** y, sobre todo,
   **`config.json`** actuales (los de la carpeta de la aplicación que
   usas ahora) junto al nuevo `facturador2026.exe`, sustituyendo los
   que haya.
2. El `config.json` es el que lleva el número de factura por el que
   vas: si no lo copias, la numeración empezaría de nuevo en `001`.
3. Los `clientes.json` y `productos.json` incluidos en esta carpeta
   son los que había en GitHub; los del ordenador de la tienda pueden
   estar más actualizados, por eso conviene copiar esos.

## Sincronización con el móvil (número de factura)

El **móvil es el maestro** del número de factura y el PC se pone al
día solo, sin bloquearse:

- Cuando se factura desde el móvil, el **puente del PC** actualiza el
  `config.json` que está junto a esta aplicación con el contador del
  móvil.
- Esta aplicación **relee ese `config.json` ella sola**: cada pocos
  segundos, al volver a su ventana y justo antes de generar un
  documento. Si el móvil ha facturado mientras la aplicación estaba
  abierta, el número de la cabecera cambia solo, sin cerrarla.
- El contador **nunca va hacia atrás**: si el archivo trae un número
  menor que el que ya lleva el PC, se ignora. Y si se factura desde
  el PC, su contador avanza igual que siempre y el móvil se pondrá
  al día en su siguiente sincronización.
- Los **tickets** no consumen número de factura, como hasta ahora.

Al instalarlo, lo único que hay que dejar bien es que el **puente
apunte al `config.json` de esta aplicación** (el que está junto al
`facturador2026.exe`); cómo se configura eso está explicado en el
LEEME del puente. No hay que copiar el contador a mano cada vez: con
el puente en marcha, la sincronización es automática.

## Archivos

| Archivo | Para qué sirve |
| --- | --- |
| `facturador2026.py` | Código de la aplicación (Python + PySide6) |
| `Compilar EXE.bat` | Crea `dist\facturador2026.exe` con PyInstaller |
| `Publicar actualizacion.bat` | Publica una versión nueva en GitHub para que la app se actualice sola |
| `Abrir aplicacion.bat` | Abre la aplicación sin compilar |
| `clientes.json` / `productos.json` | Clientes y productos |
| `config.json` | Contador anual de facturas (se crea al abrirla) |
| `logo.png` | Logo (en el repositorio; si están `logo_marca.png` o `icono.ico` junto al código también se usan, y si no, la app y `Compilar EXE.bat` caen al logo y a `fuentes-letra\icono.ico`) |
| `version.json` | Versión para la comprobación de actualizaciones |
| `requirements.txt` | Dependencias de Python |

## Publicar una actualización (para Ivan)

La actualización automática funciona así: la aplicación lee
`version.json` del repositorio; si la versión publicada es mayor que
la instalada, descarga el `.exe` de la release indicada, verifica su
SHA-256, sustituye el ejecutable y se reinicia sola.

Para publicar una versión nueva, desde el clon del repositorio
`ivaanjc/facturador-obrador` (con git y GitHub CLI con sesión
iniciada), haz doble clic en **`Publicar actualizacion.bat`** e
indica el número de versión. El script pone la versión en el código,
compila el `.exe`, crea la release en GitHub con el ejecutable,
calcula su SHA-256, actualiza `version.json` y sube el código. A
partir de ahí, en la tienda solo hay que pulsar
**«Buscar actualización»**.

## Nota

El código de esta versión está en el repositorio
`facturador-obrador`. Falta publicar la primera release con el
`.exe` compilado en Windows; hasta entonces, `version.json` en
GitHub sigue apuntando a la versión anterior para que el botón de
actualización no intente descargar algo que aún no existe. Cuando
se publique esa release, las siguientes actualizaciones ya llegarán
solas con el botón.
