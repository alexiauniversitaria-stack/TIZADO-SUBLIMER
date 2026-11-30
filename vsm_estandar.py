"""
Módulos de VSM y trabajo estandarizado del DSS de tizado · SUBLIMER (versión 1.2).
No modifica el motor de cálculo (tizado.py): solo usa sus resultados.

Respaldo en el estado del arte (Capítulo II de la tesis):
- Panel VSM: implementación del VSM en una PYME de confección peruana (Bonifaz et al., 2024);
  cajas de datos e indicadores por proceso (Magnus, 2023); priorización de desperdicios con
  Pareto (Bizuneh & Omer, 2024); comparación del estado actual y futuro para verificar
  mejoras (Aziz et al., 2024; Hoque et al., 2025); retroalimentación de residuos (Nascimento et al., 2022).
- Hoja de trabajo estandarizado y registro: modelo de estandarización en el área de corte
  (Huerta-Palacios et al., 2023; Alanya et al., 2024); estandarizar los parámetros del tizado
  y del extendido (Arafat et al., 2026); verificaciones a prueba de error (Vergara et al., 2025);
  trabajo estándar definido por un modelo de optimización (Borsato Pinhão et al., 2022).
"""
import os
import re
import unicodedata
import html
import datetime as dt
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon

LINEA_BASE = 38.49         # merma de la línea base (% de la tela utilizada, 82 órdenes de mayo a octubre de 2026)
META_MERMA = round(LINEA_BASE * 0.85, 2)   # meta del proyecto: reducir la merma en 15 % (32.72 %)
META_ADHERENCIA = 90.0     # adherencia mínima al estándar (%), sección 3.4

# ============================================================================ 1. PANEL VSM
def _num(s):
    return pd.to_numeric(s, errors='coerce')


def leer_registro_ordenes(archivo):
    """Lee el registro de órdenes de la empresa (Excel, hoja 'Hoja1', o CSV con las mismas columnas).
    Devuelve una tabla con una fila por orden y columnas normalizadas."""
    nombre = getattr(archivo, 'name', str(archivo)).lower()
    if nombre.endswith('.csv'):
        df = pd.read_csv(archivo)
    else:
        df = pd.read_excel(archivo, sheet_name='Hoja1', header=1)
    df.columns = [str(c).strip() for c in df.columns]
    req = {'ORDEN': 'orden', 'MODELO': 'modelo', 'N° TALLAS DISTINTAS': 'n_tallas',
           'UNIDADES TOTALES': 'pantalones', 'TELA UTILIZADA (m)': 'tela_m', 'TELA UTILIZADA (kg)': 'tela_kg',
           'DESPERDICIO (m)': 'merma_m', 'MERMA (kg)': 'merma_kg', 'COSTO DE LA MERMA (S/)': 'merma_soles'}
    faltan = [c for c in req if c not in df.columns]
    if faltan:
        raise ValueError('Al registro le faltan estas columnas: ' + ', '.join(faltan))
    out = df[list(req) + (['MES'] if 'MES' in df.columns else [])].rename(columns={**req, 'MES': 'mes'})
    out = out[out['orden'].astype(str).str.match(r'^[A-Za-z]{2}-\d')]      # solo filas de órdenes (sin totales)
    for c in ['n_tallas', 'pantalones', 'tela_m', 'tela_kg', 'merma_m', 'merma_kg', 'merma_soles']:
        out[c] = _num(out[c])
    out = out.dropna(subset=['tela_m', 'merma_m'])
    out['merma_pct'] = 100 * out['merma_m'] / out['tela_m']
    return out.reset_index(drop=True)


def leer_causas(archivo):
    """Lee la hoja 'Merma por causa' (kg por causa y costo por kg). Devuelve kg y S/ por causa."""
    nombre = getattr(archivo, 'name', str(archivo)).lower()
    if nombre.endswith('.csv'):
        return None
    if hasattr(archivo, 'seek'):
        archivo.seek(0)
    try:
        c = pd.read_excel(archivo, sheet_name='Merma por causa')
    except ValueError:
        return None
    cols = [x for x in c.columns if str(x).endswith('(kg)') and not str(x).startswith('MERMA TOTAL')]
    c = c[c['ORDEN'].astype(str).str.match(r'^[A-Za-z]{2}-\d')]
    costo = _num(c['COSTO X KG']) if 'COSTO X KG' in c else None
    filas = []
    for col in cols:
        kg = _num(c[col])
        filas.append(dict(causa=str(col).replace(' (kg)', ''), kg=kg.sum(),
                          soles=(kg * costo).sum() if costo is not None else float('nan')))
    return pd.DataFrame(filas)


