"""Construye legatorius/datos/organismos.csv. Solo hace falta para rehacer el directorio desde cero.

Fuentes: Wikidata (CC0) para las webs municipales; INE (CC BY 4.0) para nombres y población, a través
de territorios-es; RUCT para universidades; administracion.gob.es y mjusticia.gob.es para el Estado y
las comunidades. Las demás webs se revisaron a mano y cada pasada vuelve a comprobar su identidad.
"""
import collections
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

municipios_csv, comunidades_csv, universidades_csv, webs_json = map(Path, sys.argv[1:5])
SALIDA = Path(__file__).resolve().parents[1] / "legatorius" / "datos" / "organismos.csv"
AJENAS = re.compile(r"(youtube|facebook|twitter|instagram|wikipedia|blogspot|wordpress|pueblos-espana|geo\.ya\.com|"
                    r"google|dtinformatica|\.es\.tl|galeon|terra\.es|iespana|miarroba|webcindario|jimdo|wixsite|"
                    r"archive\.org|minube|tripadvisor|webs\.com|\.tk$|todopueblos|pueblosdeespana|geocities|staragon)", re.I)


def slug(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


comunidades = {r["ine"]: r["short_es"] or r["name_es"] for r in csv.DictReader(comunidades_csv.open(encoding="utf8"))}
PROV = {}
filas = []


def pon(id_, nombre, tipo, web, comunidad="", poblacion="", alias="", fuente="revisión manual"):
    filas.append(dict(id=id_, nombre=nombre, tipo=tipo, comunidad=comunidad, poblacion=poblacion,
                      web=web, alias=alias, fuente=fuente))


# ── Estado ────────────────────────────────────────────────────────────────
AGE = "administracion.gob.es"
for nombre, web, alias in [
    ("Presidencia del Gobierno", "www.lamoncloa.gob.es", "Moncloa"),
    ("Ministerio de Agricultura, Pesca y Alimentación", "www.mapa.gob.es", "MAPA"),
    ("Ministerio de Asuntos Exteriores, Unión Europea y Cooperación", "www.exteriores.gob.es", "MAEC"),
    ("Ministerio de Ciencia, Innovación y Universidades", "www.ciencia.gob.es", ""),
    ("Ministerio de Cultura", "www.cultura.gob.es", ""),
    ("Ministerio de Defensa", "www.defensa.gob.es", ""),
    ("Ministerio de Derechos Sociales, Consumo y Agenda 2030", "www.dsca.gob.es", ""),
    ("Ministerio de Economía, Comercio y Empresa", "portal.mineco.gob.es", "MINECO"),
    ("Ministerio de Educación, Formación Profesional y Deportes", "www.educacionfpydeportes.gob.es", ""),
    ("Ministerio de Hacienda", "www.hacienda.gob.es", ""),
    ("Ministerio de Igualdad", "www.igualdad.gob.es", ""),
    ("Ministerio de Inclusión, Seguridad Social y Migraciones", "www.inclusion.gob.es", ""),
    ("Ministerio de Industria y Turismo", "www.mintur.gob.es", "MINTUR"),
    ("Ministerio del Interior", "www.interior.gob.es", ""),
    ("Ministerio de Juventud e Infancia", "www.juventudeinfancia.gob.es", ""),
    ("Ministerio de Política Territorial y Memoria Democrática", "mptmd.gob.es", ""),
    ("Ministerio de la Presidencia, Justicia y Relaciones con las Cortes", "www.mpr.gob.es", "Ministerio de Justicia"),
    ("Ministerio de Sanidad", "www.sanidad.gob.es", ""),
    ("Ministerio de Trabajo y Economía Social", "www.mites.gob.es", "MITES"),
    ("Ministerio para la Transformación Digital y de la Función Pública", "digital.gob.es", ""),
    ("Ministerio para la Transición Ecológica y el Reto Demográfico", "www.miteco.gob.es", "MITECO"),
    ("Ministerio de Transportes y Movilidad Sostenible", "www.transportes.gob.es", ""),
    ("Ministerio de Vivienda y Agenda Urbana", "www.mivau.gob.es", "MIVAU"),
]:
    pon("gob-" + slug(nombre.replace("Ministerio ", ""))[:40].strip("-"), nombre, "ministerio", web, "Estado", alias=alias, fuente=AGE)

for nombre, web, alias, fuente in [
    ("Casa Real", "www.casareal.es", "Casa de S.M. el Rey; Su Majestad el Rey", AGE),
    ("Congreso de los Diputados", "www.congreso.es", "", AGE),
    ("Senado de España", "www.senado.es", "", AGE),
    ("Tribunal Constitucional", "www.tribunalconstitucional.es", "", AGE),
    ("Tribunal de Cuentas", "www.tcu.es", "", AGE),
    ("Consejo General del Poder Judicial", "www.poderjudicial.es", "CGPJ; Poder Judicial; juzgados; tribunales", "revisión manual"),
    ("Defensor del Pueblo", "www.defensordelpueblo.es", "", AGE),
    ("Consejo de Estado", "www.consejo-estado.es", "", AGE),
    ("Consejo Económico y Social", "www.ces.es", "CES", AGE),
    ("Banco de España", "www.bde.es", "", AGE),
    ("Consejo de Seguridad Nuclear", "www.csn.es", "CSN", AGE),
    ("Agencia Española de Protección de Datos", "www.aepd.es", "AEPD", AGE),
    ("Fiscalía General del Estado", "www.fiscal.es", "", "revisión manual"),
]:
    pon("est-" + slug(nombre), nombre, "institucion", web, "Estado", alias=alias, fuente=fuente)

for nombre, web, alias in [
    ("Agencia Tributaria", "sede.agenciatributaria.gob.es", "AEAT; Hacienda"),
    ("Seguridad Social", "www.seg-social.es", "TGSS; INSS"),
    ("Servicio Público de Empleo Estatal", "www.sepe.es", "SEPE; paro; INEM"),
    ("Dirección General de Tráfico", "www.dgt.es", "DGT"),
    ("Policía Nacional", "www.policia.es", "DNI"),
    ("Guardia Civil", "www.guardiacivil.es", ""),
    ("Instituto Nacional de Estadística", "www.ine.es", "INE"),
    ("Agencia Estatal de Meteorología", "www.aemet.es", "AEMET"),
    ("Boletín Oficial del Estado", "www.boe.es", "BOE"),
    ("Dirección General del Catastro", "www.catastro.hacienda.gob.es", "Catastro"),
    ("Fábrica Nacional de Moneda y Timbre", "www.fnmt.es", "FNMT; certificado digital; CERES"),
    ("Instituto Nacional de Ciberseguridad", "www.incibe.es", "INCIBE"),
    ("Centro Criptológico Nacional", "www.ccn.cni.es", "CCN; CCN-CERT"),
    ("Comisión Nacional de los Mercados y la Competencia", "www.cnmc.es", "CNMC"),
    ("Comisión Nacional del Mercado de Valores", "www.cnmv.es", "CNMV"),
    ("Consejo Superior de Investigaciones Científicas", "www.csic.es", "CSIC"),
    ("Instituto de Salud Carlos III", "www.isciii.es", "ISCIII"),
    ("Agencia Española de Medicamentos y Productos Sanitarios", "www.aemps.gob.es", "AEMPS"),
    ("Agencia Española de Seguridad Alimentaria y Nutrición", "www.aesan.gob.es", "AESAN"),
    ("Instituto de Mayores y Servicios Sociales", "www.imserso.es", "IMSERSO"),
    ("MUFACE", "www.muface.es", "Mutualidad General de Funcionarios"),
    ("Instituto Nacional de Administración Pública", "www.inap.es", "INAP"),
    ("Red.es", "www.red.es", ""),
    ("RedIRIS", "www.rediris.es", ""),
    ("ICEX España Exportación e Inversiones", "www.icex.es", "ICEX"),
    ("Instituto de Crédito Oficial", "www.ico.es", "ICO"),
    ("Biblioteca Nacional de España", "www.bne.es", "BNE"),
    ("Museo Nacional del Prado", "www.museodelprado.es", ""),
    ("Museo Nacional Centro de Arte Reina Sofía", "www.museoreinasofia.es", ""),
    ("Instituto Cervantes", "www.cervantes.es", ""),
    ("Oficina Española de Patentes y Marcas", "www.oepm.es", "OEPM"),
    ("Centro de Investigaciones Sociológicas", "www.cis.es", "CIS"),
    ("Instituto Geográfico Nacional", "www.ign.es", "IGN"),
    ("Instituto Geológico y Minero de España", "www.igme.es", "IGME"),
    ("Agencia Estatal de Seguridad Aérea", "www.seguridadaerea.gob.es", "AESA"),
    ("Punto de Acceso General", "administracion.gob.es", "060"),
    ("Confederación Hidrográfica del Ebro", "www.chebro.es", "CHE"),
    ("Confederación Hidrográfica del Tajo", "www.chtajo.es", ""),
    ("Confederación Hidrográfica del Guadalquivir", "www.chguadalquivir.es", ""),
    ("Confederación Hidrográfica del Duero", "www.chduero.es", ""),
    ("Confederación Hidrográfica del Júcar", "www.chj.es", ""),
    ("Confederación Hidrográfica del Segura", "www.chsegura.es", ""),
    ("Confederación Hidrográfica del Guadiana", "www.chguadiana.es", ""),
]:
    pon("org-" + slug(nombre), nombre, "organismo", web, "Estado", alias=alias)

for nombre, web, alias in [
    ("Correos", "www.correos.es", ""), ("Renfe", "www.renfe.com", ""), ("Adif", "www.adif.es", ""),
    ("Aena", "www.aena.es", "aeropuertos"), ("ENAIRE", "www.enaire.es", ""), ("Puertos del Estado", "www.puertos.es", ""),
    ("RTVE", "www.rtve.es", "Radio Televisión Española; TVE; RNE"), ("Paradores", "www.parador.es", ""),
    ("Loterías y Apuestas del Estado", "www.loteriasyapuestas.es", "SELAE"), ("Ineco", "www.ineco.com", ""),
    ("Tragsa", "www.tragsa.es", ""), ("Enresa", "www.enresa.es", ""), ("Navantia", "www.navantia.es", ""),
    ("Agencia EFE", "www.efe.com", "EFE"),
]:
    pon("emp-" + slug(nombre), nombre, "empresa", web, "Estado", alias=alias)

# ── Comunidades ───────────────────────────────────────────────────────────
MJ = "mjusticia.gob.es"
CCAA = {
    "01": ("Junta de Andalucía", "www.juntadeandalucia.es", "Servicio Andaluz de Salud", "www.sspa.juntadeandalucia.es", "Parlamento de Andalucía", "www.parlamentodeandalucia.es"),
    "02": ("Gobierno de Aragón", "www.aragon.es", "Servicio Aragonés de Salud", "www.saludinforma.es", "Cortes de Aragón", "www.cortesaragon.es"),
    "03": ("Principado de Asturias", "www.asturias.es", "Servicio de Salud del Principado de Asturias", "www.sespa.es", "Junta General del Principado de Asturias", "www.jgpa.es"),
    "04": ("Govern de les Illes Balears", "www.caib.es", "Servei de Salut de les Illes Balears", "www.ibsalut.es", "Parlament de les Illes Balears", "www.parlamentib.es"),
    "05": ("Gobierno de Canarias", "www.gobiernodecanarias.org", "", "", "Parlamento de Canarias", "www.parcan.es"),
    "06": ("Gobierno de Cantabria", "www.cantabria.es", "Servicio Cántabro de Salud", "www.scsalud.es", "Parlamento de Cantabria", "www.parlamento-cantabria.es"),
    "07": ("Junta de Castilla y León", "www.jcyl.es", "Sanidad de Castilla y León", "www.saludcastillayleon.es", "Cortes de Castilla y León", "www.ccyl.es"),
    "08": ("Junta de Comunidades de Castilla-La Mancha", "www.castillalamancha.es", "Servicio de Salud de Castilla-La Mancha", "sanidad.castillalamancha.es", "Cortes de Castilla-La Mancha", "www.cortesclm.es"),
    "09": ("Generalitat de Catalunya", "web.gencat.cat", "Servei Català de la Salut", "catsalut.gencat.cat", "Parlament de Catalunya", "www.parlament.cat"),
    "10": ("Generalitat Valenciana", "www.gva.es", "Conselleria de Sanidad de la Generalitat Valenciana", "www.san.gva.es", "Corts Valencianes", "www.cortsvalencianes.es"),
    "11": ("Junta de Extremadura", "www.juntaex.es", "Servicio Extremeño de Salud", "saludextremadura.ses.es", "Asamblea de Extremadura", "www.asambleaex.es"),
    "12": ("Xunta de Galicia", "www.xunta.gal", "Servizo Galego de Saúde", "www.sergas.es", "Parlamento de Galicia", "www.parlamentodegalicia.es"),
    "13": ("Comunidad de Madrid", "www.comunidad.madrid", "", "", "Asamblea de Madrid", "www.asambleamadrid.es"),
    "14": ("Comunidad Autónoma de la Región de Murcia", "www.carm.es", "Servicio Murciano de Salud", "www.murciasalud.es", "Asamblea Regional de Murcia", "www.asambleamurcia.es"),
    "15": ("Gobierno de Navarra", "www.navarra.es", "", "", "Parlamento de Navarra", "www.parlamentodenavarra.es"),
    "16": ("Gobierno Vasco", "www.euskadi.eus", "Osakidetza", "www.osakidetza.euskadi.eus", "Parlamento Vasco", "www.legebiltzarra.eus"),
    "17": ("Gobierno de La Rioja", "www.larioja.org", "Rioja Salud", "www.riojasalud.es", "Parlamento de La Rioja", "www.parlamento-larioja.org"),
}
for cod, (gob, web, salud, wsalud, parl, wparl) in CCAA.items():
    c = comunidades[cod]
    pon("ca-" + cod, gob, "comunidad", web, c, alias=c, fuente=MJ)
    if salud:
        pon("sal-" + cod, salud, "sanidad", wsalud, c, alias="sanidad; hospitales; salud")
    pon("par-" + cod, parl, "institucion", wparl, c)

C = comunidades
for nombre, web, c, alias in [
    ("Hospital Universitario Virgen del Rocío", "www.hospitaluvrocio.es", "01", ""),
    ("Hospital Universitario Virgen Macarena", "www.hospitalmacarena.es", "01", ""),
    ("Hospital Universitario Virgen de las Nieves", "www.huvn.es", "01", ""),
    ("Hospital Regional Universitario de Málaga", "www.hospitalregionaldemalaga.es", "01", "Carlos Haya"),
    ("Hospital Universitario Virgen de la Victoria", "www.huvv.es", "01", "Clínico Málaga"),
    ("Hospital Universitario Torrecárdenas", "www.hospitaltorrecardenas.es", "01", ""),
    ("Hospital Universitario Marqués de Valdecilla", "www.humv.es", "06", "Valdecilla"),
    ("Hospital Universitari Son Espases", "www.hospitalsonespases.es", "04", ""),
    ("Hospital Universitari Vall d'Hebron", "www.vallhebron.com", "09", ""),
    ("Hospital Universitari de Bellvitge", "www.bellvitgehospital.cat", "09", ""),
    ("Hospital Clínic de Barcelona", "www.clinicbarcelona.org", "09", ""),
    ("Hospital de la Santa Creu i Sant Pau", "www.santpau.cat", "09", ""),
    ("Hospital del Mar", "www.hospitaldelmar.cat", "09", "Parc de Salut Mar"),
    ("Parc Taulí Hospital Universitari", "www.tauli.cat", "09", "Sabadell"),
    ("Hospital General Universitario de Albacete", "www.chospab.es", "08", ""),
    ("Instituto Nacional de Gestión Sanitaria", "ingesa.sanidad.gob.es", None, "INGESA; sanidad de Ceuta; sanidad de Melilla"),
]:
    pon("hos-" + slug(nombre), nombre, "sanidad", web, C[c] if c else "Estado", alias=alias)

# ── Diputaciones, cabildos y consejos insulares ───────────────────────────
for nombre, web, c in [
    ("Diputación de Albacete", "www.dipualba.es", "08"), ("Diputación de Alicante", "www.diputacionalicante.es", "10"),
    ("Diputación de Almería", "www.dipalme.org", "01"), ("Diputación de Ávila", "www.diputacionavila.es", "07"),
    ("Diputación de Badajoz", "www.dip-badajoz.es", "11"), ("Diputación de Barcelona", "www.diba.cat", "09"),
    ("Diputación de Burgos", "www.burgos.es", "07"), ("Diputación de Cáceres", "www.dip-caceres.es", "11"),
    ("Diputación de Cádiz", "www.dipucadiz.es", "01"), ("Diputación de Castellón", "www.dipcas.es", "10"),
    ("Diputación de Ciudad Real", "www.dipucr.es", "08"), ("Diputación de Córdoba", "www.dipucordoba.es", "01"),
    ("Diputación de A Coruña", "www.dacoruna.gal", "12"), ("Diputación de Cuenca", "www.dipucuenca.es", "08"),
    ("Diputación de Girona", "www.ddgi.cat", "09"), ("Diputación de Granada", "www.dipgra.es", "01"),
    ("Diputación de Guadalajara", "www.dguadalajara.es", "08"), ("Diputación de Huelva", "www.diphuelva.es", "01"),
    ("Diputación de Huesca", "www.dphuesca.es", "02"), ("Diputación de Jaén", "www.dipujaen.es", "01"),
    ("Diputación de León", "www.dipuleon.es", "07"), ("Diputación de Lleida", "www.diputaciolleida.cat", "09"),
    ("Diputación de Lugo", "www.deputacionlugo.gal", "12"), ("Diputación de Málaga", "www.malaga.es", "01"),
    ("Diputación de Ourense", "www.depourense.gal", "12"), ("Diputación de Palencia", "www.diputaciondepalencia.es", "07"),
    ("Diputación de Pontevedra", "www.depo.gal", "12"), ("Diputación de Salamanca", "www.lasalina.es", "07"),
    ("Diputación de Segovia", "www.dipsegovia.es", "07"), ("Diputación de Sevilla", "www.dipusevilla.es", "01"),
    ("Diputación de Soria", "www.dipsoria.es", "07"), ("Diputación de Tarragona", "www.dipta.cat", "09"),
    ("Diputación de Teruel", "www.dpteruel.es", "02"), ("Diputación de Toledo", "www.diputoledo.es", "08"),
    ("Diputación de Valencia", "www.dival.es", "10"), ("Diputación de Valladolid", "www.diputaciondevalladolid.es", "07"),
    ("Diputación de Zamora", "www.diputaciondezamora.es", "07"), ("Diputación de Zaragoza", "www.dpz.es", "02"),
    ("Diputación Foral de Álava", "web.araba.eus", "16"), ("Diputación Foral de Gipuzkoa", "www.gipuzkoa.eus", "16"),
    ("Diputación Foral de Bizkaia", "www.bizkaia.eus", "16"),
    ("Consell Insular d'Eivissa", "www.conselldeivissa.es", "04"), ("Consell de Mallorca", "www.conselldemallorca.cat", "04"),
    ("Consell Insular de Menorca", "www.cime.es", "04"), ("Consell Insular de Formentera", "www.consellinsulardeformentera.cat", "04"),
    ("Cabildo de Fuerteventura", "www.cabildofuer.es", "05"), ("Cabildo de Gran Canaria", "cabildo.grancanaria.com", "05"),
    ("Cabildo de Lanzarote", "www.cabildodelanzarote.com", "05"), ("Cabildo de La Gomera", "www.lagomera.es", "05"),
    ("Cabildo de El Hierro", "www.elhierro.es", "05"), ("Cabildo de La Palma", "www.cabildodelapalma.es", "05"),
    ("Cabildo de Tenerife", "www.tenerife.es", "05"),
]:
    pon("dip-" + slug(nombre), nombre, "diputacion", web, C[c])

# ── Universidades públicas ────────────────────────────────────────────────
CAMBIOS = {"Universidad de Valladolid": "www.uva.es", "Universidad de Zaragoza": "www.unizar.es",
           "Universitat de Girona": "www.udg.edu", "Universidad Internacional de Andalucía": "www.unia.es",
           "Universidad de Barcelona": "www.ub.edu", "Universidad de Santiago de Compostela": "www.usc.gal",
           "Universidad del País Vasco/Euskal Herriko Unibertsitatea": "www.ehu.eus",
           "Universidad Autónoma de Barcelona": "www.uab.cat", "Universidad Politécnica de Catalunya": "www.upc.edu",
           "Universidad de A Coruña": "www.udc.es", "Universidad de Vigo": "www.uvigo.gal", "Universidad de Lleida": "www.udl.cat"}
for r in csv.DictReader(universidades_csv.open(encoding="utf8")):
    if r["type"] != "publica":
        continue
    web = CAMBIOS.get(r["name"]) or urlsplit(r["website"]).hostname
    com = "Estado" if r["oversight"] != "autonomica" else C.get(r["ccaa_code"], "")
    pon("uni-" + r["university_code"], r["name"], "universidad", web, com, alias="UB" if web == "www.ub.edu" else r["acronym"], fuente="RUCT")

# ── Ayuntamientos ─────────────────────────────────────────────────────────
webs = json.loads(webs_json.read_text(encoding="utf8"))
MANO = {"50297": "www.zaragoza.es", "52001": "www.melilla.es", "51001": "www.ceuta.es", "49275": "www.zamora.es",
        "42173": "www.soria.es"}
AJENOS_PUBLICOS = {f["web"].removeprefix("www.") for f in filas} | {"jccm.es"}
hosts = collections.Counter(h for v in webs.values() for h in {urlsplit(u).hostname for u in v})


def elige(urls):
    buenas = [u for u in urls if urlsplit(u).hostname and not AJENAS.search(urlsplit(u).hostname)]
    buenas.sort(key=lambda u: (not u.startswith("https"), not re.search(r"\.(es|cat|gal|eus|org)$", urlsplit(u).hostname), len(u)))
    if not buenas:
        return ""
    p = urlsplit(buenas[0])
    if p.hostname.removeprefix("www.") in AJENOS_PUBLICOS:
        return ""  # una página dentro de la web de otro organismo: su contacto sería el del otro
    host = p.hostname.encode("idna").decode("ascii")
    if not re.search(r"\.[a-z][a-z0-9-]+$", host):
        return ""
    compartido = "sedelectronica" not in host and (
        hosts[p.hostname] > 1 or re.search(r"(dip|cuadrilla|ddgi|aragon|navarra)", host)) and p.path.strip("/")
    return host + (p.path.rstrip("/") if compartido else "")


sin_web = 0
for r in csv.DictReader(municipios_csv.open(encoding="utf8")):
    web = elige(webs.get(r["ine"], [])) or MANO.get(r["ine"], "")
    if not web:
        sin_web += 1
        continue
    nombres = {r["official"], r["display"], *(r[f"name_{l}"] for l in ("es", "ca", "gl", "eu"))} - {""}
    principal = r["name_es"] or r["display"]
    titulo = f"Ciudad Autónoma de {principal}" if r["ine"] in ("51001", "52001") else f"Ayuntamiento de {principal}"
    pon("ayto-" + r["ine"], titulo, "ayuntamiento", web, C.get(r["autonomia"], ""), r["population"],
        "; ".join(sorted(nombres - {principal})), "INE y Wikidata")

# Si dos pueblos comparten web, se la queda el que lleva su nombre en el dominio.
repetidas = {w for w, n in collections.Counter(f["web"] for f in filas).items() if n > 1}
filas = [f for f in filas if f["web"] not in repetidas or slug(f["nombre"]).split("-de-")[-1].replace("-", "") in f["web"]]

vistos = collections.Counter(f["id"] for f in filas)
assert not [k for k, n in vistos.items() if n > 1], [k for k, n in vistos.items() if n > 1]
with SALIDA.open("w", encoding="utf8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(filas[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(filas)
print(collections.Counter(f["tipo"] for f in filas), "total", len(filas), "municipios sin web", sin_web)
