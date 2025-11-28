import ezdxf
import numpy as np
import pandas as pd
from shapely.geometry import Polygon, Point


def _leer_poligonos_desde_capa(path_dxf, nombre_capa="lleno"):
    """
    Lee polilíneas (2D o 3D) desde una capa específica del DXF.
    Cierra automáticamente las POLYLINE abiertas y genera shapely.Polygon.
    """
    print(f"📂 Leyendo entidades desde la capa: {nombre_capa}")
    doc = ezdxf.readfile(path_dxf)
    msp = doc.modelspace()
    polygons = []

    for e in msp:
        try:
            if e.dxf.layer.lower() != nombre_capa.lower():
                continue
        except Exception:
            continue

        tipo = e.dxftype()
        if tipo not in ["POLYLINE", "POLYLINE3D", "3DPOLYLINE", "LWPOLYLINE"]:
            continue

        pts = []
        if tipo == "LWPOLYLINE":
            pts = np.array(e.get_points())[:, :2]
        else:  # POLYLINE o POLYLINE3D
            for v in e.vertices:
                try:
                    pts.append([v.dxf.x, v.dxf.y])
                except Exception:
                    continue

        if len(pts) < 3:
            continue

        pts = np.array(pts)
        # Cerrar si no está cerrado
        if not np.allclose(pts[0], pts[-1]):
            pts = np.vstack([pts, pts[0]])

        poly = Polygon(pts)
        if poly.is_valid and poly.area > 0:
            polygons.append(poly)

    print(f"   → Encontradas {len(polygons)} entidades válidas en la capa '{nombre_capa}'.")
    if not polygons:
        print(f"⚠️ No se detectaron polígonos válidos.")
        return []

    # Filtrar exteriores (sin otros dentro)
    exteriores = []
    for i, p1 in enumerate(polygons):
        if not any(p2.contains(p1) for j, p2 in enumerate(polygons) if i != j):
            exteriores.append(p1)

    print(f"   → Conservados {len(exteriores)} polígonos exteriores.")
    return exteriores


def _leer_vertices_superficie_from_dxf(path_dxf):
    """
    Extrae vértices (x, y, z) desde un DXF que contenga una superficie.
    Soporta 3DFACE, POLYLINE, POLYLINE3D.
    """
    print(f"📂 Leyendo superficie desde: {path_dxf}")
    doc = ezdxf.readfile(path_dxf)
    msp = doc.modelspace()
    puntos = []

    for e in msp:
        tipo = e.dxftype()
        if tipo == "3DFACE":
            for i in range(1, 5):
                try:
                    x, y, z = getattr(e.dxf, f"v{i}")
                    puntos.append([x, y, z])
                except Exception:
                    continue
        elif tipo in ["POLYLINE", "POLYLINE3D", "3DPOLYLINE"]:
            for v in e.vertices:
                try:
                    puntos.append([v.dxf.x, v.dxf.y, v.dxf.z])
                except Exception:
                    continue

    if not puntos:
        raise ValueError(f"No se encontraron vértices/3DFACE en {path_dxf}")

    pts = np.unique(np.array(puntos), axis=0)
    print(f"   → {len(pts)} vértices únicos extraídos de la superficie.")
    return pts


def procesar_superficie_con_contornos(path_dxf_contornos, path_superficie, capa_llenos="lleno", output_csv="superficie_recortada.csv"):
    """
    Lee una superficie 3D y recorta los puntos contenidos en los contornos
    definidos por polilíneas en la capa especificada (por defecto 'lleno').
    """
    # 1️⃣ Leer polígonos desde la capa "lleno"
    polygons = _leer_poligonos_desde_capa(path_dxf_contornos, nombre_capa=capa_llenos)
    if not polygons:
        print(f"⚠️ No se encontraron polígonos en la capa '{capa_llenos}'. Proceso detenido.")
        return

    # 2️⃣ Leer los puntos de la superficie
    pts = _leer_vertices_superficie_from_dxf(path_superficie)

    # 3️⃣ Filtrar puntos dentro de los polígonos
    print("🔎 Filtrando puntos dentro de los contornos...")
    puntos_validos = []
    for x, y, z in pts:
        p = Point(x, y)
        if any(poly.contains(p) for poly in polygons):
            puntos_validos.append([x, y, z])

    puntos_validos = np.array(puntos_validos)
    print(f"   → {len(puntos_validos)} puntos encontrados dentro de los contornos.")

    # 4️⃣ Guardar resultados
    if len(puntos_validos) > 0:
        df = pd.DataFrame(puntos_validos, columns=["X", "Y", "Z"])
        df.to_csv(output_csv, index=False)
        print(f"💾 Guardado CSV: {output_csv}")
    else:
        print("⚠️ No se encontraron puntos dentro de los contornos.")
    print("✅ Proceso completado.")


if __name__ == "__main__":
    procesar_superficie_con_contornos(
        path_dxf_contornos="contornos_elevados.dxf",
        path_superficie="superficie.dxf",
        capa_llenos="lleno",
        output_csv="superficie_recortada.csv"
    )