def pareto(causas):
    """Ordena las causas, calcula el % y el % acumulado y marca la clase A (hasta el 80 % acumulado)."""
    p = causas.sort_values('kg', ascending=False).reset_index(drop=True)
    p['porcentaje'] = 100 * p['kg'] / p['kg'].sum()
    p['acumulado'] = p['porcentaje'].cumsum()
    p['clase'] = ['A (vital)' if (i == 0 or p['acumulado'].iloc[i - 1] < 80) else 'B (trivial)' for i in range(len(p))]
    return p


def linea_base(reg):
    """Indicadores del estado actual (ponderados por metros de tela)."""
    tot = dict(ordenes=len(reg), pantalones=reg['pantalones'].sum(), tela_m=reg['tela_m'].sum(),
               tela_kg=reg['tela_kg'].sum(), merma_m=reg['merma_m'].sum(), merma_kg=reg['merma_kg'].sum(),
               merma_soles=reg['merma_soles'].sum())
    tot['merma_pct'] = 100 * tot['merma_m'] / tot['tela_m']
    tot['tela_m_por_pantalon'] = tot['tela_m'] / tot['pantalones']
    grupo = pd.cut(reg['n_tallas'], [0, 2, 6, 100], labels=['1 a 2 tallas', '3 a 6 tallas', '7 o más tallas'])
    por_tallas = reg.groupby(grupo, observed=True).apply(
        lambda g: pd.Series(dict(ordenes=int(len(g)), merma_pct=100 * g['merma_m'].sum() / g['tela_m'].sum()))).reset_index()
    por_tallas.columns = ['Tallas por orden', 'Órdenes', 'Merma (%)']
    por_tallas['Órdenes'] = por_tallas['Órdenes'].astype(int)
    por_modelo = reg.groupby('modelo').apply(
        lambda g: pd.Series(dict(ordenes=int(len(g)), merma_pct=100 * g['merma_m'].sum() / g['tela_m'].sum(),
                                 merma_kg=g['merma_kg'].sum()))).reset_index()
    por_modelo.columns = ['Modelo', 'Órdenes', 'Merma (%)', 'Merma (kg)']
    por_modelo['Órdenes'] = por_modelo['Órdenes'].astype(int)
    return tot, por_tallas, por_modelo


def leer_procesos(ruta='config/vsm_procesos.csv'):
    """Cajas de datos del VSM (tiempos medidos en planta). Las celdas vacías se muestran como 'sin dato'."""
    if not os.path.exists(ruta):
        return pd.DataFrame(columns=['proceso', 'tiempo_ciclo_min', 'tiempo_preparacion_min',
                                     'espera_h', 'operarios', 'inventario_unid', 'fuente'])
    return pd.read_csv(ruta)


def _fmt(v, suf=''):
    return 'sin dato' if pd.isna(v) else f'{v:g}{suf}'


