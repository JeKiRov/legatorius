# Legatorius

Legatorius lleva tu mensaje a las administraciones públicas españolas. Busca a quién avisar de un fallo de seguridad, identifica servicios externos en la portada y te ayuda a preguntarles qué datos tienen de ti.

Puedes escribir el nombre del organismo o el dominio de su web.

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

## Ver qué hace una web con tu visita

```bash
legatorius examen sevilla.org
legatorius examen sevilla.org --html informe.html
```

Lee la portada y, si tienes Chromium o Chrome, la abre con un perfil vacío para ver qué peticiones salen. No acepta cookies, no pulsa nada y no baja por la página. El informe recoge lo siguiente.

- con qué empresas se conecta la portada y cuáles reciben un aviso de la visita
- qué servicios de terceros solo aparecen en el código
- qué cookies de seguimiento deja y cuánto duran
- si publica el contacto de su delegado de protección de datos

El informe separa lo que se ha visto de lo que solo está escrito:

| En el informe | Qué quiere decir |
|---|---|
| Envía un aviso de la visita a… | Se ha visto salir una petición a la dirección donde esa herramienta recoge sus mediciones. |
| Envía un aviso a… marcado como «cookies denegadas» | La petición sale, pero la web indica a Google que no hay permiso. Va sin cookies de medición. |
| Se conecta con… | Descarga algo de esa empresa. No se ha visto que envíe mediciones. |
| Intenta conectar con…, pero no sale | Algo la corta. Si es tu red o tu DNS, en otra conexión podría salir. |
| El código nombra a…, pero el navegador no lo ha pedido | Puede esperar a que aceptes, a que bajes por la página o no usarse. |

Al abrir la portada, esas empresas reciben una visita desde tu conexión, igual que si entraras tú. Con `--sin-navegador` solo lee el código, y lo mismo hace si no encuentra el programa. Una referencia en el HTML no confirma que se envíen datos, y el informe lo dice.

El navegador tiene que ser Chromium o Chrome. Brave, Edge y Firefox bloquean rastreadores por su cuenta. Un bloqueador en tu red, como Pi-hole, también cambia el resultado. Si el programa está en otro sitio, indícalo en la variable `LEGATORIUS_NAVEGADOR`.

El informe HTML guarda la fecha y la lista de peticiones, sin los datos que van detrás del `?`. Una web puede cambiar de un día para otro, así que repite el examen antes de nombrar a un organismo en público. Nada de esto demuestra una infracción: es un punto de partida para comprobarlo y preguntar.

## Preguntar por tus datos

```bash
legatorius derecho acceso sevilla.org       # escribe la carta
legatorius enviado acceso sevilla.org       # la has enviado: calcula el plazo
legatorius plazos                           # qué vence y cuándo
legatorius reclamar 1                       # no contestan: escribe la reclamación
```

`derecho` prepara la carta para el delegado de protección de datos. Sirve para `acceso`, `rectificacion`, `supresion`, `oposicion`, `limitacion` y `portabilidad`. También para `brecha`, si crees que tus datos estaban en un robo.

Tienen un mes para contestar, y pueden ampliarlo dos más si te avisan antes. Pasado el plazo, `reclamar` prepara el texto y dice qué autoridad lo tramita: la [AEPD](https://sedeaepd.gob.es/) o la autoridad de Cataluña, País Vasco o Andalucía. Guarda siempre el justificante del envío, porque te lo van a pedir.

La agenda se queda en tu equipo, en `~/.local/share/legatorius/`. Legatorius no envía nada por ti. Las cartas son una ayuda y no sustituyen a un abogado.

## Directorio e informes

El fichero [organismos.csv](legatorius/datos/organismos.csv) incluye 6.582 organismos, entre ellos 6.323 ayuntamientos. Para corregir una entrada, abre una incidencia con el enlace a la fuente oficial. También puedes consultar dominios que no figuran en el directorio.

```bash
legatorius pasada --tipo universidad
legatorius pasada --tipo universidad --navegador
legatorius resumen resultados.json
```

La primera orden guarda los resultados y permite reanudar la consulta. La segunda hace lo mismo, pero abre cada portada en el navegador y tarda bastante más. La tercera genera un resumen en Markdown, con los contactos de seguridad y con los servicios que aparecen en sus portadas. Las cifras de envíos solo salen si has usado `--navegador`. Consulta las opciones con `legatorius pasada --help`.

El programa lee páginas públicas, respeta las restricciones de robots.txt y no comprueba vulnerabilidades. Las pruebas usan páginas simuladas y un servidor local.

```bash
python3 -m unittest
```

Con Chromium o Chrome instalado, una de ellas abre una web simulada y compara lo que apunta Legatorius con lo que recibe el servidor.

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
