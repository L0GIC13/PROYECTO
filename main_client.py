import socket
from datetime import datetime, timedelta

meses_map = {
        "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
        "julio": 7, "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
    
meses_lista = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", 
                    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

def validar_fecha_hora(f_texto, h_texto):    
    # 1. Validar formato de Hora
    try:
        # Intentamos convertir el texto de la hora en un objeto datetime.
        # Si el usuario pone "99:99" o "tarde", saltará al bloque ValueError.
        h_dt = datetime.strptime(h_texto, "%H:%M")
    except ValueError:
        return False, "❌ Hora inválida. Usa HH:MM (ej: 19:30)."

    # 2. Validar Fecha y Rango
    try:
        # Pasamos a minúsculas y separamos por espacios (ej: "29 enero" -> ["29", "enero"])
        partes = f_texto.lower().split()
        
        # Comprobamos que existan exactamente dos elementos (día y mes)
        if len(partes) != 2: raise ValueError
        
        dia = int(partes[0])
        mes_nombre = partes[1]
        
        # Buscamos el número del mes en el diccionario global 'meses_map'
        mes_num = meses_map.get(mes_nombre)
        
        # Si el nombre del mes no existe en nuestro mapa, lanzamos error
        if not mes_num: raise ValueError
        
        # Construimos el objeto datetime completo de la consulta para el año 2026.
        # Incluimos la hora y minuto que validamos en el paso 1.
        fecha_consulta = datetime(2026, mes_num, dia, h_dt.hour, h_dt.minute)
        
        # Capturamos el momento actual del servidor
        ahora_real = datetime.now()
        
        # Sincronizamos 'hoy' con el año 2026 del proyecto, eliminando segundos y microsegundos
        # para que la comparación sea justa y precisa.
        hoy = ahora_real.replace(year=2026, second=0, microsecond=0)
        
        # Definimos el horizonte máximo de predicción: 7 días desde hoy
        limite = hoy + timedelta(days=7)
        
        # --- COMPROBACIÓN DE PASADO ---
        # Si la fecha/hora elegida es menor a la actual, es una consulta inválida.
        if fecha_consulta < hoy:
            # Si el día es hoy, especificamos que el error es por la hora
            if fecha_consulta.date() == hoy.date():
                return False, f"❌ Esa hora ya ha pasado (Son las {hoy.strftime('%H:%M')})."
            # Si el día ya pasó, informamos de la fecha actual
            return False, f"❌ No puedes consultar fechas pasadas (Hoy es {hoy.day} de {meses_lista[hoy.month]})."
        
        # --- COMPROBACIÓN DE FUTURO ---
        # Evitamos consultas más allá del límite de 7 días
        if fecha_consulta > limite:
            return False, f"❌ Rango excedido. Máximo hasta el {limite.day} de {meses_lista[limite.month]}."

    except ValueError:
        # Captura errores de conversión a int, meses inexistentes o formatos raros
        return False, "❌ Fecha inválida (ej: 28 enero)."

    # Si pasa todos los filtros, devolvemos True y el servidor continúa
    return True, "OK"

def ejecutar_cliente():
    
    IP = 'localhost'
    PUERTO = 6000
    ahora = datetime.now()
    dia_ej = ahora.day
    mes_ej = meses_lista[ahora.month]
    hora_ej = ahora.strftime("%H:%M")

    try:
        # CONEXIÓN ÚNICA
        cliente = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cliente.connect((IP, PUERTO))
        
        bienvenida = cliente.recv(2048).decode('utf-8')
        print("\n" + bienvenida)

        # Captura de datos con validación
        # BUCLE PRINCIPAL: Controla la sesión de recogida de datos completa
        while True:
            
            # SUB-BUCLE FECHA: No permite avanzar hasta tener una fecha válida
            while True:
                # Solicitamos la fecha usando ejemplos dinámicos (dia_ej, mes_ej)
                fecha = input(f"    📅 Fecha (EJ: {dia_ej} {mes_ej}): ").strip().lower()
                
                # Si el usuario escribe 'salir', cerramos conexión y abortamos la función
                if fecha.lower() == 'salir': cliente.close(); return
                
                # Comprobamos si el día y mes existen y están en rango.
                # Usamos "23:59" como hora comodín para verificar solo si el día es válido hoy.
                valido_f, msg_f = validar_fecha_hora(fecha, "23:59")
                
                # Si la fecha es correcta, rompemos este sub-bucle para ir a por la hora
                if valido_f: break
                
                # Si falla, mostramos el motivo del error y volvemos a preguntar
                print(msg_f + " Inténtalo de nuevo.\n")
        
            # SUB-BUCLE HORA
            while True:
                hora = input(f"    ⏰ Hora (EJ: {hora_ej}): ").strip().lower()
                
                # Gestión de salida repetida por seguridad en cada paso
                if hora.lower() == 'salir': cliente.close(); return
                
                # Aquí validamos la fecha anterior CON la hora nueva.
                # Esto es vital para detectar si el usuario ha puesto una hora que ya ha pasado hoy.
                valido_h, msg_h = validar_fecha_hora(fecha, hora)
                
                if valido_h: break
                print(msg_h + " Inténtalo de nuevo.\n")
        
            # SUB-BUCLE CALLE
            while True:
                calle_ini = input("    🛰️  Calle: ").strip()
                
                if calle_ini.lower() == 'salir': cliente.close(); return
                
                # Evitamos búsquedas vacías o demasiado genéricas (mínimo 3 caracteres)
                # Esto ahorra peticiones innecesarias a la API.
                if len(calle_ini) > 2: break
                print("❌ Nombre de calle demasiado corto.\n")
            
            # Si llegamos aquí, es que tenemos Fecha, Hora y Calle correctas. 
            # Rompemos el bucle principal para proceder al cálculo del reporte.
            break

        # Enviar datos
        cliente.send(f"{fecha}|{hora}|{calle_ini}".encode('utf-8'))

        # Bucle de Interacción bilingüe
       # Iniciamos el bucle de escucha para gestionar la interacción con el servidor
        while True:
            # Recibimos la respuesta del servidor y la decodificamos
            respuesta = cliente.recv(2048).decode('utf-8')
            
            # CASO 1: El servidor ha encontrado calles y nos pide que el usuario elija una
            if respuesta.startswith("SELECCIONA|"):
                print("\n📍 CALLES ENCONTRADAS EN VALENCIA:")
                
                # Separamos el comando del contenido usando el delimitador '|' e imprimimos el menú
                print(respuesta.split('|')[1])
                
                # Pedimos al usuario que introduzca el número de la opción deseada
                opcion = input("\n👉 Selecciona el número (0 para corregir): ")
                
                # Gestión de salida: si el usuario se arrepiente, cerramos y salimos de la función
                if opcion.lower() == 'salir': cliente.close(); return
                
                # Enviamos la elección al servidor
                cliente.send(opcion.encode('utf-8'))
                
                # Si el usuario NO ha pulsado "0", significa que ha elegido una calle. 
                # Salimos del bucle de selección para esperar el reporte final.
                if opcion != "0": break 
                
            # CASO 2: El servidor no ha encontrado nada o hay un error de validación
            elif respuesta.startswith("REINTENTA|"):
                # Mostramos el mensaje de error que viene después del '|'
                print(f"\n❌ {respuesta.split('|')[1]}")
                
                # Solicitamos una nueva entrada para intentar corregir la búsqueda
                nueva_calle = input("👉 Escribe el nombre de nuevo: ")
                
                if nueva_calle.lower() == 'salir': cliente.close(); return
                
                # Enviamos el nuevo nombre al servidor para que reinicie la búsqueda
                cliente.send(nueva_calle.encode('utf-8'))

        # Recibir Reporte
        print("\n⏳ Generando reporte detallado...")
        reporte_final = cliente.recv(4096).decode('utf-8')
        print("\n" + reporte_final)

        # Guardar archivo
        with open("ultimo_reporte_atd.txt", "w", encoding="utf-8") as f:
            f.write(reporte_final)
        print("💾 Reporte guardado en 'ultimo_reporte_atd.txt'")

        # Cierre final
        cliente.close()
        print("\n✅ Consulta terminada. Programa finalizado.")

    except ConnectionRefusedError:
        print("❌ Error: El servidor no está activo.")
    except Exception as e:
        print(f"❌ Error inesperado: {e}")

if __name__ == "__main__":
    ejecutar_cliente()