def figura_vsm(procesos, merma_actual=None, merma_futura=None, titulo='Mapa del flujo de valor del área de corte'):
    """Dibuja un VSM simplificado: procesos, cajas de datos, merma y línea de tiempo.
    merma_actual / merma_futura: % de merma del estado actual y del proyectado (opcional)."""
    n = max(len(procesos), 1)
    fig, ax = plt.subplots(figsize=(2.6 * n + 1, 4.6))
    ax.set_xlim(0, 2.6 * n + 1); ax.set_ylim(0, 6); ax.axis('off')
    ax.set_title(titulo, fontsize=11, loc='left')
    lt_espera, lt_valor = 0.0, 0.0
    for i, (_, p) in enumerate(procesos.iterrows()):
        x = 0.6 + 2.6 * i
        es_corte = str(p['proceso']).lower() in ('tizado', 'extendido', 'corte')
        ax.add_patch(FancyBboxPatch((x, 3.6), 2.0, 0.9, boxstyle='round,pad=0.02',
                                    fc='#DCE6F2' if es_corte else '#F2F2F2', ec='#404040'))
        ax.text(x + 1.0, 4.05, str(p['proceso']), ha='center', va='center', fontsize=9, weight='bold')
        caja = (f"TC: {_fmt(p['tiempo_ciclo_min'], ' min')}\nTP: {_fmt(p['tiempo_preparacion_min'], ' min')}\n"
                f"Operarios: {_fmt(p['operarios'])}")
        ax.add_patch(FancyBboxPatch((x, 2.2), 2.0, 1.2, boxstyle='square,pad=0.0', fc='white', ec='#808080'))
        ax.text(x + 0.08, 3.3, caja, ha='left', va='top', fontsize=7.5)
        if i < n - 1:
            ax.annotate('', xy=(x + 2.55, 4.05), xytext=(x + 2.05, 4.05),
                        arrowprops=dict(arrowstyle='->', color='#404040'))
            ax.add_patch(Polygon([[x + 2.3, 5.0], [x + 2.15, 4.7], [x + 2.45, 4.7]], fc='#FFE699', ec='#7F6000'))
            ax.text(x + 2.3, 5.12, f"{_fmt(procesos.iloc[i + 1]['inventario_unid'])}", ha='center', fontsize=7)
        esp = p['espera_h'] if pd.notna(p['espera_h']) else 0
        tc = p['tiempo_ciclo_min'] if pd.notna(p['tiempo_ciclo_min']) else 0
        lt_espera += esp; lt_valor += tc
        ax.plot([x, x + 2.0], [1.3, 1.3], color='#404040'); ax.plot([x + 2.0, x + 2.0], [1.3, 0.9], color='#404040')
        ax.plot([x + 2.0, x + 2.6], [0.9, 0.9], color='#404040')
        ax.text(x + 1.0, 1.42, _fmt(p['espera_h'], ' h'), ha='center', fontsize=7.5)
        ax.text(x + 2.3, 0.6, _fmt(p['tiempo_ciclo_min'], ' min'), ha='center', fontsize=7.5)
    if merma_actual is not None:
        txt = f'Merma actual: {merma_actual:.2f} %'
        if merma_futura is not None:
            txt += f'   ·   Estado futuro proyectado: {merma_futura:.2f} %   ·   Meta: ≤ {META_MERMA:.2f} %'
        ax.text(0.6, 5.65, txt, fontsize=9, color='#7F0000')
    completos = procesos[['espera_h', 'tiempo_ciclo_min']].notna().all().all() and len(procesos) > 0
    ax.text(0.6, 0.1, (f'Lead time ≈ {lt_espera:g} h de espera + {lt_valor:g} min de proceso' if completos
                       else 'Lead time: falta completar los tiempos en config/vsm_procesos.csv'), fontsize=8)
    fig.tight_layout()
    return fig


def evaluar_ciclo(registro):
    """Retroalimentación al VSM (sección 3.4): compara la merma medida y la adherencia con sus metas."""
    if registro is None or len(registro) == 0:
        return None
    r = dict(ordenes=len(registro), adherencia=registro['adherencia_pct'].mean(),
             merma_total=registro['MT_pct'].mean(), merma_ejecucion=registro['ME_pct'].mean())
    causas = []
    if r['merma_total'] > META_MERMA:
        causas.append(f"La merma medida ({r['merma_total']:.1f} %) supera la meta ({META_MERMA:.2f} %, 15 % menos que la línea base).")
    if r['adherencia'] < META_ADHERENCIA:
        causas.append(f"La adherencia al estándar ({r['adherencia']:.0f} %) es menor que {META_ADHERENCIA:.0f} %.")
    r['iniciar_ciclo'] = bool(causas)
    r['mensajes'] = causas or ['Merma y adherencia dentro de las metas: mantener el estándar.']
    return r


# ============================================================================ 2. HOJA DE TRABAJO ESTANDARIZADO
CARGO_CORTE = 'Encargado de corte'
CARGO_EXT = 'Operario de extendido'
CARGO_JEFE = 'Jefe de producción'


