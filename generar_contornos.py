"""
════════════════════════════════════════════════════════════════════════════════
SISTEMA DE PROCESAMIENTO Y EXPORTACIÓN DE ISOLÍNEAS CON CLASIFICACIÓN CORTE/RELLENO
════════════════════════════════════════════════════════════════════════════════

Autor: Sistema de Análisis Topográfico

Descripción:
    Este sistema procesa mapas de calor topográficos y genera isolíneas clasificadas
    en zonas de CORTE (excavación) y RELLENO. Exporta los resultados en múltiples
    formatos: imágenes PNG, archivos Excel y archivos DXF con elevaciones 3D.

Flujo del proceso:
    1. CARGA DE DATOS → 2. GENERACIÓN DE ISOLÍNEAS → 3. EXTRACCIÓN Y CLASIFICACIÓN
    4. FILTRADO → 5. PROCESAMIENTO 3D → 6. EXPORTACIÓN (PNG, XLSX, DXF)

Mejoras implementadas:
    ✓ MEJORA 1: Etiquetas sin superposición en imagen PNG
    ✓ MEJORA 2: Numeración independiente para CORTE y RELLENO
    ✓ MEJORA 3: Excel con hojas separadas (CORTE/RELLENO)

════════════════════════════════════════════════════════════════════════════════
"""

# =============================================================================
# SECCIÓN 1: IMPORTACIÓN DE LIBRERÍAS
# =============================================================================
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.tri as tri
from shapely.geometry import Polygon, LineString, MultiLineString, Point
from shapely.strtree import STRtree
from scipy.interpolate import LinearNDInterpolator
import geopandas as gpd
import ezdxf
import time


# =============================================================================
# SECCIÓN 2: CONFIGURACIÓN GLOBAL
# =============================================================================
AREA_MINIMA = 0.0  # Área mínima en m² para considerar polígonos válidos


# =============================================================================
# SECCIÓN 3: FUNCIONES DE CARGA DE DATOS
# =============================================================================
def cargar_mapa_calor(filepath):
    """Carga el archivo Excel con el mapa de calor y normaliza las columnas."""
    df = pd.read_excel(filepath, engine="openpyxl")
    df.columns = [c.lower().strip() for c in df.columns]
    df = df.rename(columns={"position x": "x", "position y": "y", "contents": "z"})
    df = df[["x", "y", "z"]].dropna()
    df = df.apply(pd.to_numeric, errors="coerce").dropna()
    return df


def cargar_terreno(filepath):
    """Carga el archivo CSV con los datos del levantamiento topográfico."""
    df = pd.read_csv(filepath, usecols=[0, 1, 2], names=["este", "norte", "cota"], header=None)
    df = df.apply(pd.to_numeric, errors="coerce").dropna()
    return df


# =============================================================================
# SECCIÓN 4: GENERACIÓN DE ISOLÍNEAS
# =============================================================================
def generar_isolineas(x, y, z):
    """Genera las isolíneas a partir de los datos del mapa de calor."""
    triang = tri.Triangulation(x, y)
    fig, ax = plt.subplots(figsize=(10, 10))
    levels = np.arange(np.floor(z.min()), np.ceil(z.max()) + 0.1, 0.1)
    cs = ax.tricontour(triang, z, levels=levels)
    ax.set_title("Isolíneas del mapa de calor")
    ax.set_aspect("equal")
    ax.set_xlabel("X")
    ax.set_ylabel("Y")
    ax.grid(True)
    plt.colorbar(cs, ax=ax, label="Variación Z (corte/lleno)")
    plt.tight_layout()
    plt.savefig("isolíneas_mapa_de_calor.png", dpi=300)
    plt.close()
    print("📷 Imagen de isolíneas guardada como 'isolíneas_mapa_de_calor.png'")
    return cs, triang


