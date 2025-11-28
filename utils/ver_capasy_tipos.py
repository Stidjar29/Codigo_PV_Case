import ezdxf

path_dxf = "contornos_elevados.dxf"
nombre_capa = "lleno"

print(f"📂 Analizando archivo: {path_dxf}")
doc = ezdxf.readfile(path_dxf)
msp = doc.modelspace()

tipos = {}

for e in msp:
    try:
        capa = e.dxf.layer.lower()
    except Exception:
        continue
    if capa != nombre_capa.lower():
        continue

    tipo = e.dxftype()
    tipos[tipo] = tipos.get(tipo, 0) + 1

if tipos:
    print(f"🔎 Tipos de entidades en la capa '{nombre_capa}':")
    for t, c in tipos.items():
        print(f"   • {t}: {c} entidades")
else:
    print(f"⚠️ No se encontraron entidades en la capa '{nombre_capa}'.")