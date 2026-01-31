import socket
import requests
import re
import time
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

# ==========================================================
# 1. DICCIONARIOS ORIGINALES 
# ==========================================================
CALLES_POR_ESTADIO = {
    "Mestalla": ['DOCTOR MOLINER', 'CLARIANO', 'ALBEREDA', 'DOCTOR RODRÍGUEZ FORNOS', 'ARTS GRÀFIQUES', 'CAMPOAMOR', 'V-21', 'EDUARD BOSCÀ', 'TARONGERS', 'IECLA', 'BLASCO IBÁÑEZ', 'JUST VILAR', 'XILE', 'CEDRE', 'SANTS JUST I PASTORS', 'DOCTOR JOAN REGLÀ', 'MENÉNDEZ Y PELAYO', 'MISSER MASCÓ', "ARAGÓ", 'DOCTOR MANUEL CANDELA', 'ARMANDO PALACIO VALDÉS', 'EXPLORADOR ANDRÉS', 'AMADEU DE SAVOIA', 'CATALUNYA', 'BATXILLER', 'PRIMAT REIG', 'SUÈCIA', 'ERNEST FERRER'],
    "Roig Arena": ['ESCULTOR JOSEP CAPUZ', 'PERIS I VALERO', 'ÁNGEL VILLENA', 'GERMANS MARISTES', 'SAPADORS', 'V-31', 'AUSIÀS MARCH', 'ANTONIO FERRANDIS (ACTOR)', 'ILLA FORMENTERA', 'RICARDO MICÓ', 'AMAT GRANELL MESADO (MILITAR)', "FONT D'EN CORTS", 'GASPAR AGUILAR', 'PLATA', 'V-30'],
    "Ciutat de Valencia": ['JOAN XXIII', 'ARQUITECTE RODRÍGUEZ', 'GAYANO LLUCH', 'ALFAUIR', 'GERMANS MACHADO', 'SANTIAGO RUSIÑOL', 'DOLORES MARQUÉS', 'DOCTOR PESET ALEIXANDRE', 'VALLADOLID', 'SANTA GENOVEVA TORRES', 'EP CONSTITUCIÓN 169', 'SANT JOAN DE LA PENYA', 'SANT VICENT DE PAÜL', 'ALMASSORA', 'EMILI BARÓ', 'DUC DE MANDAS', 'COMTE DE LUMIARES'],
}

DICCIONARIO_AFECTACION = {
    5: ["CORTE DE CALLE", "100% CALZADA", "CORTE TOTAL", "CORTE TRÁFICO", "CORTADA"],
    4: ["CARRIL", "CALZADA", "SENTIDO", "ESTRECHAMIENTO", "DISTRIBUCIÓN", "1/2 CALZADA"],
    3: ["OCUPACIÓN PARCIAL", "ZANJA", "CARRIL BICI"],
    2: ["ESTACIONAMIENTO", "ACERA", "PEATONAL", "ML.", "ORA", "RESERVA"]
}

# ==========================================================
# 2. FUNCIONES DE APOYO
# ==========================================================

def extraer_hora_texto(hora_u):     #Se utilizará en modulo_api_vlc() y en el reporte final
    # 1. 'split' corta el string por los dos puntos (:) creando una lista: ["19", "30"]
    # 2. 'map(int, ...)' recorre esa lista y convierte cada texto en un número entero
    # 3. 'h, m' guarda el primer número en la hora y el segundo en el minuto
    h, m = map(int, hora_u.split(':'))

    # Devuelve los dos valores ya procesados para que el servidor pueda operar con ellos
    return h, m

def normalizar_fecha(texto):   # Se usa en modulo_api_vlc(), obtener_meteo_dinamica() y el inicio del motor
    # 1. Pasamos el texto a minúsculas para que no importe si el usuario escribe "Enero" o "eNeRo".
    t = str(texto).lower()
    
    # 2. Diccionario traductor: Asigna el número de mes que entienden las APIs y Python a cada nombre.
    meses = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
    
    # 3. 're.search' busca el primer número (de 1 o 2 cifras) en el texto para extraer el día.
    match = re.search(r'(\d{1,2})', t)
    dia = int(match.group(1)) if match else 1 # Si no encuentra número, pone el día 1 por defecto.
    
    # 4. 'next' busca cuál de las llaves del diccionario (nombres de meses) está dentro del texto del usuario.
    mes = next((v for k, v in meses.items() if k in t), 1) # Si no encuentra el mes, pone enero (1) por defecto.
    
    # Devuelve día y mes como números (ej: "8 febrero" -> 8, 2) para poder crear objetos de fecha.
    return dia, mes

def limpiar_tokens(texto): # Se usa en buscar_en_callejero_fuzzy() y en las comparaciones del motor
    # 1. Convierte el objeto a texto (por seguridad) y lo pasa a minúsculas para estandarizar.
    t = str(texto).lower()
    
    # 2. Reemplaza manualmente vocales con tildes o diéresis por vocales limpias para evitar fallos de coincidencia.
    t = re.sub(r'[áäâà]', 'a', t); t = re.sub(r'[éëêè]', 'e', t); t = re.sub(r'[íïîì]', 'i', t); t = re.sub(r'[óöôò]', 'o', t); t = re.sub(r'[úüûù]', 'u', t)
    
    # 3. Lista de "palabras basura" o conectores que no aportan significado real al nombre de una calle.
    basura = ["avda", "av", "avenida", "avinguda", "calle", "carrer", "c", "cl", "pza", "plaza", "de", "la", "el", "los", "las", "del", "dels", "l", "els", "les"]
    
    # 4. Rompe el texto en palabras individuales eliminando cualquier carácter que no sea letra o número.
    palabras = re.split(r'[^a-z0-9]+', t)
    
    # 5. Filtra: elimina las palabras de la lista 'basura' y quita conectores cortos (menos de 3 letras) a menos que sean números.
    return [p for p in palabras if p not in basura and (len(p) > 2 or p.isdigit())]