# =============================================================================
# SECCIÓN 5: EXTRACCIÓN DE CONTORNOS
# =============================================================================
def extraer_contornos(cs):
    """Extrae contornos como polígonos con clasificación CORTE/RELLENO."""
    contours_data = []
    poligonos_descartados = 0
    
    for i, segs in enumerate(cs.allsegs):
        level = cs.levels[i]
        classification = "corte" if level < 0 else "relleno"
        
        for seg in segs:
            if len(seg) < 3:
                continue
            
            if not np.array_equal(seg[0], seg[-1]):
                seg = np.vstack([seg, seg[0]])
            
            try:
                poly = Polygon(seg)
                if not poly.is_valid or poly.area < 0.01:
                    continue
                
                if poly.area < AREA_MINIMA:
                    poligonos_descartados += 1
                    continue
                
                centroid = poly.centroid
                contours_data.append({
                    "level": level,
                    "classification": classification,
                    "geometry": poly,
                    "area": poly.area,
                    "centroid_x": centroid.x,
                    "centroid_y": centroid.y
                })
            except Exception as e:
                print(f"⚠️ Omitiendo segmento inválido: {e}")
    
    print(f"✅ Polígonos extraídos: {len(contours_data)}")
    print(f"🚫 Polígonos descartados por área < {AREA_MINIMA} m²: {poligonos_descartados}")
    return contours_data


def extraer_isolineas_como_lineas(cs):
    """Extrae isolíneas como geometrías LineString."""
    lineas_data = []
    for i, segs in enumerate(cs.allsegs):
        level = cs.levels[i]
        for seg in segs:
            if len(seg) < 2:
                continue
            try:
                linea = LineString(seg)
                if linea.is_valid and linea.length > 0.01:
                    lineas_data.append({"level": level, "geometry": linea})
            except Exception as e:
                print(f"⚠️ Omitiendo línea inválida: {e}")
    return lineas_data


# =============================================================================
# SECCIÓN 6: AGRUPACIÓN Y FILTRADO
# =============================================================================
def agrupar_contornos(gdf):
    """Agrupa contornos concéntricos usando análisis espacial."""
    gdf = gdf.sort_values(
        by="geometry", 
        key=lambda geom: geom.apply(lambda g: g.area), 
        ascending=False
    ).reset_index(drop=True)
    
    tree = STRtree(gdf.geometry.values)
    print("🔄 Agrupando contornos concéntricos...")
    
    group_id = 0
    asignados = set()
    
    for idx, row in gdf.iterrows():
        if idx in asignados:
            continue
        
        grupo_actual = [idx]
        geom_externa = row.geometry
        
        for jdx in tree.query(geom_externa):
            if jdx == idx or jdx in asignados:
                continue
            if geom_externa.contains(gdf.geometry.iloc[jdx]):
                grupo_actual.append(jdx)
                asignados.add(jdx)
        
        for miembro in grupo_actual:
            gdf.loc[miembro, "grupo"] = group_id
        group_id += 1
    
    return gdf


def filtrar_contornos_significativos(gdf, df):
    """Filtra contornos que no contienen variaciones significativas (|z| > 0.1)."""
    print("🔎 Filtrando zonas sin variaciones significativas (|z| > 0.1)...")
    start = time.time()
    
    df_sig = df[(df["z"] > 0.1) | (df["z"] < -0.1)].copy()
    gdf_puntos_sig = gpd.GeoDataFrame(
        df_sig,
        geometry=gpd.points_from_xy(df_sig["x"], df_sig["y"]),
        crs="EPSG:3116"
    )
    print(f"✅ Puntos significativos: {len(gdf_puntos_sig)}")
    
    sindex = gdf_puntos_sig.sindex

    def contiene_significativos(polygon):
        posibles = list(sindex.intersection(polygon.bounds))
        candidatos = gdf_puntos_sig.iloc[posibles]
        return candidatos[candidatos.intersects(polygon)].shape[0] > 0

    gdf["valido"] = gdf["geometry"].apply(contiene_significativos)
    gdf = gdf[gdf["valido"]].drop(columns="valido").reset_index(drop=True)
    
    print(f"✅ Contornos válidos finales: {len(gdf)}")
    print(f"⏱️ Filtrado completado en {time.time() - start:.2f} s")
    return gdf


# =============================================================================
# SECCIÓN 7: PROCESAMIENTO 3D Y GEOMETRÍAS
# =============================================================================
def simplificar_contorno(coords, tolerancia=0.5):
    """Simplifica coordenadas usando algoritmo Douglas-Peucker."""
    linea = LineString(coords)
    simplificada = linea.simplify(tolerancia, preserve_topology=True)
    
    if simplificada.is_ring:
        return list(simplificada.coords)
    else:
        return list(LineString(simplificada.coords).buffer(0.01).exterior.coords)


