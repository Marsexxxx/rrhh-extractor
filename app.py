import os
import platform  # Librería para detectar si es Windows o Linux
import re
import pandas as pd
import pytesseract
from pdf2image import convert_from_path
from flask import Flask, render_template, request, send_file
from werkzeug.utils import secure_filename
from datetime import datetime

# ==========================================
# CONFIGURACIÓN DINÁMICA (DETECTA PC O NUBE)
# ==========================================

# Detectamos el sistema operativo
sistema = platform.system()

if sistema == "Windows":
    # CONFIGURACIÓN PARA TU COMPUTADORA LOCAL
    # Ajusta estas rutas si es necesario
    pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
    POPPLER_PATH = r'C:\Herramientas\poppler-24.02.0\Library\bin'
    print("Modo: Windows Local (Usando rutas manuales)")
else:
    # CONFIGURACIÓN PARA LA NUBE (RENDER/LINUX)
    # En la nube no definimos rutas, el sistema las encuentra solo
    POPPLER_PATH = None 
    print("Modo: Nube/Linux (Usando rutas del sistema)")

app = Flask(__name__)
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXTENSIONS = {'pdf'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# ==========================================
# HERRAMIENTAS DE LIMPIEZA
# ==========================================

def remover_acentos(texto):
    """Quita acentos para facilitar comparaciones"""
    if not texto: return ""
    reemplazos = (
        ("Á", "A"), ("É", "E"), ("Í", "I"), ("Ó", "O"), ("Ú", "U"),
        ("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u")
    )
    for a, b in reemplazos:
        texto = texto.replace(a, b)
    return texto

def sanitizar_numeros(texto):
    """Convierte O/o en 0 para campos numéricos y quita espacios"""
    if not texto: return ""
    return texto.replace('O', '0').replace('o', '0').replace('D', '0').replace(' ', '').strip()

def obtener_fecha_desde_curp(curp):
    if not curp or len(curp) < 10: return ""
    try:
        fecha_cruda = curp[4:10]
        fecha_corregida = sanitizar_numeros(fecha_cruda)
        anio, mes, dia = fecha_corregida[0:2], fecha_corregida[2:4], fecha_corregida[4:6]
        
        anio_actual_corto = int(datetime.now().strftime("%y"))
        anio_completo = ("19" + anio) if int(anio) > anio_actual_corto else ("20" + anio)
        return f"{dia}/{mes}/{anio_completo}"
    except:
        return ""

# ==========================================
# LÓGICA DE EXTRACCIÓN
# ==========================================

def intentar_extraer_direccion(texto):
    lineas = texto.split('\n')
    direccion_final = ""
    for i, linea in enumerate(lineas):
        linea_upper = linea.strip().upper()
        if "C.P." in linea_upper or "CP " in linea_upper:
            parte_2 = linea.strip()
            parte_1 = ""
            if i > 0:
                prev = lineas[i-1].strip()
                if "DOMICILIO" not in prev.upper() and "$" not in prev and len(prev) > 4:
                     parte_1 = prev
            direccion_final = f"{parte_1} {parte_2}".strip()
            break 
            
    borrar = ["DOMICILIO", "SUCURSAL", "CFE", "SUMINISTRADOR", "BASICOS", "RIO RODANO", "CUAUHTEMOC", "MÉXICO", "MEXICO"]
    for b in borrar:
        direccion_final = direccion_final.replace(b, "").replace(b.lower(), "")
    return direccion_final.strip()

def buscar_nombre_en_sat_preciso(texto):
    if not texto: return None
    
    lineas = texto.split('\n')
    texto_upper = remover_acentos(texto.upper())
    lineas_limpias = texto_upper.split('\n')
    
    # ESTRATEGIA 1: ROMPECABEZAS (Buscar etiquetas)
    nombre_pila = ""
    apellido_1 = ""
    apellido_2 = ""
    
    for i, linea in enumerate(lineas_limpias):
        linea = linea.strip()
        
        # Buscar Nombre
        if "NOMBRE" in linea and "(S)" in linea: 
            partes = linea.split(":")
            if len(partes) > 1 and len(partes[1].strip()) > 2:
                nombre_pila = partes[1].strip()
            elif i + 1 < len(lineas_limpias):
                nombre_pila = lineas_limpias[i+1].strip()
                
        # Buscar Primer Apellido
        if "PRIMER APELLIDO" in linea:
            partes = linea.split(":")
            if len(partes) > 1 and len(partes[1].strip()) > 2:
                apellido_1 = partes[1].strip()
            elif i + 1 < len(lineas_limpias):
                apellido_1 = lineas_limpias[i+1].strip()

        # Buscar Segundo Apellido
        if "SEGUNDO APELLIDO" in linea:
            partes = linea.split(":")
            if len(partes) > 1 and len(partes[1].strip()) > 2:
                apellido_2 = partes[1].strip()
            elif i + 1 < len(lineas_limpias):
                apellido_2 = lineas_limpias[i+1].strip()

    if nombre_pila and apellido_1:
        return f"{nombre_pila} {apellido_1} {apellido_2}".strip().upper()

    # ESTRATEGIA 2: RESPALDO (Filtrado estricto)
    palabras_prohibidas = [
        "SAT", "SHCP", "SECRETARIA", "CONSTANCIA", "CEDULA", "IDENTIFICACION", "FISCAL",
        "RFC", "CURP", "NOMBRE", "ESTATUS", "DOMICILIO", "FECHA", "LUGAR", "FOLIO",
        "CONTRIBUYENTE", "REGISTRO", "FEDERAL", "ADMINISTRACION", "SERVICIO"
    ]
    
    for linea in lineas: 
        l_upper = remover_acentos(linea.strip().upper())
        if l_upper.isupper() and len(l_upper) > 10 and not any(c.isdigit() for c in l_upper):
            if not any(p in l_upper for p in palabras_prohibidas):
                return linea.strip().upper()
                
    return ""

def procesar_pdf_individual(filepath):
    try:
        # LÓGICA DE CONVERSIÓN SEGÚN SISTEMA
        if POPPLER_PATH:
            # Estamos en Windows
            images = convert_from_path(filepath, poppler_path=POPPLER_PATH)
        else:
            # Estamos en Linux/Nube
            images = convert_from_path(filepath)
        
        datos = {
            "Archivo": os.path.basename(filepath),
            "Nombre": "",
            "Fecha Nacimiento": "",
            "Domicilio": "",
            "NSS": "",
            "RFC": "",
            "CURP": ""
        }
        
        texto_completo = ""
        texto_ine = ""
        texto_sat = ""
        
        for i, img in enumerate(images):
            texto = pytesseract.image_to_string(img, lang='spa')
            texto_completo += texto + " "
            
            if i == 0: texto_ine = texto
            elif i == 1: datos['Domicilio'] = intentar_extraer_direccion(texto)
            elif i == 2: # IMSS
                 match = re.search(r'\b([0-9O]{11})\b', texto)
                 if match: datos['NSS'] = sanitizar_numeros(match.group(1))
            elif i == 3: # SAT
                texto_sat = texto
                match_rfc = re.search(r'[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}', texto)
                if match_rfc: datos['RFC'] = match_rfc.group(0)
                match_curp = re.search(r'[A-Z]{4}\d{6}[HM][A-Z]{2}[B-DF-HJ-NP-TV-Z]{3}[A-Z0-9]\d', texto)
                if match_curp: 
                    raw = match_curp.group(0)
                    datos['CURP'] = raw[:4] + sanitizar_numeros(raw[4:10]) + raw[10:]

        # PRIORIDAD DE NOMBRE
        nombre_sat = buscar_nombre_en_sat_preciso(texto_sat)
        if nombre_sat:
            datos['Nombre'] = nombre_sat
        else:
            nombre_general = buscar_nombre_en_sat_preciso(texto_completo)
            if nombre_general:
                datos['Nombre'] = nombre_general
            else:
                match_ine = re.search(r'NOMBRE\s*\n(.+)', texto_ine)
                if match_ine: datos['Nombre'] = match_ine.group(1).strip()

        # RELLENOS FINALES
        if not datos['CURP']: 
             match = re.search(r'[A-Z]{4}\d{6}[HM][A-Z]{2}[B-DF-HJ-NP-TV-Z]{3}[A-Z0-9]\d', texto_completo)
             if match: datos['CURP'] = match.group(0)
        
        if datos['CURP']:
            datos['Fecha Nacimiento'] = obtener_fecha_desde_curp(datos['CURP'])

        return datos

    except Exception as e:
        print(f"Error procesando {filepath}: {e}")
        return {"Archivo": os.path.basename(filepath), "Error": str(e)}

@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        files = request.files.getlist('files[]')
        if not files or files[0].filename == '': return "Error", 400
        
        resultados = []
        for file in files:
            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(path)
                print(f"Procesando: {filename}")
                resultados.append(procesar_pdf_individual(path))
        
        if resultados:
            df = pd.DataFrame(resultados)
            cols = ["Archivo", "Nombre", "Fecha Nacimiento", "NSS", "RFC", "CURP", "Domicilio"]
            for col in cols: 
                if col not in df.columns: df[col] = ""
            df = df[cols]
            output = os.path.join(BASE_DIR, 'Contrataciones.xlsx')
            df.to_excel(output, index=False)
            return send_file(output, as_attachment=True, download_name="Datos_Extraidos.xlsx")
            
    return render_template('index.html')

if __name__ == '__main__':
    # Verificamos si existe la variable PORT (solo existe en la nube Render)
    port_env = os.environ.get("PORT")
    
    if port_env:
        # ESTAMOS EN LA NUBE (Render)
        # La nube necesita host='0.0.0.0'
        app.run(host='0.0.0.0', port=int(port_env))
    else:
        # ESTAMOS EN CASA (Windows)
        # Windows prefiere el modo default (127.0.0.1)
        print("Iniciando en modo LOCAL (Windows)...")
        app.run(debug=True, port=5000)