def hoja_trabajo(ctx, res, P, ancho_bruto, piezas_por_talla):
    """Genera la hoja de trabajo estandarizado (HTE) de una orden a partir del plan de corte del DSS.
    ctx: contexto de la orden; res: resultado del escenario elegido; piezas_por_talla: {talla: n.º de piezas por tizado}."""
    W = ctx['W']
    G = res['grupos']
    tend = '; '.join(f"{r.grupo}: talla {r.talla_tizado}, {r.capas} capas × {r.pantalones_por_capa} pant./capa, "
                     f"largo {r.largo_tizado_m:.2f} m" for r in G.itertuples())
    pasos = [
        dict(actividad='Recibir la orden y la tela', detalle=f"Orden de {sum(ctx['orden'].values())} pantalones, "
             f"modelo {ctx['modelo']}, tela {ctx['tela']}.", punto_clave='La orden coincide con el plan de corte impreso.',
             responsable=CARGO_JEFE),
        dict(actividad='Medir el ancho del rollo', detalle=f"Ancho bruto usado por el DSS: {ancho_bruto:.1f} cm; ancho útil W = {W:.1f} cm "
             f"(se descuentan {P['perdida_ancho_cm']:g} cm de bordes).",
             punto_clave=f"REGLA: si el ancho útil medido es menor que {W:.1f} cm, no cortar; actualizar el ancho en el DSS y recalcular.",
             responsable=CARGO_CORTE),
        dict(actividad='Verificar los moldes', detalle='Piezas por tizado: ' + ', '.join(f'talla {s}: {n}' for s, n in piezas_por_talla.items()) + '.',
             punto_clave='Están todas las piezas de cada talla y sus medidas coinciden con la ficha.', responsable=CARGO_CORTE),
        dict(actividad='Extender la tela', detalle=tend + f". Largo de mesa disponible: {P['largo_mesa_cm']:g} cm.",
             punto_clave='Orillo alineado con el borde de referencia de la mesa; tensión uniforme; número de capas exacto.',
             responsable=CARGO_EXT),
        dict(actividad='Colocar la plantilla', detalle='Usar la plantilla del DSS de cada talla (impresa a escala o proyectada).',
             punto_clave='El origen de la plantilla coincide con el origen marcado en la mesa.', responsable=CARGO_CORTE),
        dict(actividad='Marcar los moldes', detalle='Ubicar cada molde en la posición y orientación indicadas en la plantilla.',
             punto_clave='Cada pieza respeta el sentido del hilo indicado; ninguna pieza queda fuera del ancho útil.',
             responsable=CARGO_CORTE),
        dict(actividad='Cortar', detalle='Cortar por tendido, en el orden de la tabla de tendidos.',
             punto_clave='Se cortan los tendidos completos; las piezas se separan e identifican por talla.', responsable=CARGO_CORTE),
        dict(actividad='Clasificar y pesar los retazos', detalle='Separar en 4 grupos: orillo, extremos y empalmes, defectos e interiores; pesar cada grupo.',
             punto_clave='Los pesos se anotan en el registro de ejecución del DSS (pestaña Registro).', responsable=CARGO_CORTE),
    ]
    for i, p in enumerate(pasos, 1):
        p['n'] = i
        p['tiempo_estandar_min'] = ''          # se completa con la toma de tiempos en planta
    return pd.DataFrame(pasos)[['n', 'actividad', 'detalle', 'punto_clave', 'responsable', 'tiempo_estandar_min']]


def lista_verificacion(hte):
    """Lista de verificación para la auditoría: un ítem por punto clave de la HTE."""
    return [f"{r.n}. {r.actividad}: {r.punto_clave}" for r in hte.itertuples()]


def hte_html(hte, ctx, tabla_tendidos, fecha=None):
    """Versión imprimible (HTML) de la HTE, para abrir en el navegador e imprimir o guardar como PDF."""
    fecha = fecha or dt.date.today().isoformat()
    e = html.escape
    filas = ''.join(f"<tr><td>{r.n}</td><td><b>{e(r.actividad)}</b><br>{e(r.detalle)}</td><td>{e(r.punto_clave)}</td>"
                    f"<td>{e(r.responsable)}</td><td>{e(str(r.tiempo_estandar_min)) or '&nbsp;'}</td><td>&#9744;</td></tr>"
                    for r in hte.itertuples())
    tend = tabla_tendidos.to_html(index=False, border=0)
    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>Hoja de trabajo estandarizado</title>
