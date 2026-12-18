[English](README.md) | [中文](README-zh.md) | [Español](README-es.md)

> [!IMPORTANT]
> El equipo de CozyLife recomienda usar [hass_cozylife_with_cli](https://github.com/doit-open-org/hass_cozylife_with_cli).

# CozyLife & Home Assistant

Esta integración te permite controlar tus dispositivos CozyLife desde Home Assistant a través de la red local. El equipo de CozyLife se encarga de su mantenimiento.

Se ha comprobado la compatibilidad con Home Assistant Core **2026.12.2**. Aún no se ha determinado la versión mínima compatible.

## Dispositivos compatibles

- **Luces** — Luces de colores (RGBCW) y luces blancas (CW). En ambos casos puedes ajustar la temperatura de color de la luz blanca.
- **Interruptores y enchufes** — En los modelos compatibles con varios canales, el interruptor principal controla todos los canales a la vez. Cada canal tiene además su propio interruptor. El interruptor principal aparece como **encendido** si al menos un canal está encendido.
- **Motores** — Usa el interruptor para poner en marcha o detener el motor.
- **Cuenta atrás** — Si una luz, un interruptor, un enchufe o un motor admite esta función, la integración crea una entidad numérica. Introduce un número entero de segundos entre 1 y 86 400. Para cancelar la cuenta atrás, introduce 0.

## Requisitos de red

Home Assistant debe poder comunicarse con los dispositivos a través de la red local. Para detectar dispositivos automáticamente, la integración envía mensajes de difusión mediante User Datagram Protocol por el puerto 6095. Para controlar los dispositivos y consultar su estado, utiliza Transmission Control Protocol por el puerto 5555.

Home Assistant necesita acceso a Internet para descargar por primera vez la información de los productos o consultar un modelo desconocido. La integración guarda una copia local del catálogo de productos para cada idioma y vuelve a cargarla tras cada reinicio. Sin conexión a Internet, puedes seguir controlando los dispositivos cuya información ya está guardada. Si cambias de idioma, es posible que tengas que descargar el catálogo de nuevo.

## Instalación y configuración

1. Localiza el [directorio de configuración de Home Assistant](https://www.home-assistant.io/docs/configuration/#to-find-the-configuration-directory) que contiene el archivo `configuration.yaml`.
2. Copia la carpeta `custom_components/hass_cozylife_local_pull/` del repositorio en `<config>/custom_components/`. Si la carpeta `custom_components` no existe, créala. Si clonas todo el repositorio en esa carpeta, quedará un nivel de directorios adicional y Home Assistant no encontrará la integración. Comprueba que el archivo de manifiesto esté en `<config>/custom_components/hass_cozylife_local_pull/manifest.json`.
3. Elige uno de los dos métodos de configuración que se describen a continuación.

### Configuración desde Home Assistant

1. Reinicia Home Assistant y ve a **Configuración → Dispositivos y servicios → Añadir integración**.
2. Busca y selecciona **CozyLife local**.
3. Elige el idioma de los nombres de los productos y cómo quieres detectar los dispositivos. Si introduces varias direcciones, sepáralas con comas o saltos de línea. Pulsa **Enviar**.

Para cambiar estos ajustes más adelante, ve a **Configuración → Dispositivos y servicios → CozyLife local**. Abre el menú de tres puntos junto a la entrada existente y selecciona **Reconfigurar**.

### Configuración mediante `configuration.yaml`

Añade el siguiente bloque a `configuration.yaml` y reinicia Home Assistant. Para añadir dispositivos manualmente, quita el signo `#` y el espacio que le sigue en la línea de `ip` y en las líneas de la lista. Sustituye las direcciones de ejemplo por las direcciones locales de tus dispositivos.

```yaml
hass_cozylife_local_pull:
  lang: en
  auto_discovery: true
  # ip:
  #   - "192.0.2.10"
  #   - "192.0.2.11"
```

Mientras el bloque `hass_cozylife_local_pull` siga en `configuration.yaml`, no podrás cambiar los ajustes desde la interfaz de Home Assistant. Para usar la interfaz, elimina el bloque completo, reinicia Home Assistant y selecciona **Reconfigurar** en la entrada existente.

### Opciones de configuración

- `lang` indica el idioma del catálogo de productos. El valor predeterminado es `en`. Para ver los nombres de los productos en español, usa `lang: es`. Los valores admitidos son `zh`, `en`, `es`, `pt`, `ja`, `ru`, `nl`, `ko`, `fr` y `de`.
- `auto_discovery` activa la detección automática de dispositivos de forma predeterminada (`true`). Si está activada, la integración busca dispositivos al iniciarse y después cada **60 segundos**.
- `ip` contiene las direcciones locales de uno o varios dispositivos en formato Internet Protocol version 4 (IPv4). El valor predeterminado es una lista vacía (`[]`).

### Detección de dispositivos

- **Solo automática** — Usa `auto_discovery: true` y omite `ip`.
- **Automática y manual** — Usa `auto_discovery: true` y añade a `ip` las direcciones de los dispositivos a los que no llegan los mensajes de difusión.
- **Solo manual** — Usa `auto_discovery: false` e incluye al menos una dirección válida en `ip`. Sin una dirección válida, la integración no se cargará.

## Solución de problemas

- **La integración no aparece** — Comprueba la ruta de `manifest.json` y asegúrate de haber reiniciado Home Assistant después de copiar la integración. Si usas `configuration.yaml`, revisa también la sangría.
- **El dispositivo no aparece o no está disponible** — Si has activado la detección automática, espera a la siguiente búsqueda. Si has añadido el dispositivo manualmente, revisa la dirección configurada. Comprueba que el dispositivo esté conectado, que el router permita la comunicación entre dispositivos y que la red permita el tráfico por los puertos indicados en los requisitos de red.
- **No se reconoce el modelo o faltan interruptores de canal** — Comprueba que Home Assistant tenga acceso a Internet para descargar el catálogo de productos. La integración solo crea interruptores individuales si la información del producto indica que el modelo tiene varios canales.
- **Consultar los registros** — Ve a **Configuración → Sistema → Registros** y busca `hass_cozylife_local_pull`. Revisa las entradas del inicio de Home Assistant y las anteriores y posteriores al fallo. Consulta la [guía de solución de problemas de Home Assistant](https://www.home-assistant.io/docs/configuration/troubleshooting/) para saber cómo recopilar los registros.

## Cómo informar de un problema

[Abre una incidencia](https://github.com/cozylife/hass_cozylife_local_pull/issues) o escribe a [info@cozylife.app](mailto:info@cozylife.app) con el asunto `hass support`. Indica la versión de Home Assistant Core, el modelo del dispositivo y los pasos para reproducir el problema. Antes de compartir fragmentos de los registros, elimina las credenciales, los identificadores de los dispositivos y las direcciones de red.

## Compatibilidad prevista

- Sensores

## Licencia

Este proyecto se distribuye bajo la [licencia MIT](LICENSE).