def cortar_isolineas_por_poligonos(gdf_lineas, gdf_poligonos, interp_terreno):
    """Corta isolíneas por polígonos válidos y calcula elevaciones 3D."""
    print("✂️ Cortando isolíneas por polígonos...")
    lineas_cortadas = []
    
    for idx_poly, row_poly in gdf_poligonos.iterrows():
        poligono = row_poly.geometry
        grupo = row_poly["grupo"]
        clasificacion = row_poly["classification"]
        
        for idx_linea, row_linea in gdf_lineas.iterrows():
            linea = row_linea.geometry
            level = row_linea["level"]
            
            if poligono.intersects(linea):
                try:
                    interseccion = poligono.intersection(linea)
                    
                    if interseccion.is_empty:
                        continue
                    
                    if isinstance(interseccion, LineString):
                        lineas_a_agregar = [interseccion]
                    elif isinstance(interseccion, MultiLineString):
                        lineas_a_agregar = list(interseccion.geoms)
                    else:
                        continue
                    
                    for linea_cortada in lineas_a_agregar:
                        if linea_cortada.length > 0.01:
                            coords_3d = []
                            for x_pt, y_pt in linea_cortada.coords:
                                z_base = interp_terreno(x_pt, y_pt)
                                if not np.isnan(z_base):
                                    z_final = z_base + float(level)
                                    coords_3d.append((x_pt, y_pt, z_final))
                            
                            if len(coords_3d) >= 2:
                                lineas_cortadas.append({
                                    "grupo": grupo,
                                    "level": level,
                                    "clasificacion": clasificacion,
                                    "coords_3d": coords_3d
                                })
                except Exception as e:
                    print(f"⚠️ Error cortando línea: {e}")
                    continue
    
    print(f"✅ Se generaron {len(lineas_cortadas)} segmentos de curvas de nivel")
    return lineas_cortadas


def filtrar_triangulos_por_contorno(triang, x, y, gdf):
    """Filtra triángulos de la malla TIN que están dentro de contornos válidos."""
    polygons = gdf["geometry"].values
    tri_indices_filtrados = []
    
    for tri_indices in triang.triangles:
        puntos = [(x[i], y[i]) for i in tri_indices]
        centroide = Polygon(puntos).centroid
        if any(poly.contains(centroide) for poly in polygons):
            tri_indices_filtrados.append(tri_indices)
    
    return np.array(tri_indices_filtrados)