def verificar_riesgo_horario(h_u, m_u, h_evento): # Se utiliza en el motor (atd_engine_para_socket) para validar el impacto de los eventos
    # 1. Definimos el formato estándar de hora (Horas:Minutos).
    fmt = "%H:%M"
    
    # 2. Creamos el objeto de tiempo del usuario directamente con los números.
    u_t = datetime.now().replace(hour=h_u, minute=m_u).time()
    
    # 3. Procesamos la hora del evento del scraper.
    e_dt = datetime.strptime(h_evento, fmt)
    
    # 3. Calculamos el margen de riesgo: desde 2 horas antes hasta 2 horas después del evento.
    i_t, f_t = (e_dt - timedelta(hours=2)).time(), (e_dt + timedelta(hours=2)).time()
    
    # 4. Lógica de comparación: devuelve True si la hora del usuario cae dentro del rango de 4 horas.
    # (Incluye una validación especial por si el rango cruza la medianoche).
    return i_t <= u_t <= f_t if i_t < f_t else u_t >= i_t or u_t <= f_t

def formatear_fecha_api(iso_str): # Se utiliza en el reporte final para mostrar la vigencia de las obras
    # 1. El bloque 'try' intenta recortar y reordenar el texto si tiene el formato esperado.
    try: 
        # Extrae: [8:10] (Día), [5:7] (Mes), [:4] (Año) y [11:16] (Hora:Minuto)
        # Convierte "2026-01-31T18:30:00" en "31/01/2026 18:30"
        return f"{iso_str[8:10]}/{iso_str[5:7]}/{iso_str[:4]} {iso_str[11:16]}"
    
    # 2. Si el texto no tiene suficientes caracteres o falla el recorte, devuelve el texto original sin romperse.
    except: 
        return iso_str

# ==========================================================
# 3. SCRAPPERS Y API
# ==========================================================

def modulo_api_vlc(dia_u, mes_u, h_u, m_u): # Se llama desde el motor central para obtener las obras e incidencias reales
    
    # Crea un objeto 'datetime' oficial de Python con la fecha y hora de la consulta (ej: 2026-02-04 15:30:00)
    punto_consulta = datetime(2026, mes_u, dia_u, h_u, m_u)
    
    # Guarda la dirección web (punto de acceso) del portal OpenData de Valencia donde viven los datos de obras
    url = "https://valencia.opendatasoft.com/api/explore/v2.1/catalog/datasets/ocupacio-via-publica-ocupacion-via-publica/records"
    
    # Inicializa un diccionario vacío para guardar las obras encontradas y las variables para leer la API por "páginas"
    dict_agregado = {}; offset, total = 0, 1
    
    # Inicia un bucle que se repetirá mientras no hayamos leído todos los registros que nos dice la API que existen
    while offset < total: 
        try:
            # Lanza la petición a internet pidiendo 100 resultados empezando desde la posición del 'offset' actual
            r = requests.get(f"{url}?limit=100&offset={offset}", timeout=10).json()
            
            # Actualiza el número total de obras que hay en la base de datos hoy (la primera vez cambia de 1 a 562, por ejemplo)
            total = r.get('total_count', 0) 
            
            # Recorre uno por uno los resultados (las obras) que han llegado en esta "página" de 100
            for item in r.get('results', []):
                
                # Saca el nombre de la calle, lo pone en mayúsculas y quita espacios vacíos a los lados
                calle = item.get('desc_calle', "").upper().strip()
                
                # Extrae las fechas de inicio y fin de la obra que vienen de la API
                ini, fin = item.get('fecha_inicio'), item.get('fecha_fin')
                
                # Verifica que existan fechas y nombre de calle antes de seguir procesando esa obra
                if ini and fin and calle:
                    
                    # Convierte el texto de la fecha de la API (ISO 8601) en un objeto de tiempo real de Python
                    f_ini, f_fin = datetime.strptime(ini[:19], "%Y-%m-%dT%H:%M:%S"), datetime.strptime(fin[:19], "%Y-%m-%dT%H:%M:%S")
                    
                    # FILTRO CRÍTICO: Comprueba si el momento que pidió el usuario está entre el inicio y el fin de la obra
                    if f_ini <= punto_consulta <= f_fin:
                        
                        # Si es la primera vez que vemos esta calle con obras hoy, creamos su ficha en el diccionario
                        if calle not in dict_agregado:
                            dict_agregado[calle] = {
                                'desc_calle': calle, 
                                'tipo_incidencia': {item.get('tipo_incidencia')}, # Usamos llaves {} para crear un 'set' (sin repetidos)
                                'tipo_afectacion': {item.get('tipo_afectacion')}, 
                                'fecha_inicio': ini, 
                                'fecha_fin': fin
                            }
                        # Si la calle ya estaba, simplemente añadimos el nuevo problema a su ficha (evitando duplicados gracias al 'set')
                        else:
                            dict_agregado[calle]['tipo_incidencia'].add(item.get('tipo_incidencia'))
                            dict_agregado[calle]['tipo_afectacion'].add(item.get('tipo_afectacion'))
            
            # Suma 100 al contador para que en la siguiente vuelta el servidor pida los siguientes 100 resultados
            offset += 100
            
        # Si falla la conexión o la API da error, sale del bucle para no bloquear el programa y devuelve lo que tenga
        except: break 

    # Una vez recogidas todas las obras del día, toca ponerlas "bonitas" para el reporte
    for c in dict_agregado:
        
        # Junta todas las incidencias de una calle en un solo texto separado por el símbolo '+'
        dict_agregado[c]['tipo_incidencia'] = " + ".join(filter(None, dict_agregado[c]['tipo_incidencia']))
        
        # Crea una lista con las afectaciones (carriles cortados, aceras, etc.) ordenadas de más larga a más corta
        afect_lista = sorted(list(filter(None, dict_agregado[c]['tipo_afectacion'])), key=len, reverse=True)
        
        # Prepara una lista limpia para eliminar descripciones que se pisan entre sí
        limpias = []
        for a in afect_lista:
            # Si el texto de la afectación (ej: "Corte") ya está incluido en otro (ej: "Corte Total"), no lo repetimos
            if not any(a in x for x in limpias if a != x): 
                limpias.append(a)
        
        # Une las afectaciones finales en un texto elegante separado por barras verticales '|'
        dict_agregado[c]['tipo_afectacion'] = " | ".join(limpias)
    
    # Convierte el diccionario interno de trabajo en una lista final de resultados listos para el motor
    return list(dict_agregado.values())

