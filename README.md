# Legatorius

Legatorius busca el contacto de seguridad de una administración pública española. Puedes escribir el nombre del organismo o el dominio de su web.

Si solo encuentro el correo de registro de un ayuntamiento, prefiero preguntar quién puede recibir el informe antes de enviar detalles técnicos. Legatorius prepara ese primer mensaje y deja el envío en tus manos.

![Legatorius en Kitty. El ayuntamiento ficticio de Villaprueba publica un contacto en security.txt](docs/captura.png)

*Captura de mi máquina virtual JeKiRo en VMware. Usé una web simulada y el buzón ficticio `prueba@ayuntamiento.example`. El prefijo `demo` pertenece al entorno de pruebas. Los comandos de uso empiezan por `legatorius`.*

## Instalación

Necesitas Python 3.10 o posterior. Legatorius usa la biblioteca estándar de Python.

```bash
git clone https://github.com/JeKiRov/legatorius.git
cd legatorius
pipx install .
```

Si ya tienes un entorno virtual activo, puedes usar `python -m pip install .` en lugar de pipx.

## Buscar un contacto

```bash
legatorius lista granada
legatorius ayuntamiento de sevilla
legatorius sevilla.org
legatorius mensaje sevilla.org
```

El primer comando busca en el directorio local. Los dos siguientes consultan la web y el último prepara un borrador para que lo revises. Con `legatorius sevilla.org --json` puedes guardar la respuesta en un formato estructurado.

Legatorius da prioridad al contacto de seguridad publicado en [security.txt](https://www.rfc-editor.org/rfc/rfc9116) o en la web. A falta de ese contacto, busca un buzón de informática, de protección de datos o de atención general. También indica a qué equipo de respuesta puedes acudir si el organismo no contesta.

Si la web bloquea la consulta, el resultado queda sin comprobar. Eso no significa que el organismo carezca de un canal de seguridad. Antes de compartir detalles, confirma quién va a recibirlos.

## Directorio e informes

El fichero [organismos.csv](legatorius/datos/organismos.csv) incluye 6.582 organismos, entre ellos 6.323 ayuntamientos. Para corregir una entrada, abre una incidencia con el enlace a la fuente oficial. También puedes consultar dominios que no figuran en el directorio.

```bash
legatorius pasada --tipo universidad
legatorius resumen resultados.json
```

La primera orden guarda los resultados y permite reanudar la consulta. La segunda genera un resumen en Markdown. Consulta las opciones con `legatorius pasada --help`.

El programa lee páginas públicas, respeta las restricciones de robots.txt y no comprueba vulnerabilidades. Las pruebas usan páginas simuladas y un servidor local.

```bash
python3 -m unittest
```

[Proyecto en JeKiRo](https://jekiro.com/proyectos/legatorius)

## Datos y licencia

El código tiene licencia [MIT](LICENSE). Los datos conservan la suya:

| Dato | Fuente | Licencia |
|---|---|---|
| Webs municipales | [Wikidata](https://www.wikidata.org/) | CC0 |
| Municipios y población | INE, a través de [territorios-es](https://github.com/alertapublica/territorios-es) | CC BY 4.0 |
| Universidades | RUCT, a través de [datos-referencia](https://github.com/cristianemek/datos-referencia) | CC BY 4.0 |
| Estado y comunidades | [administracion.gob.es](https://administracion.gob.es/) y revisión manual | – |

El INE no participa en este proyecto ni lo respalda.