# =============================================================================
# SECCIÓN 8: UTILIDADES PARA EXPORTACIÓN
# =============================================================================
def evitar_superposicion_etiquetas(etiquetas, min_distancia=15.0):
    """
    MEJORA 1: Ajusta posiciones de etiquetas para evitar superposiciones.
    Usa algoritmo de desplazamiento en espiral.
    """
    etiquetas_ajustadas = []
    
    for i, etiq in enumerate(etiquetas):
        x_actual, y_actual = etiq['x'], etiq['y']
        intentos = 0
        max_intentos = 50
        
        while intentos < max_intentos:
            colision = False
            
            for etiq_prev in etiquetas_ajustadas:
                distancia = np.sqrt((x_actual - etiq_prev['x'])**2 + (y_actual - etiq_prev['y'])**2)
                if distancia < min_distancia:
                    colision = True
                    break
            
            if not colision:
                etiquetas_ajustadas.append({
                    'x': x_actual,
                    'y': y_actual,
                    'texto': etiq['texto'],
                    'tipo': etiq['tipo']
                })
                break
            
            angulo = (intentos * 45) % 360
            radio = (intentos // 8 + 1) * min_distancia * 0.3
            x_actual = etiq['x'] + radio * np.cos(np.radians(angulo))
            y_actual = etiq['y'] + radio * np.sin(np.radians(angulo))
            intentos += 1
        
        if intentos == max_intentos:
            etiquetas_ajustadas.append(etiq)
    
    return etiquetas_ajustadas


# =============================================================================
# SECCIÓN 9: EXPORTACIÓN DE RESULTADOS
# =============================================================================
def exportar_imagen_numerada(gdf):
    """
    MEJORAS 1 y 2: Exporta imagen PNG con polígonos numerados.
    - Numeración independiente para CORTE y RELLENO
    - Etiquetas sin superposición
    """
    fig, ax = plt.subplots(figsize=(14, 14))
    
    gdf_corte = gdf[gdf["classification"] == "corte"]
    gdf_relleno = gdf[gdf["classification"] == "relleno"]
    
    if not gdf_corte.empty:
        gdf_corte.boundary.plot(ax=ax, linewidth=1.5, color="red", label="Corte")
        gdf_corte.plot(ax=ax, alpha=0.3, color="lightcoral")
    
    if not gdf_relleno.empty:
        gdf_relleno.boundary.plot(ax=ax, linewidth=1.5, color="green", label="Relleno")
        gdf_relleno.plot(ax=ax, alpha=0.3, color="lightgreen")
    
    gdf_exterior_corte = gdf_corte.sort_values(
        by="geometry", 
        key=lambda geom: geom.apply(lambda g: g.area), 
        ascending=False
    ).drop_duplicates("grupo").reset_index(drop=True)
    
    gdf_exterior_relleno = gdf_relleno.sort_values(
        by="geometry", 
        key=lambda geom: geom.apply(lambda g: g.area), 
        ascending=False
    ).drop_duplicates("grupo").reset_index(drop=True)
    
    etiquetas = []
    
    for idx, row in gdf_exterior_corte.iterrows():
        cx, cy = row["centroid_x"], row["centroid_y"]
        area = row["area"]
        texto = f"CORTE #{idx + 1}\n{area:.1f}m²"
        etiquetas.append({'x': cx, 'y': cy, 'texto': texto, 'tipo': 'corte'})
    
    for idx, row in gdf_exterior_relleno.iterrows():
        cx, cy = row["centroid_x"], row["centroid_y"]
        area = row["area"]
        texto = f"RELLENO #{idx + 1}\n{area:.1f}m²"
        etiquetas.append({'x': cx, 'y': cy, 'texto': texto, 'tipo': 'relleno'})
    
    etiquetas_ajustadas = evitar_superposicion_etiquetas(etiquetas, min_distancia=15.0)
    
    for etiq in etiquetas_ajustadas:
        color_texto = "darkred" if etiq['tipo'] == "corte" else "darkgreen"
        
        ax.text(
            etiq['x'], etiq['y'], etiq['texto'], 
            fontsize=7,
            ha="center", 
            va="center", 
            color=color_texto, 
            weight="bold",
            bbox=dict(
                boxstyle="round,pad=0.2",
                facecolor="white", 
                alpha=0.85, 
                edgecolor=color_texto,
                linewidth=0.8
            )
        )
    
    plt.title("Contornos Numerados con Clasificación (Corte/Relleno)", fontsize=14, weight="bold")
    plt.legend(loc="upper right", fontsize=10)
    plt.grid(True, alpha=0.3)
    plt.savefig("contornos_numerados.png", dpi=300, bbox_inches='tight')
    plt.close()
    
    print("📷 Imagen guardada: contornos_numerados.png")
    print(f"   📊 Polígonos de CORTE numerados: {len(gdf_exterior_corte)}")
    print(f"   📊 Polígonos de RELLENO numerados: {len(gdf_exterior_relleno)}")


def exportar_excel(gdf):
    """
    MEJORA 3: Exporta Excel con hojas separadas para CORTE y RELLENO.
    """
    gdf_corte = gdf[gdf["classification"] == "corte"]
    gdf_relleno = gdf[gdf["classification"] == "relleno"]
    
    gdf_exterior_corte = gdf_corte.sort_values(
        by="geometry", 
        key=lambda geom: geom.apply(lambda g: g.area), 
        ascending=False
    ).drop_duplicates("grupo").reset_index(drop=True)
    
    gdf_exterior_relleno = gdf_relleno.sort_values(
        by="geometry", 
        key=lambda geom: geom.apply(lambda g: g.area), 
        ascending=False
    ).drop_duplicates("grupo").reset_index(drop=True)
    
    registros_corte = []
    for idx, row in gdf_exterior_corte.iterrows():
        area = row["area"]
        volumen = area * abs(row["level"])
        coords_simplificados = simplificar_contorno(row.geometry.exterior.coords, tolerancia=0.5)
        
        for i, (xv, yv) in enumerate(coords_simplificados):
            registros_corte.append({
                "poligono_id": idx + 1,
                "tipo": "CORTE",
                "nivel_z": row["level"],
                "area_m2": round(area, 2),
                "volumen_m3": round(volumen, 2),
                "vertice_id": i + 1,
                "coord_x": round(xv, 3),
                "coord_y": round(yv, 3)
            })
    
    registros_relleno = []
    for idx, row in gdf_exterior_relleno.iterrows():
        area = row["area"]
        volumen = area * abs(row["level"])
        coords_simplificados = simplificar_contorno(row.geometry.exterior.coords, tolerancia=0.5)
        
        for i, (xv, yv) in enumerate(coords_simplificados):
            registros_relleno.append({
                "poligono_id": idx + 1,
                "tipo": "RELLENO",
                "nivel_z": row["level"],
                "area_m2": round(area, 2),
                "volumen_m3": round(volumen, 2),
                "vertice_id": i + 1,
                "coord_x": round(xv, 3),
                "coord_y": round(yv, 3)
            })
    
    with pd.ExcelWriter("vertices_contornos_exteriores.xlsx", engine='openpyxl') as writer:
        if registros_corte:
            df_corte = pd.DataFrame(registros_corte)
            df_corte.to_excel(writer, sheet_name='CORTE', index=False)
        
        if registros_relleno:
            df_relleno = pd.DataFrame(registros_relleno)
            df_relleno.to_excel(writer, sheet_name='RELLENO', index=False)
    
    print("📊 Excel guardado: vertices_contornos_exteriores.xlsx")
    print(f"   📄 Hoja 'CORTE': {len(gdf_exterior_corte)} polígonos")
    print(f"   📄 Hoja 'RELLENO': {len(gdf_exterior_relleno)} polígonos")
    
    print("\n📈 RESUMEN DE POLÍGONOS:")
    print(f"   🔵 CORTE: {len(gdf_exterior_corte)} polígonos | Área total: {gdf_exterior_corte['area'].sum():.2f} m²")
    print(f"   🔴 RELLENO: {len(gdf_exterior_relleno)} polígonos | Área total: {gdf_exterior_relleno['area'].sum():.2f} m²")
    print(f"   📊 TOTAL: {len(gdf_exterior_corte) + len(gdf_exterior_relleno)} polígonos")


def exportar_dxf(gdf, x, y, z, triang, interp_terreno, gdf_lineas):
    """
    Exporta archivo DXF con geometrías 3D y numeración independiente.
    MEJORA 2: Numeración separada para CORTE y RELLENO.
    """
    print("\n🔨 Generando DXF mejorado...")
    doc = ezdxf.new()
    msp = doc.modelspace()
    
    doc.layers.add("CORTE", color=1)
    doc.layers.add("RELLENO", color=3)
    doc.layers.add("TIN", color=8)
    doc.layers.add("CURVAS_NIVEL", color=6)
    doc.layers.add("NUMERACION", color=2)

    print("📐 Exportando polígonos...")
    for _, row in gdf.iterrows():
        coords_2d = list(row.geometry.exterior.coords)
        coords_3d = []
        
        for x_pt, y_pt in coords_2d:
            z_base = interp_terreno(x_pt, y_pt)
            if np.isnan(z_base):
                continue
            z_final = z_base + float(row["level"])
            coords_3d.append((x_pt, y_pt, z_final))
        
        if len(coords_3d) >= 3:
            layer_name = "CORTE" if row["classification"] == "corte" else "RELLENO"
            color = 1 if row["classification"] == "corte" else 3
            
            msp.add_polyline3d(coords_3d, dxfattribs={
                "layer": layer_name,
                "color": color
            })

    print("🌊 Exportando curvas de nivel internas...")
    lineas_cortadas = cortar_isolineas_por_poligonos(gdf_lineas, gdf, interp_terreno)
    
    for linea_data in lineas_cortadas:
        coords_3d = linea_data["coords_3d"]
        if len(coords_3d) >= 2:
            msp.add_polyline3d(coords_3d, dxfattribs={
                "layer": "CURVAS_NIVEL",
                "color": 6
            })

    print("🔢 Agregando numeración independiente por tipo...")
    
    gdf_corte = gdf[gdf["classification"] == "corte"]
    gdf_relleno = gdf[gdf["classification"] == "relleno"]
    
    gdf_exterior_corte = gdf_corte.sort_values(
        by="geometry", 
        key=lambda geom: geom.apply(lambda g: g.area), 
        ascending=False
    ).drop_duplicates("grupo").reset_index(drop=True)
    
    gdf_exterior_relleno = gdf_relleno.sort_values(
        by="geometry", 
        key=lambda geom: geom.apply(lambda g: g.area), 
        ascending=False
    ).drop_duplicates("grupo").reset_index(drop=True)
    
    for idx, row in gdf_exterior_corte.iterrows():
        cx, cy = row["centroid_x"], row["centroid_y"]
        zc_base = interp_terreno(cx, cy)
        
        if not np.isnan(zc_base):
            zc_final = zc_base + float(row["level"])
            texto_completo = f"CORTE #{idx + 1}"
            
            msp.add_mtext(
                texto_completo,
                dxfattribs={
                    'insert': (cx, cy, zc_final),
                    'char_height': 2.0,
                    'layer': 'NUMERACION',
                    'color': 1
                }
            ).set_location(insert=(cx, cy, zc_final), attachment_point=5)
            
            msp.add_point((cx, cy, zc_final), dxfattribs={
                "layer": "NUMERACION",
                "color": 1
            })
    
    for idx, row in gdf_exterior_relleno.iterrows():
        cx, cy = row["centroid_x"], row["centroid_y"]
        zc_base = interp_terreno(cx, cy)
        
        if not np.isnan(zc_base):
            zc_final = zc_base + float(row["level"])
            texto_completo = f"RELLENO #{idx + 1}"
            
            msp.add_mtext(
                texto_completo,
                dxfattribs={
                    'insert': (cx, cy, zc_final),
                    'char_height': 2.0,
                    'layer': 'NUMERACION',
                    'color': 3
                }
            ).set_location(insert=(cx, cy, zc_final), attachment_point=5)
            
            msp.add_point((cx, cy, zc_final), dxfattribs={
                "layer": "NUMERACION",
                "color": 3
            })

    print("⛏️ Exportando malla TIN...")
    triang_filtered = filtrar_triangulos_por_contorno(triang, x, y, gdf)
    for tri_indices in triang_filtered:
        pts = [(x[idx], y[idx], z[idx]) for idx in tri_indices]
        if len(pts) == 3:
            pts.append(pts[2])
            face = msp.add_3dface(pts)
            face.dxf.layer = "TIN"
            face.dxf.color = 8

    doc.saveas("contornos_elevados.dxf")
    print("✅ DXF mejorado generado: contornos_elevados.dxf")
    print("   📍 Incluye:")
    print("      - Polígonos CORTE (capa CORTE, rojo)")
    print("      - Polígonos RELLENO (capa RELLENO, verde)")
    print("      - Curvas de nivel internas (capa CURVAS_NIVEL)")
    print("      - Numeración independiente: CORTE #1, #2... y RELLENO #1, #2... (capa NUMERACION)")
    print("      - Malla TIN (capa TIN)")


def exportar_resultados(gdf, df, x, y, z, triang, interp_terreno, gdf_lineas):
    """Función coordinadora que ejecuta todas las exportaciones."""
    exportar_imagen_numerada(gdf)
    exportar_excel(gdf)
    exportar_dxf(gdf, x, y, z, triang, interp_terreno, gdf_lineas)


# =============================================================================
# SECCIÓN 10: FUNCIÓN PRINCIPAL
# =============================================================================
def main():
    """Función principal que ejecuta el pipeline completo de procesamiento."""
    print("🚀 Iniciando procesamiento mejorado...")
    print(f"⚙️ Configuración: Área mínima = {AREA_MINIMA} m²\n")
    
    print("📂 Cargando datos...")
    df = cargar_mapa_calor("MAPA DE CALOR.xlsx")
    x, y, z = df["x"].values, df["y"].values, df["z"].values
    
    df_terreno = cargar_terreno("Levantamiento.csv")
    xt, yt, zt = df_terreno["este"].values, df_terreno["norte"].values, df_terreno["cota"].values
    interp_terreno = LinearNDInterpolator(list(zip(xt, yt)), zt)
    
    print("\n🎨 Generando isolíneas...")
    cs, triang = generar_isolineas(x, y, z)
    
    print("\n🔍 Extrayendo y procesando contornos...")
    contours_data = extraer_contornos(cs)
    gdf = gpd.GeoDataFrame(contours_data, crs="EPSG:3116")
    gdf = agrupar_contornos(gdf)
    gdf = filtrar_contornos_significativos(gdf, df)
    
    print("\n📏 Extrayendo isolíneas como líneas...")
    lineas_data = extraer_isolineas_como_lineas(cs)
    gdf_lineas = gpd.GeoDataFrame(lineas_data, crs="EPSG:3116")
    print(f"📏 Total de isolíneas extraídas: {len(gdf_lineas)}")
    
    print("\n💾 Exportando resultados...")
    exportar_resultados(gdf, df, x, y, z, triang, interp_terreno, gdf_lineas)
    
    print("\n✨ Proceso completado exitosamente ✨")


# =============================================================================
# PUNTO DE ENTRADA
# =============================================================================
if __name__ == "__main__":
    main()