def scrapper_roig_arena(): # Se utiliza dentro de 'obtener_eventos_roig_arena_unificados'
    # 1. Configura el navegador para que trabaje en modo 'headless' (invisible), sin abrir ventanas en el escritorio.
    opts = Options(); opts.add_argument('--headless')
    
    # 2. Arranca el motor de Chrome automáticamente instalando el driver necesario si no está.
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=opts)
    eventos = []
    
    try:
        # 3. Navega a la web de eventos y espera 2 segundos para que el contenido de la página cargue bien.
        driver.get("https://roigarena.com/es/eventos"); time.sleep(2)
        
        # 4. Convierte el código visual de la web en una 'sopa' de texto que Python puede analizar.
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        
        # 5. Busca todos los artículos que tengan la clase 'm-event-card' (cada cuadrito de evento).
        for card in soup.find_all('article', class_='m-event-card'):
            # Extrae el título del evento (ej: "Concierto de Estopa").
            tit = card.find('h3').get_text(strip=True) if card.find('h3') else "Evento"
            
            # Extrae el texto de la fecha (ej: "30/01/2026").
            fec = card.find('time').get_text(strip=True)
            
            # Busca un patrón de hora (00:00) dentro de todo el texto de la tarjeta del evento.
            h_m = re.search(r'(\d{2}:\d{2})', card.get_text())
            
            # 6. Guarda la información de cada evento: si no encuentra hora, pone las 21:00 por defecto para cubrirse en salud.
            eventos.append({
                "recinto": "Roig Arena", 
                "evento": tit, 
                "fecha": fec, 
                "hora": h_m.group(0) if h_m else "21:00"
            })
            
    finally: 
        # 7. Pase lo que pase, cierra el navegador para no dejar procesos basura gastando RAM.
        driver.quit()
        
    return eventos

def scrapper_vlc_basket(): # Se integra en 'obtener_eventos_roig_arena_unificados'
    # 1. Configuración del navegador invisible (headless) para no molestar mientras el servidor trabaja.
    opts = Options(); opts.add_argument('--headless')
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=opts)
    partidos = []

    #Diccionario de abreviaturas
    meses_vbc = {"ene": "01", "feb": "02", "mar": "03", "abr": "04", "may": "05", "jun": "06", "jul": "07", "ago": "08", "set": "09", "oct": "10", "nov": "11", "dic": "12"}
    try:
        # 3. Acceso al calendario de partidos como LOCAL ('place=home'). Espera 3 segundos por la carga dinámica.
        url = "https://www.valenciabasket.com/ca/calendario?teamId=&competitionId=&place=home"
        driver.get(url); time.sleep(3)
        
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        
        # 4. Limitamos a los primeros 8 partidos (cards) para no saturar el servidor y centrarnos en lo próximo.
        cards = soup.find_all(class_='card-game')[:8]
        
        for card in cards:
            # 5. Extracción de los nombres de los equipos (Local vs Visitante).
            team_l = card.find(class_='card-game__teams__name--left').get_text(strip=True) if card.find(class_='card-game__teams__name--left') else ""
            team_r = card.find(class_='card-game__teams__name--right').get_text(strip=True) if card.find(class_='card-game__teams__name--right') else ""
            
            # 6. Captura de la fecha bruta (ej: "12 set"). La pasamos a minúsculas para comparar con nuestro diccionario.
            dia_raw = card.find(class_='card-game__teams__day').get_text(strip=True).lower() if card.find(class_='card-game__teams__day') else ""
            
            fecha_limpia = "01/01/26" # Fecha por defecto por si falla el procesamiento.
            
            try:
                # 7. Busca un número (día) y tres letras (mes). 
                # Ej: "12 set" -> group(1) es "12", group(2) es "set".
                match = re.search(r'(\d{1,2})\s+([a-z]{3})', dia_raw)
                if match:
                    # Formatea a DD/MM/26 asegurando que el día tenga 2 dígitos (:02d).
                    fecha_limpia = f"{int(match.group(1)):02d}/{meses_vbc.get(match.group(2), '01')}/26"
            except: 
                pass
            
            # 8. Captura de la hora. Si no está publicada aún, asignamos las 21:00 (hora típica de Euroliga/ACB).
            hora = card.find(class_='card-game__teams__time').get_text(strip=True) if card.find(class_='card-game__teams__time') else "21:00"
            
            # 9. Solo guardamos si ambos equipos estan identificados.
            if team_l and team_r:
                partidos.append({
                    "recinto": "Roig Arena", 
                    "evento": f"{team_l} vs {team_r}", 
                    "fecha": fecha_limpia, 
                    "hora": hora
                })
                
    finally: 
        # 10. Liberación de recursos
        driver.quit()
        
    return partidos