<style>body{{font-family:Arial,sans-serif;font-size:11px;margin:18px}}h1{{font-size:16px;margin:0}}
table{{border-collapse:collapse;width:100%;margin-top:8px}}td,th{{border:1px solid #808080;padding:4px;vertical-align:top}}
th{{background:#D9E2F3}}.meta td{{border:none;padding:2px 8px 2px 0}}</style></head><body>
<h1>Hoja de trabajo estandarizado · Tizado, extendido y corte</h1>
<table class="meta"><tr><td><b>Modelo:</b> {e(ctx['modelo'])}</td><td><b>Tela:</b> {e(ctx['tela'])}</td>
<td><b>Ancho útil W:</b> {ctx['W']:.1f} cm</td><td><b>Fecha:</b> {fecha}</td></tr>
<tr><td colspan="4"><b>Pantalones por talla:</b> {e(', '.join(f'{s}: {q}' for s, q in ctx['orden'].items() if q > 0))}</td></tr></table>
<h3>Tendidos</h3>{tend}
<h3>Secuencia de trabajo</h3>
<table><tr><th>N.º</th><th>Actividad</th><th>Punto clave</th><th>Responsable</th><th>Tiempo estándar (min)</th><th>Cumple</th></tr>{filas}</table>
<p>Responsable de la orden: ____________________ &nbsp;&nbsp; Auditor: ____________________</p>
</body></html>"""


# ============================================================================ 3. REGISTRO DE EJECUCIÓN
COLUMNAS_REGISTRO = ['fecha', 'orden', 'modelo', 'responsable', 'auditor', 'items_cumplidos', 'items_total',
                     'adherencia_pct', 'tela_tendida_kg', 'orillo_kg', 'extremos_kg', 'defectos_kg', 'interiores_kg',
                     'MP_pct', 'MT_pct', 'MI_pct', 'ME_pct', 'interiores_pct', 'observaciones']


def evaluar_ejecucion(tela_kg, orillo, extremos, defectos, interiores, MP_pct, cumplidos, total):
    """Protocolo de la sección 3.2.1: MT = retazos / tela tendida; MI = orillo + defectos;
    MP = merma de planificación calculada por el DSS; ME = MT − MI − MP."""
    if tela_kg <= 0:
        raise ValueError('El peso de la tela tendida debe ser mayor que cero.')
    if min(orillo, extremos, defectos, interiores) < 0:
        raise ValueError('Los pesos no pueden ser negativos.')
    if orillo + extremos + defectos + interiores <= 0:
        raise ValueError('Ingresen el peso de al menos un grupo de retazos.')
    if orillo + extremos + defectos + interiores >= tela_kg:
        raise ValueError('El peso de los retazos no puede ser igual o mayor que el de la tela tendida.')
    MT = 100 * (orillo + extremos + defectos + interiores) / tela_kg
    MI = 100 * (orillo + defectos) / tela_kg
    ME = MT - MI - MP_pct
    r = dict(adherencia_pct=100 * cumplidos / total if total else float('nan'), MT_pct=MT, MI_pct=MI,
             MP_pct=MP_pct, ME_pct=ME, interiores_pct=100 * interiores / tela_kg)
    avisos = []
    if r['interiores_pct'] > MP_pct:
        avisos.append('Los retazos interiores superan la merma de planificación calculada: hay pérdida por '
                      'posicionamiento de los moldes (se registra como merma de ejecución).')
    if ME < 0:
        avisos.append('La merma de ejecución salió negativa: revisar los pesos o la clasificación de los retazos.')
    r['avisos'] = avisos
    return r


def cargar_registro(ruta='datos/registro_ejecucion.csv'):
    if os.path.exists(ruta):
        return pd.read_csv(ruta)
    return pd.DataFrame(columns=COLUMNAS_REGISTRO)


def guardar_registro(df, ruta='datos/registro_ejecucion.csv'):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    df.to_csv(ruta, index=False)


# ============================================================================ 4. BIBLIOTECA DE TIZADOS ESTÁNDAR
def clave_tizado(modelo, talla, W, k):
    """Identificador de un tizado estándar: modelo, talla, ancho útil y pantalones por capa (sección 3.4)."""
    base = unicodedata.normalize('NFKD', modelo).encode('ascii', 'ignore').decode().lower()
    base = re.sub(r'[^a-z0-9]+', '_', base).strip('_')
    return f'{base}_t{talla}_W{W:.1f}_k{k}'


def guardar_en_biblioteca(modelo, W, tizados, K_talla, carpeta='biblioteca'):
    os.makedirs(carpeta, exist_ok=True)
    idx_ruta = os.path.join(carpeta, 'indice.csv')
    idx = pd.read_csv(idx_ruta) if os.path.exists(idx_ruta) else pd.DataFrame()
    nuevas = []
    for s, tzd in tizados.items():
        clave = clave_tizado(modelo, s, W, K_talla[s])
        with open(os.path.join(carpeta, clave + '.png'), 'wb') as f:
            f.write(tzd['png'])
        nuevas.append(dict(clave=clave, modelo=modelo, talla=s, ancho_util_cm=round(W, 1), pantalones_por_capa=K_talla[s],
                           largo_m=round(tzd['L'] / 100, 3), fecha=dt.date.today().isoformat()))
    idx = pd.concat([idx, pd.DataFrame(nuevas)], ignore_index=True).drop_duplicates('clave', keep='last')
    idx.to_csv(idx_ruta, index=False)
    return idx