def obtener_eventos_roig_arena_unificados(): # Se llama desde el motor central (atd_engine_para_socket)
    # 1. Ejecuta los dos scrapers: el de eventos generales (conciertos) y el específico de basket.
    eventos_web = scrapper_roig_arena()
    partidos_vbc = scrapper_vlc_basket()
    
    # 2. Prepara una lista vacía para el resultado final y un 'set' (conjunto) para rastrear lo que ya hemos visto.
    unificados = []
    vistos = set()
    
    # 3. Une ambas listas y empieza a recorrerlas una a una.
    for ev in (eventos_web + partidos_vbc):
        
        # 4. Crea un "DNI" único para cada evento combinando su fecha y hora.
        # Ej: "30/01/2026|20:00"
        identidad = f"{ev['fecha']}|{ev['hora']}"
        
        # 5. Si este "DNI" no está en nuestra lista de 'vistos'...
        if identidad not in vistos:
            unificados.append(ev)  # Lo añadimos a la lista final.
            vistos.add(identidad)  # Lo anotamos en la lista de 'vistos' para que no vuelva a entrar.
            
    # 6. Devuelve la lista limpia, sin duplicados y lista para que el motor la procese.
    return unificados

def scrapper_futbol(): # Se llama desde el motor central (atd_engine_para_socket)
    # 1. Configuración de Chrome en modo invisible (headless) para que el servidor no abra ventanas.
    opts = Options(); opts.add_argument('--headless')
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=opts)
    eventos = []

    # 2. DICCIONARIO DE FUENTES.
    fuentes = {
        "Mestalla": ["https://noticiasvalenciacf.es/calendario-valencia", "Valencia"],
        "Ciutat de València": ["https://levantenoticias.es/calendario-levante", "Levante"]
    }
    
    try:
        # 3. Iniciamos el bucle para visitar cada una de las webs de calendario.
        for est, info_fuente in fuentes.items():
            url = info_fuente[0]
            nombre_equipo = info_fuente[1]
            
            driver.get(url); time.sleep(2) # Acceso y espera de cortesía para carga de datos.
            soup = BeautifulSoup(driver.page_source, 'html.parser')
            
            # 4. Buscamos las filas de la tabla de partidos.
            for fila in soup.find_all('tr', class_='cursor-pointer'):
                cols = fila.find_all('td')
                
                # 5. Si la fila tiene al menos 3 columnas (Local, Info/Resultado, Visitante)...
                if len(cols) >= 3:
                    local = cols[0].get_text(strip=True)
                    visitante = cols[2].get_text(strip=True)
                    
                    # --- 6.
                    # Solo nos interesa el partido si nuestro equipo juega como LOCAL.
                    if nombre_equipo.lower() in local.lower():
                        # Extraemos el texto de la columna central (EJ: domingo 1 de febrero 18:00).
                        info = cols[1].get_text(separator=' ', strip=True).lower()
                        
                        # 7. Buscamos el patrón de hora (ej: 18:00).
                        h_m = re.search(r'(\d{2}:\d{2})', info)
                        
                        # 8. Añadimos el partido a la lista de eventos detectados.
                        eventos.append({
                            "recinto": est, 
                            "evento": f"{local.title()} vs {visitante.title()}", 
                            "fecha": info, 
                            "hora": h_m.group(0) # Extrae el texto de la hora encontrada.
                        })
                        
    finally: 
        # 9. Cerramos el navegador Selenium para liberar la memoria RAM del servidor.
        driver.quit()
        
    return eventos

def buscar_en_callejero_fuzzy(calle_u): # Se usa en el bucle de identificación de calle del servidor
    # 1. Limpia el nombre que puso el usuario (quita "calle", tildes, etc.) y lo rompe en palabras clave.
    tokens = limpiar_tokens(calle_u)
    
    # 2. Si después de limpiar no queda nada (ej: el usuario solo escribió "de la"), cancela la búsqueda.
    if not tokens: return []
    
    # 3. Une las palabras clave con '%20' (el código que entiende internet para los espacios en blanco).
    query = "%20".join(tokens)
    
    # 4. Construye la URL de la API de Valencia. 
    url = f"https://valencia.opendatasoft.com/api/explore/v2.1/catalog/datasets/llistat-dels-carrers/records?where=search(nomoficial%2C%20%22{query}%22)%20OR%20search(traducnooficial%2C%20%22{query}%22)&limit=15"
    
    try:
        # 5. Lanza la petición a la API con un tiempo de espera de 10 segundos para evitar bloqueos.
        r = requests.get(url, timeout=10).json()
        
        # 6.
        lista_calles_final = []
        resultados_api = r.get('results', []) # Extraemos la carpeta de resultados
        
        for reg in resultados_api:
            # Sacamos los datos individuales de cada registro
            nom_vlc = reg.get('nomoficial')
            nom_cas = reg.get('traducnooficial')
            
            # Construimos el diccionario con nuestro formato
            datos_calle = {
                "nombre": nom_vlc,
                "display": f"{nom_vlc} ({nom_cas})"
            }
            
            # Lo guardamos en nuestra lista
            lista_calles_final.append(datos_calle)
            
        return lista_calles_final # Devolvemos la lista ya procesada

    # 7. Si internet falla o la API está caída, devuelve una lista vacía para no romper el programa.
    except: 
        return []

def calcular_nivel_incidencia(texto_afectacion): # Se usa en modulo_api_vlc() para clasificar las obras
    # 1. Si la API no envía ninguna descripción de afectación, 
    # asumimos que el tráfico está FLUIDO (Nivel 1).
    if not texto_afectacion: return 1
    
    # 2. Si no, Pasamos todo el texto a MAYÚSCULAS. 
    # Así, si la API pone "corte" o "Corte", nuestro buscador lo encontrará igual.
    t = texto_afectacion.upper()
    
    # 3. Recorremos el 'DICCIONARIO_AFECTACION' que definimos al principio.
    # 'lvl' es el número (5, 4, 3, 2) y 'keywords' es la lista de palabras prohibidas.
    for lvl, keywords in DICCIONARIO_AFECTACION.items():
        
        # 4. Si CUALQUIERA (any) de las palabras clave 
        # está dentro del texto de la obra, devolvemos ese nivel inmediatamente.
        if any(kw in t for kw in keywords): 
            return lvl
    
    # 5. Si hay una obra pero no contiene ninguna palabra "grave" (como CORTE o CARRIL),
    # le asignamos el Nivel 2 (Normal) por precaución.
    return 2

def obtener_meteo_dinamica(dia, mes, h, m): # Se usa en el motor central para ajustar el nivel de tráfico

    api_key = ""  #Mi clave la tienes en el envio de la tarea
    url = f"http://api.openweathermap.org/data/2.5/forecast?q=Valencia,ES&appid={api_key}&units=metric&lang=es"
    
    try:
        r = requests.get(url, timeout=10).json()
        
        # 3. Convertimos la fecha y hora que pidió el usuario en un 'timestamp'.
        target = datetime(2026, mes, dia, h, m).timestamp()
        
        # 4. La API gratuita da el clima en bloques de 3 horas.
        # Esta línea recorre toda la lista y elige el bloque cuya hora sea la más cercana a la del usuario.
        match = min(r['list'], key=lambda x: abs(x['dt'] - target))
        
        # 4. Extraemos datos básicos
        w_id = match['weather'][0]['id']
    
        # Lluvia/Tormenta
        if 200 <= w_id <= 531:
            icono = "🌧️"
        # Nieve
        elif 600 <= w_id <= 622:
            icono = "❄️"
        # Nubes (ID 801 a 804 son nubes, 800 es despejado)
        elif 801 <= w_id <= 804:
            icono = "☁️"
        else:
            icono = "☀️"

        # 5.  Retorno de datos para el motor central
        return {
            "temp": match["main"]["temp"],
            "desc": match['weather'][0]['description'].capitalize(),
            "lluvia": 200 <= w_id <= 531, 
            "icono": icono
        }
        
    except Exception as e:
        print(f"⚠️ Error en Meteo: {e}")
        return None

# ==========================================================
# 4. FUNCIÓN MAESTRA
# ==========================================================
def atd_engine_para_socket(fecha_u, hora_u, calle_u):

    #  Creamos una lista vacía que funcionará como el "contenedor" de nuestro informe.
    # En lugar de enviar mensajes sueltos, acumulamos todo aquí para enviarlo de golpe al final.
    reporte = []
    
    #  DEFINICIÓN DE 'LOG': Esta es una micro-función de ayuda. 
    # Cada vez que llamamos a log("texto"), convertimos ese texto en string por seguridad 
    # y lo metemos en la lista 'reporte'. Nos ahorra escribir 'reporte.append' 50 veces.
    def log(t): reporte.append(str(t))
    
    #  EL BANNER VISUAL: Generamos la cabecera estética del reporte. 
    log("\n" + "█"*65 + "\n🤖 REPORTE GENERADO POR EL SERVIDOR CENTRAL\n" + "█"*65)
    
    #  NORMALIZACIÓN DE ENTRADA:
    # Tomamos los datos brutos que envió el cliente (ej: "8 febrero" y "19:30") 
    # y los pasamos por nuestras funciones de apoyo para obtener variables numéricas limpias.
    dia, mes = normalizar_fecha(fecha_u)    # Convierte "febrero" en 2
    h, m = extraer_hora_texto(hora_u)       # Convierte "19:30" en h=19, m=30

    # CONSULTA METEOROLÓGICA ---
    # El resultado (temp, lluvia, icono, etc.) se guarda en 'meteo' para usarlo al final.
    meteo = obtener_meteo_dinamica(dia, mes, h, m)
    
    # PREPARACIÓN DE LA CALLE ---
    # Convertimos el nombre de la calle confirmada en tokens (ej: "BALEARES" -> ["baleares"]).
    # Esto nos permite comparar nombres sin que nos molesten las mayúsculas o las tildes.
    tokens_sel = limpiar_tokens(calle_u)
    
    # BÚSQUEDA DE OBRAS REALES ---
    # Traemos la lista de todas las calles con obras activas en Valencia para ese día/hora.
    obras_hoy = modulo_api_vlc(dia, mes, h, m)

    # Ahora buscamos si la calle esta en obras o con incidencias
    # 1. Inicializamos la variable como None (por si no encontramos ninguna obra)
    incidente_real = None
    
    # 2. Empezamos a revisar la lista de obras que nos ha dado la API una por una
    for obra in obras_hoy:
        
        # 3. Limpiamos el nombre de la calle que viene en la ficha de la obra actual
        # Ejemplo: "CALLE DOCTOR MANUEL CANDELA" -> ["doctor", "manuel", "candela"]
        tokens_obra = limpiar_tokens(obra['desc_calle'])
        
        # 4. Comprobamos si TODOS los tokens que eligió el usuario están en esta calle
        # Ejemplo: si el usuario eligió "Manuel Candela", buscamos ["manuel", "candela"]
        coinciden_todos = True
        for t in tokens_sel:
            if t not in tokens_obra:
                coinciden_todos = False
                break # Si falta una palabra, ya no nos sirve esta obra
        
        # 5. Si hemos encontrado una calle donde coinciden todas las palabras...
        if coinciden_todos:
            incidente_real = obra # Guardamos la ficha completa de la obra
            break # ¡DETENERSE! Ya tenemos lo que buscábamos, no hace falta mirar más obras
    
    # --VERIFICACIÓN DE ZONA DE ESTADIO ---
    # Comprobamos si la calle pertenece al entorno de Mestalla, Roig Arena o Ciutat de València.
    # Recorremos tu diccionario 'CALLES_POR_ESTADIO' buscando coincidencias de tokens.

    # 1. Inicializamos la zona como None (por defecto, la calle no está cerca de ningún estadio)
    zona_estadio = None
    
    # 2. PRIMER NIVEL: Recorremos el diccionario de estadios (Mestalla, Roig Arena, etc.)
    # 'estadio' es el nombre (la llave) y 'lista_calles' es la lista de calles de ese estadio (el valor)
    for estadio, lista_calles in CALLES_POR_ESTADIO.items():
        
        # 3. SEGUNDO NIVEL: Para cada estadio, revisamos sus calles una por una
        for calle_del_estadio in lista_calles:
            
            # Limpiamos los tokens de la calle que tenemos en nuestra base de datos
            tokens_calle_estadio = limpiar_tokens(calle_del_estadio)
            
            # 4. TERCER NIVEL: Comprobamos si la calle que busca el usuario encaja aquí
            # Verificamos que TODOS los tokens del usuario estén en esta calle del estadio
            coincide_esta_calle = True
            for t in tokens_sel:
                if t not in tokens_calle_estadio:
                    coincide_esta_calle = False
                    break
            
            # 5. Si hemos encontrado una coincidencia en este estadio...
            if coincide_esta_calle:
                zona_estadio = estadio # Guardamos el nombre del estadio (ej: "Mestalla")
                break # Salimos del bucle de calles de este estadio
                
        # 6. Si ya encontramos el estadio, salimos también del bucle principal
        if zona_estadio:
            break
    
    # -- INICIALIZACIÓN DE VARIABLES DE ESTADO ---
    lvl = 1                      # Por defecto, el tráfico es Nivel 1 (Fluido)
    match_ev = None              # Aquí guardaremos el evento (partido/concierto) si coincide el día
    colapso_total_activo = False # Bandera crítica por si se junta obra + evento masivo
    
        # --- GRAVEDAD INICIAL POR OBRAS ---
    # Si detectamos una obra en la calle, calculamos su nivel base (2 a 5).
    # Por ejemplo, una zanja en la acera pone el nivel en 2, pero un corte total lo pone en 5.
    if incidente_real: 
        lvl = calcular_nivel_incidencia(incidente_real.get('tipo_afectacion'))

    # --- GESTIÓN DE EVENTOS MASIVOS ---
    # Si la calle está en zona de estadio, tenemos que ver si hay "lío" hoy.
    if zona_estadio:
        # Seleccionamos el scraper adecuado según el recinto.
        evs = obtener_eventos_roig_arena_unificados() if zona_estadio == "Roig Arena" else scrapper_futbol()
        
        match_ev = None
        # Lista de soporte para traducir el número de mes que tenemos a las 3 letras que suelen usar las webs.
        abreviaturas = ["", "ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
        
        for ev in evs:
            # Extraemos solo los números de la fecha del evento (ej: "8 de febrero" -> 8  ,  18/01/26 --> [18, 01, 26]).
            numeros = re.findall(r'\d+', ev['fecha'])   #Será una lista
            if numeros:
                dia_evento = int(numeros[0])  #Cogemos el primer elemento de la lista
                
                # 1. Caso numérico (Roig Arena: "12/01/2026")
                # Si hay más de un número, el segundo [1] es el mes.
                match_mes_numerico = False
                if len(numeros) > 1:
                    match_mes_numerico = (int(numeros[1]) == mes)
                
                # 2. Caso texto (Fútbol: "12 de febrero")
                # Usamos el nombre corto ("feb", "mar"...)
                mes_txt_corto = abreviaturas[mes]  #Convertimos el mes normalizado del usuario (ej: 1) en abreviatura 'ene'
                match_mes_texto = mes_txt_corto in ev['fecha'].lower()  #TRUE o FALSE

                # Comparamos: El día tiene que coincidir Y (el mes numérico O el mes en texto)
                if dia_evento == dia and (match_mes_numerico or match_mes_texto):
                    match_ev = ev
                    break
        
        # --- 3. ESCALADA DE NIVEL (OBRA + EVENTO) ---
        # Si hay un evento y la hora del usuario cae en el rango de riesgo (2h antes/después):
        if match_ev and verificar_riesgo_horario(h, m, match_ev['hora']):
            
            # Mestalla sube a Nivel 4 (más capacidad), otros estadios a Nivel 3.
            #Comparamos el lvl de la incidencia, y el del estadio, y nos quedamos con el mayor
            lvl = max(lvl, 4 if zona_estadio == "Mestalla" else 3)
            
            # EL PEOR ESCENARIO: Si hay obra activa Y además hay un evento... ¡COLAPSO TOTAL!
            if incidente_real and lvl >= 3: 
                lvl = 5
                colapso_total_activo = True
        else:
            # Si hay evento pero no es a esa hora, o simplemente estamos en zona de estadio un día normal,
            # subimos a Nivel 2 (Tráfico normal de ciudad) como base.
            lvl = max(lvl, 2)
    
    # --- 4. EL FACTOR CLIMÁTICO ---
    # Si la meteorología dice que va a llover, subimos un peldaño más el nivel de tráfico (máximo 5).
    if meteo and meteo['lluvia']: 
        #Nos quedamos con el lvl+1 a menos que sea lvl 5 y no podamos subirlo de nivel
        lvl = min(lvl + 1, 5)

    # ---  REPORTE FINAL ---
    #------------------------
    # Mapeamos los números (1-5) a textos descriptivos y emojis.
    # Usamos labels[lvl-1] para empezar a contar en 1.
    labels = ["FLUIDO 🟢", "NORMAL 🟡", "DENSO 🟡", "CONGESTIONADO 🟠", "CORTADO 🛑"]
    
    # Imprimimos el nivel de tráfico.
    log("\n" + "█"*65 + f"\n📊 NIVEL {lvl}: {labels[lvl-1]}\n" + "█"*65)
    log(f"📍 TRAMO: {calle_u}")
    
    # ALERTA ROJA: Si se activó la bandera de "obra + evento", lanzamos un aviso especial.
    if colapso_total_activo: 
        log("⚠️  AVISO CRÍTICO: Obra activa en zona de evento masivo. ¡COLAPSO TOTAL!\n" + "-"*65)
    
    # --- CONSTRUCCIÓN DEL MOTIVO ---
    # Creamos una lista de motivos para explicar por qué el tráfico está así.
    motivos = []
    if incidente_real: 
        motivos.append(str(incidente_real.get('tipo_incidencia')).upper())
    if match_ev: 
        motivos.append(f"EVENTO: {match_ev['evento']}")
    
    # Unimos los motivos con un " + ". Si no hay nada, ponemos "SIN INCIDENCIAS".
    log(f"🚧 MOTIVO: {' + '.join(motivos) if motivos else 'SIN INCIDENCIAS'}")
    
    # --- DETALLES TÉCNICOS ---
    if incidente_real:
        # Mostramos qué tipo de obra es y cuánto va a durar.
        log(f"🚦 AFECTACIÓN: {incidente_real.get('tipo_afectacion')}")
        log(f"⏰ VIGENCIA OBRA: {formatear_fecha_api(incidente_real.get('fecha_inicio'))} hasta {formatear_fecha_api(incidente_real.get('fecha_fin'))}")
    
    if match_ev:
        # Calculamos la ventana de afectación del evento (2 horas antes y 2 horas después).
        h_ev, m_ev = extraer_hora_texto(match_ev['hora'])
        # Usamos max(0,...) y min(23,...) para no poner horas imposibles (como -1 o 25).
        log(f"⏰ VIGENCIA EVENTO: {dia:02d}/{mes:02d}/2026 {max(0, h_ev-2):02d}:{m_ev:02d} hasta {min(23, h_ev+2):02d}:{m_ev:02d}")
        log(f"🏟️  ZONA: {match_ev['recinto']} | {match_ev['evento']} ({match_ev['hora']})")
    
    # --- METEOROLOGÍA Y CONSEJO FINAL ---
    # Añadimos la línea del tiempo que configuramos con iconos inteligentes.
    if meteo: 
        log(f"{meteo['icono']} METEO: {meteo['desc']} | {meteo['temp']}°C")
    
    # LA RECOMENDACIÓN: Si el nivel es 4 o 5, el sistema pide directamente no usar el coche.
    log("-" * 40 + "\n💡 RECOMENDACIÓN: " + ("EVITA EL COCHE" if lvl >= 4 else "Conducción normal."))
    log("█"*65 + "\n")
    
    # CIERRE: Unimos todas las líneas del reporte en un solo texto gigante.
    return "\n".join(reporte)



# ==========================================================
# 5. INFRAESTRUCTURA DEL SERVIDOR TCP
# ==========================================================
# --- DENTRO DE iniciar_servidor() ---

def iniciar_servidor():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Esta opción permite reutilizar el puerto de inmediato si el servidor se reinicia.
    # Sin esto, tendríamos que esperar 1-2 minutos para volver a encenderlo si falla o lo cerramos.
    # Evita el error "Address already in use" durante la fase de desarrollo y pruebas.
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(('0.0.0.0', 6000))
    server.listen(5)
    
    print("\n" + "🛰️ " * 15)
    print("  SERVIDOR ATD VALENCIA ONLINE  ")
    print("  MONITOR DE ACTIVIDAD ACTIVO   ")
    print("🛰️ " * 15 + "\n")

    while True:
        cliente, addr = server.accept()
        print(f"--- [NUEVA CONEXIÓN] Cliente desde {addr} ---")
        
        try:
            # 1. Enviar Banner de Bienvenida
            bienvenida = (
                "====================================================\n"
                "     BIENVENIDO AL SISTEMA CENTRAL ATD VALENCIA \n"
                "====================================================\n"
                "Este servidor predice el estado del tráfico cruzando:\n"
                "✅ Obras en tiempo real (Ayuntamiento Valencia)\n"
                "✅ Eventos en Mestalla, Roig Arena y Ciutat de València\n"
                "✅ Predicción meteorológica (OpenWeather)\n\n"
                "====================================================\n"
                "Instrucciones de uso:\n"
                "1. Introduce los datos que se te piden\n"
                "           ⚠️  Si en algún momento deseas salir, tan solo introduce 'salir' \n\n"
                "2. Selecciona la calle oficial del listado bilingüe.\n"
                "====================================================\n"
            )
            cliente.send(bienvenida.encode('utf-8'))

            # 2. Recibir Petición Inicial
            peticion = cliente.recv(1024).decode('utf-8')
            if not peticion: continue # Si el cliente se desconecta antes de enviar
            
            f_u, h_u, calle_u = peticion.split('|')   #Desempequetamos fecha, hora y calle
            print(f"📥 Buscando calle: {calle_u}")

            # 3. Bucle de identificación de calle
            nombre_oficial = "" # Variable donde guardaremos el nombre "limpio" tras la validación
            while True: # Iniciamos un bucle infinito de validación hasta que la selección sea correcta
                # Consultamos a la API de Valencia usando los tokens que escribió el usuario
                candidatos = buscar_en_callejero_fuzzy(calle_u)
                
                # Si la búsqueda devuelve una lista vacía, informamos al cliente y esperamos una nueva entrada
                if not candidatos:
                    cliente.send("REINTENTA|Calle no encontrada. Escribe otra:".encode('utf-8'))
                    calle_u = cliente.recv(1024).decode('utf-8')
                    continue # Saltamos al inicio del bucle para volver a buscar con la nueva calle
                
                # Lógica de desduplicación: usamos un set para no mostrar calles repetidas al usuario
                opciones, vistos = [], set()
                for c in candidatos:
                    # Creamos una "huella digital" de la calle ordenando sus palabras alfabéticamente
                    # Esto evita que aparezca "Paz, Calle de la" y "Calle de la Paz" como dos cosas distintas
                    identidad = " ".join(sorted(limpiar_tokens(c['nombre'])))
                    if identidad not in vistos: 
                        opciones.append(c) # Si es una calle nueva en esta búsqueda, la añadimos a la lista
                        vistos.add(identidad) # Marcamos esta identidad como "ya procesada"
            
                # Construimos el menú de selección numerado para que el cliente elija fácilmente
                menu = "\n".join([f"{i}. {opt['display']}" for i, opt in enumerate(opciones, 1)])
                cliente.send(f"SELECCIONA|{menu}".encode('utf-8'))
                
                # Recibimos el número de opción que el usuario ha tecleado en su terminal
                sel = cliente.recv(1024).decode('utf-8')
                
                # Si el usuario envía un texto vacío o un cero, interpretamos que quiere volver a empezar
                if not sel or sel == "0":
                    cliente.send("REINTENTA|Introduce el nombre de nuevo:".encode('utf-8'))
                    calle_u = cliente.recv(1024).decode('utf-8')
                    continue # Reiniciamos el proceso de búsqueda
    
                try:
                    # Convertimos la respuesta en índice (restando 1 porque las listas empiezan en 0)
                    el = opciones[int(sel)-1]
                    nombre_oficial = el['nombre'] # Asignamos el nombre oficial para el motor de incidencias
                    print(f"✅ Calle confirmada: {nombre_oficial}")
                    break # ¡Éxito! Salimos del bucle para generar el reporte de tráfico
                except (IndexError, ValueError):
                    # Si el usuario pone una letra o un número fuera de rango, capturamos el error
                    cliente.send("REINTENTA|Número inválido. Prueba de nuevo:".encode('utf-8'))
                    continue # Volvemos a mostrar el menú de opciones para que elija bien
            

            # 4. Generar y enviar Reporte Final
            print(f"⚙️ Procesando reporte para {addr}...")
            # CORRECCIÓN: Usamos nombre_oficial, que es la variable que tiene el dato
            resultado = atd_engine_para_socket(f_u, h_u, nombre_oficial)
            cliente.sendall(resultado.encode('utf-8'))
            print(f"✅ Reporte enviado con éxito.")
            
        except Exception as e:
            print(f"❌ Error durante la sesión con {addr}: {e}")
        
        finally:
            # El bloque finally se ejecuta SIEMPRE. 
            # Así nos aseguramos de que el puerto se libera aunque haya un error.
            cliente.close()
            print(f"--- [CONEXIÓN CERRADA] ---\n")

if __name__ == "__main__":
    iniciar_servidor()