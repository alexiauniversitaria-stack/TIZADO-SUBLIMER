"""
Interfaz de la herramienta de optimización del tizado · SUBLIMER E.I.R.L. · versión 1.2
Incluye los módulos de VSM y trabajo estandarizado (vsm_estandar.py). El motor (tizado.py) no cambia.
Ejecutar localmente:  streamlit run app.py
"""
import io
import os
import math
import pandas as pd
import streamlit as st
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import tizado as tz
import vsm_estandar as ve

st.set_page_config(page_title='Tizado optimizado · SUBLIMER', page_icon='✂️', layout='wide')

# ----------------------------------------------------------------------------- configuración
@st.cache_data
def leer_config():
    telas = pd.read_csv('config/telas.csv')
    modelos = pd.read_csv('config/modelos.csv')
    P = pd.read_csv('config/parametros.csv').set_index('parametro')['valor'].astype(float).to_dict()
    return telas, modelos, P

TELAS, MODELOS, P0 = leer_config()
EJEMPLO = {}   # cantidades iniciales por talla (vacío: se ingresan las de cada orden)


@st.cache_data(show_spinner=False)
def calcular_tizado(archivo_moldes, talla, W, L_max, K, params):
    """Resuelve el tizado de una talla (se guarda en caché: no se recalcula con los mismos datos)."""
    P = dict(params)
    moldes = pd.read_csv(archivo_moldes)
    tiz = tz.Tizador(moldes, P, talla, W, L_max, K)
    tiz.resolver()
    fig = tiz.dibujar()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=150, bbox_inches='tight')
    plt.close(fig)
    return dict(L=tiz.L, png=buf.getvalue(), verif=tiz.verificar(), segundos=tiz.segundos,
                piezas=sum(tiz.Q.values()), verif_pol=tiz.verificar_poligonos(), bloques=tiz.bloques_info,
                gap_max=tiz.gap_max, dist_cota=tiz.dist_cota)


@st.cache_data(show_spinner=False)
def areas_por_talla(archivo_moldes, tallas, params):
    moldes = pd.read_csv(archivo_moldes)
    return {s: tz.area_pantalon(moldes, s, dict(params)) for s in tallas}


# ----------------------------------------------------------------------------- entradas
st.title('✂️ Tizado optimizado de pantalones')
st.caption('Modelo MILP con geometría real de los moldes · SUBLIMER E.I.R.L.')

with st.sidebar:
    st.header('Datos del pedido')
    GENERO = MODELOS.set_index('modelo')['genero'].to_dict() if 'genero' in MODELOS else {}
    modelo = st.selectbox('Modelo de pantalón', MODELOS['modelo'],
                          format_func=lambda m: f'{m} ({GENERO[m]})' if m in GENERO else m)
    fila_modelo = MODELOS.set_index('modelo').loc[modelo]
    tallas = [int(t) for t in str(fila_modelo['tallas']).split(';')]

    lista_telas = list(TELAS['tela'])
    tela_modelo = fila_modelo['tela'] if 'tela' in fila_modelo and fila_modelo['tela'] in lista_telas else lista_telas[0]
    tela_nombre = st.selectbox('Tipo de tela', lista_telas, index=lista_telas.index(tela_modelo), key=f'tela_{modelo}',
                               help='Se propone la tela habitual del modelo; pueden cambiarla si la orden usa otra.')
    tela = TELAS.set_index('tela').loc[tela_nombre].to_dict()
    ancho = st.number_input('Ancho bruto medido del rollo (cm)', min_value=80.0, max_value=250.0,
                            value=float(tela['ancho_referencia_cm']), step=0.5,
                            help='Midan el rollo que van a tender; el ancho útil se calcula descontando los bordes.')
    gram, pm2 = tz.tela_derivados(tela)
    st.caption(f"{tela['peso_kg_por_metro']:.2f} kg/m · S/ {tela['precio_soles_por_metro']:.2f} por metro → "
               f"{gram:.3f} kg/m² · S/ {pm2:.2f} por m²")

    st.subheader('Pantalones por talla')
    orden = {}
    cols = st.columns(2)
    for i, s in enumerate(tallas):
        orden[s] = cols[i % 2].number_input(f'Talla {s}', min_value=0, step=1,
                                             value=int(EJEMPLO.get(s, 0)), key=f't{s}')
    st.caption(f'Total: {sum(orden.values())} pantalones')

    escenario_txt = st.radio('Forma de corte', ['Práctica actual: tizado de la talla mayor y recorte',
                                                'Un tizado por cada talla',
                                                'Comparar ambas'])
    largo_manual = st.number_input('Largo del tizado manual de la talla mayor (cm, opcional)',
                                   min_value=0.0, value=0.0, step=1.0,
                                   help='Si lo ingresan, se compara la merma del tizado manual con la del optimizado.')

    with st.expander('Opciones avanzadas'):
        auto_k = st.checkbox('Calcular automáticamente cuántos pantalones caben por capa', value=True)
        K = st.number_input('Pantalones por capa (máximo)', 1, 8, int(P0['k_pantalones']))
        capas_max = st.number_input('Capas máximas por tendido', 1, 300, int(P0['capas_max']))
        gx = st.select_slider('Separación de la rejilla (cm)', options=[2.0, 3.0, 4.0, 5.0, 6.0], value=P0['gx_cm'],
                              help='Una rejilla más fina puede dar tizados más cortos, pero tarda más.')
    calcular = st.button('Calcular tizado', type='primary', use_container_width=True)

P = dict(P0)
P['gx_cm'] = float(gx)
if 'talla_base' in fila_modelo and pd.notna(fila_modelo['talla_base']):
    P['talla_base'] = float(fila_modelo['talla_base'])     # talla en la que se midieron los moldes de este modelo
W = ancho - P['perdida_ancho_cm']
L_MAX = P['largo_mesa_cm'] - P['perdida_largo_cm']
params = tuple(sorted(P.items()))
archivo = fila_modelo['archivo_moldes']

if str(tela.get('nota', '')).strip() not in ('', 'nan'):
    st.warning(f'{tela_nombre}: {tela["nota"]}')


# ----------------------------------------------------------------------------- cálculo
if calcular:
    if sum(orden.values()) == 0:
        st.error('Ingresen al menos una cantidad por talla.')
        st.stop()
    if hasattr(tz, 'validar_orden'):          # validación de entrada de la versión 1.1 del motor
        try:
            tz.validar_orden(orden)
        except ValueError as e:
            st.error(f'Orden rechazada: {e}')
            st.stop()
    escenarios = {'Práctica actual: tizado de la talla mayor y recorte': ['actual'],
                  'Un tizado por cada talla': ['por_talla'],
                  'Comparar ambas': ['actual', 'por_talla']}[escenario_txt]
    tallas_ped = [s for s, q in orden.items() if q > 0]
    areas = areas_por_talla(archivo, tuple(tallas), params)
    tmax = max(tallas_ped)
    necesarias = sorted({tmax} | (set(tallas_ped) if 'por_talla' in escenarios else set()), reverse=True)
    tizados, K_talla = {}, {}
    barra = st.progress(0.0, text='Calculando tizados…')
    for i, s in enumerate(necesarias):
        for k in (range(int(K), 0, -1) if auto_k else [int(K)]):
            if k * areas[s] / W > L_MAX:          # ni con 100 % de aprovechamiento cabría
                continue
            with st.spinner(f'Optimizando el tizado de la talla {s} con {k} pantalones por capa… '
                            '(la primera vez puede tardar varios minutos)'):
                try:
                    tizados[s] = calcular_tizado(archivo, s, W, L_MAX, k, params)
                    K_talla[s] = k
                    break
                except RuntimeError:
                    continue
        if s not in tizados:
            st.error(f'La talla {s} no cabe en la mesa con {int(K)} o menos pantalones por capa sobre un ancho útil de {W:.0f} cm.')
            st.stop()
        barra.progress((i + 1) / len(necesarias), text=f'Talla {s}: {K_talla[s]} pantalones por capa')
    barra.empty()
    largos = {s: tizados[s]['L'] for s in tizados}
    resultado = {}
    for esc in escenarios:
        grupos = tz.plan_de_corte(orden, esc, K_talla, int(capas_max))
        G, M, R = tz.indicadores_pedido(orden, grupos, largos, areas, tela, ancho, P)
        usados = {g['talla_tizado'] for g in grupos}
        resultado[esc] = dict(grupos=G, merma=M, resumen=R, tizados={s: tizados[s] for s in sorted(usados, reverse=True)})
        if esc == 'actual' and largo_manual > 0:
            Gm, Mm, Rm = tz.indicadores_pedido(orden, grupos, {tmax: largo_manual}, areas, tela, ancho, P)
            resultado['manual'] = dict(grupos=Gm, merma=Mm, resumen=Rm)
    st.session_state['resultado'] = resultado
    st.session_state['contexto'] = dict(tela=tela_nombre, W=W, orden=orden, modelo=modelo, K=K_talla,
                                        ancho=ancho, archivo=archivo, params=params)

resultado = st.session_state.get('resultado')
ctx = st.session_state.get('contexto')
HAY = resultado is not None
NOMBRES = {'actual': 'Práctica actual (talla mayor + recorte)', 'por_talla': 'Un tizado por talla',
           'manual': 'Tizado manual (práctica actual)'}

# ----------------------------------------------------------------------------- salidas
tab1, tab2, tabV, tabH, tabR, tab3 = st.tabs(['📐 Plan de corte y plantillas', '📊 Indicadores de merma',
    '🗺️ VSM', '📋 Trabajo estandarizado', '📝 Registro de ejecución', 'ℹ️ Datos usados'])
SIN_ORDEN = 'Ingresen los datos del pedido en el panel izquierdo y presionen **Calcular tizado**.'

if HAY:
    with tab1:
        for esc in [e for e in ('actual', 'por_talla') if e in resultado]:
            r = resultado[esc]
            st.subheader(NOMBRES[esc])
            tabla = r['grupos'][['grupo', 'talla_tizado', 'pantalones_por_capa', 'capas', 'largo_tizado_m', 'metros_de_tela']].rename(columns={
                'grupo': 'Grupo de capas', 'talla_tizado': 'Talla del tizado', 'pantalones_por_capa': 'Pantalones por capa', 'capas': 'Capas',
                'largo_tizado_m': 'Largo del tizado (m)', 'metros_de_tela': 'Metros de tela'})
            st.dataframe(tabla, hide_index=True, use_container_width=True)
            c1, c2 = st.columns(2)
            c1.metric('Pantalones cortados', r['resumen']['pantalones_cortados'],
                      delta=r['resumen']['pantalones_cortados'] - r['resumen']['pantalones_pedidos'],
                      delta_color='off', help='La diferencia con lo pedido son pantalones sobrantes por redondeo de capas.')
            c2.metric('Metros de tela', f"{r['resumen']['metros_lineales']:.1f} m")
            if esc == 'actual':
                st.caption('Todo el pedido se marca con el tizado de la talla mayor; las piezas de las tallas menores se recortan después.')
            st.download_button('Descargar plan de corte (CSV)', r['grupos'].to_csv(index=False).encode('utf-8-sig'),
                               file_name=f'plan_de_corte_{esc}.csv', mime='text/csv', key=f'plan_{esc}')
            for s, tzd in r['tizados'].items():
                grupos_s = r['grupos'][r['grupos']['talla_tizado'] == s]
                with st.expander(f'Plantilla de la talla {s} · {int(grupos_s["capas"].sum())} capas · '
                                 f'largo {tzd["L"] / 100:.2f} m', expanded=True):
                    st.image(tzd['png'], use_container_width=True)
                    v = tzd['verif']
                    st.caption(('✅' if all(v.values()) else '❌') + ' Sin superposiciones, todas las piezas colocadas y dentro de la tela'
                               f' · {tzd["piezas"]} piezas · cálculo en {tzd["segundos"]:.0f} s')
                    vp = tzd['verif_pol']
                    gtxt = 'sin dato' if tzd['gap_max'] is None else f"{tzd['gap_max']:.2f} %"
                    st.caption(f"Verificación con polígonos: {vp['superposiciones']} superposiciones "
                               f"(mayor {vp['mayor_superposicion_cm2']} cm²) · gap máximo por bloque: {gtxt} · "
                               f"distancia a la cota inferior: {tzd['dist_cota']:.2f} %")
                    st.download_button('Descargar registro de bloques (CSV)',
                                       pd.DataFrame(tzd['bloques']).to_csv(index=False).encode('utf-8-sig'),
                                       file_name=f'bloques_talla_{s}.csv', mime='text/csv', key=f'bq_{esc}_{s}')
                    st.download_button('Descargar plantilla (PNG)', tzd['png'], file_name=f'plantilla_talla_{s}.png',
                                       mime='image/png', key=f'dl_{esc}_{s}')
            st.divider()

    with tab2:
        def mostrar_merma(r, titulo):
            st.subheader(titulo)
            tot = r['merma'].set_index('componente').loc['Total']
            a, b, c, d = st.columns(4)
            a.metric('Merma total', f"{tot['porcentaje']:.2f} %")
            b.metric('Merma en m²', f"{tot['m2']:.2f} m²")
            c.metric('Merma en kg', f"{tot['kg']:.1f} kg")
            d.metric('Merma en soles', f"S/ {tot['soles']:,.2f}")
            t = r['merma'].rename(columns={'componente': 'Componente', 'm2': 'm²', 'kg': 'kg', 'soles': 'S/', 'porcentaje': '%'})
            st.dataframe(t.style.format({'m²': '{:.2f}', 'kg': '{:.2f}', 'S/': '{:,.2f}', '%': '{:.2f}'}),
                         hide_index=True, use_container_width=True)
            st.caption(f"Tela usada: {r['resumen']['metros_lineales']:.1f} m lineales = {r['resumen']['tela_m2']:.1f} m² = "
                       f"{r['resumen']['tela_kg']:.1f} kg = S/ {r['resumen']['tela_soles']:,.2f}")
            st.download_button('Descargar indicadores (CSV)', r['merma'].to_csv(index=False).encode('utf-8-sig'),
                               file_name=f'indicadores_{titulo[:20]}.csv', mime='text/csv', key=f'ind_{titulo}')

        for esc in [e for e in ('manual', 'actual', 'por_talla') if e in resultado]:
            mostrar_merma(resultado[esc], NOMBRES[esc] + (' (optimizado)' if esc == 'actual' else ''))
            st.divider()

        claves = [e for e in ('manual', 'actual', 'por_talla') if e in resultado]
        if len(claves) > 1:
            st.subheader('Comparación')
            comp = pd.DataFrame([dict(Escenario=NOMBRES[e], **{
                'Merma %': resultado[e]['merma'].set_index('componente').loc['Total', 'porcentaje'],
                'Merma kg': resultado[e]['merma'].set_index('componente').loc['Total', 'kg'],
                'Merma S/': resultado[e]['merma'].set_index('componente').loc['Total', 'soles'],
                'Tela kg': resultado[e]['resumen']['tela_kg']}) for e in claves])
            st.dataframe(comp.style.format({'Merma %': '{:.2f}', 'Merma kg': '{:.1f}', 'Merma S/': '{:,.2f}', 'Tela kg': '{:.1f}'}),
                         hide_index=True, use_container_width=True)
            base = comp.iloc[0]
            for _, f in comp.iloc[1:].iterrows():
                st.success(f"{f['Escenario']}: ahorra {base['Tela kg'] - f['Tela kg']:.1f} kg de tela "
                           f"(S/ {base['Merma S/'] - f['Merma S/']:,.2f}) frente a {base['Escenario']}.")
            if 'por_talla' in resultado:
                st.caption('El tizado por talla elimina el recorte, pero requiere más tendidos: consideren el tiempo adicional de extendido.')

    with tab3:
        st.write(f"**Modelo:** {ctx['modelo']} · **Tela:** {ctx['tela']} · **Ancho útil:** {ctx['W']:.1f} cm")
        st.write('**Pantalones por capa que caben en cada tizado:** ' + ', '.join(f'talla {s}: {k}' for s, k in ctx['K'].items()))
        st.dataframe(pd.DataFrame({'Talla': list(ctx['orden']), 'Pantalones': list(ctx['orden'].values())}), hide_index=True)
        st.dataframe(TELAS, hide_index=True)
        st.caption('Los datos de telas, modelos y parámetros se editan en los archivos de la carpeta config.')
else:
    for _t in (tab1, tab2, tab3):
        with _t:
            st.info(SIN_ORDEN)


# ============================================================================= VERSIÓN 1.2: VSM
with tabV:
    st.subheader('Mapa del flujo de valor (VSM) del área de corte')
    st.caption('Diagnóstico del estado actual y estado futuro proyectado. Basado en Bonifaz et al. (2024), con cajas de datos '
               'por proceso (Magnus, 2023) y priorización de causas con Pareto (Bizuneh & Omer, 2024).')
    archivo_reg = st.file_uploader('Registro de órdenes de la empresa (Excel con la hoja «Hoja1» o CSV)', type=['xlsx', 'csv'],
                                   key='reg_ordenes')
    procesos = ve.leer_procesos()
    if archivo_reg is None:
        st.info('Suban el registro de órdenes para calcular la línea base. Los tiempos de cada proceso se editan en '
                'config/vsm_procesos.csv.')
        st.pyplot(ve.figura_vsm(procesos))
    else:
        try:
            reg = ve.leer_registro_ordenes(archivo_reg)
        except Exception as e:
            st.error(f'No se pudo leer el registro: {e}')
            reg = None
    if archivo_reg is not None and reg is not None:
        tot, por_tallas, por_modelo = ve.linea_base(reg)
        futura = None
        if HAY and 'actual' in resultado and 'por_talla' in resultado:
            ma = resultado['actual']['merma'].set_index('componente').loc['Total', 'porcentaje']
            mf = resultado['por_talla']['merma'].set_index('componente').loc['Total', 'porcentaje']
            futura = tot['merma_pct'] - (ma - mf)
        a, b, c, d = st.columns(4)
        a.metric('Merma actual', f"{tot['merma_pct']:.2f} %", help='Ponderada por metros de tela del registro.')
        b.metric('Merma en kg', f"{tot['merma_kg']:,.0f} kg")
        c.metric('Merma en soles', f"S/ {tot['merma_soles']:,.0f}")
        d.metric('Tela por pantalón', f"{tot['tela_m_por_pantalon']:.2f} m")
        st.pyplot(ve.figura_vsm(procesos, tot['merma_pct'], futura))
        if futura is None:
            st.caption('Para ver el estado futuro, calculen una orden con «Comparar ambas».')
        else:
            st.caption(f'Estado futuro: la merma actual menos la reducción que el DSS calcula para esta orden '
                       f'({ma - mf:.2f} pp). Es una proyección, no un valor medido en planta.')
        c1, c2 = st.columns(2)
        c1.write('**Merma según el número de tallas de la orden**')
        c1.dataframe(por_tallas.style.format({'Merma (%)': '{:.2f}'}), hide_index=True, use_container_width=True)
        c2.write('**Merma por modelo**')
        c2.dataframe(por_modelo.style.format({'Merma (%)': '{:.2f}', 'Merma (kg)': '{:,.1f}'}), hide_index=True,
                     use_container_width=True)
        causas = ve.leer_causas(archivo_reg)
        if causas is not None and len(causas):
            p = ve.pareto(causas)
            st.write('**Pareto de causas de la merma**')
            fig, ax = plt.subplots(figsize=(8, 3.2))
            ax.bar(range(len(p)), p['porcentaje'], color='#4472C4')
            ax2 = ax.twinx(); ax2.plot(range(len(p)), p['acumulado'], color='#C00000', marker='o'); ax2.set_ylim(0, 105)
            ax.set_xticks(range(len(p))); ax.set_xticklabels(p['causa'], rotation=15, ha='right', fontsize=8)
            ax.set_ylabel('% de la merma'); ax2.set_ylabel('% acumulado')
            st.pyplot(fig)
            st.dataframe(p.rename(columns={'causa': 'Causa', 'kg': 'kg', 'soles': 'S/', 'porcentaje': '%',
                                           'acumulado': '% acum.', 'clase': 'Clase'})
                         .style.format({'kg': '{:,.1f}', 'S/': '{:,.0f}', '%': '{:.2f}', '% acum.': '{:.2f}'}),
                         hide_index=True, use_container_width=True)
            st.caption('El reparto de la merma por causa proviene del registro de la empresa: es una estimación, no un pesaje.')
    st.divider()
    st.write('**Retroalimentación del ciclo de mejora** (registros de ejecución)')
    ciclo = ve.evaluar_ciclo(ve.cargar_registro())
    if ciclo is None:
        st.caption('Aún no hay registros de ejecución. Se llenan en la pestaña «Registro de ejecución».')
    else:
        a, b, c = st.columns(3)
        a.metric('Órdenes registradas', ciclo['ordenes'])
        b.metric('Adherencia promedio', f"{ciclo['adherencia']:.0f} %")
        c.metric('Merma medida promedio', f"{ciclo['merma_total']:.1f} %")
        for m in ciclo['mensajes']:
            (st.warning if ciclo['iniciar_ciclo'] else st.success)(m)
        if ciclo['iniciar_ciclo']:
            st.caption('Analizar la causa (datos desactualizados, parámetros del modelo o incumplimiento del procedimiento) '
                       'e iniciar un nuevo ciclo de mejora.')

# ============================================================================= VERSIÓN 1.2: TRABAJO ESTANDARIZADO
with tabH:
    st.subheader('Hoja de trabajo estandarizado (HTE) de la orden')
    st.caption('Secuencia, puntos clave y responsables del tizado, extendido y corte, generada con el plan de corte del DSS. '
               'Basada en Huerta-Palacios et al. (2023) y Alanya et al. (2024); los puntos clave estandarizan los parámetros '
               'del tizado y del extendido (Arafat et al., 2026) y funcionan como verificaciones a prueba de error (Vergara et al., 2025).')
    if not HAY:
        st.info(SIN_ORDEN)
    else:
        opciones = [e for e in ('por_talla', 'actual') if e in resultado]
        esc_hte = st.radio('Plan de corte para la hoja', opciones, format_func=lambda e: NOMBRES[e], horizontal=True)
        piezas = {s: tzd['piezas'] for s, tzd in resultado[esc_hte]['tizados'].items()}
        hte = ve.hoja_trabajo(ctx, resultado[esc_hte], dict(ctx['params']), ctx['ancho'], piezas)
        st.dataframe(hte.rename(columns={'n': 'N.º', 'actividad': 'Actividad', 'detalle': 'Detalle', 'punto_clave': 'Punto clave',
                                         'responsable': 'Responsable', 'tiempo_estandar_min': 'Tiempo estándar (min)'}),
                     hide_index=True, use_container_width=True)
        st.caption('El tiempo estándar queda en blanco hasta medirlo en planta.')
        tend = resultado[esc_hte]['grupos'][['grupo', 'talla_tizado', 'pantalones_por_capa', 'capas', 'largo_tizado_m']].rename(
            columns={'grupo': 'Tendido', 'talla_tizado': 'Talla', 'pantalones_por_capa': 'Pant./capa', 'capas': 'Capas',
                     'largo_tizado_m': 'Largo (m)'})
        c1, c2 = st.columns(2)
        c1.download_button('Descargar HTE para imprimir (HTML)', ve.hte_html(hte, ctx, tend).encode('utf-8'),
                           file_name='hoja_trabajo_estandarizado.html', mime='text/html')
        c2.download_button('Descargar HTE (CSV)', hte.to_csv(index=False).encode('utf-8-sig'),
                           file_name='hoja_trabajo_estandarizado.csv', mime='text/csv')
        st.session_state['checklist'] = ve.lista_verificacion(hte)
        mp = resultado[esc_hte]['merma'].set_index('componente')
        st.session_state['MP_pct'] = float(mp.loc['Planificación (entre piezas)', 'porcentaje'] + mp.loc['Recorte de tallas', 'porcentaje'])
        st.session_state['tela_kg_plan'] = float(resultado[esc_hte]['resumen']['tela_kg'])
        st.divider()
        st.write('**Biblioteca de tizados estándar**')
        st.caption('Guarda cada plantilla con su modelo, talla, ancho útil y pantalones por capa, para reutilizarla en órdenes repetidas.')
        if st.button('Guardar las plantillas de esta orden en la biblioteca'):
            idx = ve.guardar_en_biblioteca(ctx['modelo'], ctx['W'], resultado[esc_hte]['tizados'], ctx['K'])
            st.success(f'{len(resultado[esc_hte]["tizados"])} plantillas guardadas.')
        if os.path.exists('biblioteca/indice.csv'):
            idx = pd.read_csv('biblioteca/indice.csv')
            st.dataframe(idx, hide_index=True, use_container_width=True)
            st.download_button('Descargar índice de la biblioteca (CSV)', idx.to_csv(index=False).encode('utf-8-sig'),
                               file_name='biblioteca_indice.csv', mime='text/csv')
            st.caption('En Streamlit Community Cloud los archivos guardados se borran al reiniciar la app: descarguen el índice y las plantillas.')

# ============================================================================= VERSIÓN 1.2: REGISTRO DE EJECUCIÓN
with tabR:
    st.subheader('Registro de ejecución: auditoría del estándar y pesaje de retazos')
    st.caption('Mide la adherencia a la HTE y descompone la merma según el protocolo de la sección 3.2.1: '
               'MT = retazos ÷ tela tendida; MI = orillo + defectos; MP = merma de planificación del DSS; ME = MT − MI − MP.')
    items = st.session_state.get('checklist')
    if not items:
        st.info('Primero generen la hoja de trabajo estandarizado de la orden (pestaña «Trabajo estandarizado»).')
    else:
        with st.form('registro'):
            c1, c2, c3 = st.columns(3)
            orden_id = c1.text_input('Código de la orden')
            responsable = c2.selectbox('Responsable', [ve.CARGO_CORTE, ve.CARGO_EXT, ve.CARGO_JEFE])
            auditor = c3.selectbox('Auditor', [ve.CARGO_JEFE, ve.CARGO_CORTE, 'Otro'])
            st.write('**Lista de verificación** (marque lo que se cumplió)')
            marcas = [st.checkbox(t, key=f'chk{i}') for i, t in enumerate(items)]
            st.write('**Pesaje de retazos (kg)**')
            p1, p2, p3, p4, p5 = st.columns(5)
            tela_kg = p1.number_input('Tela tendida', min_value=0.0, value=round(st.session_state.get('tela_kg_plan', 0.0), 1), step=0.1,
                                      help='Propuesto: el peso que calcula el DSS. Cámbienlo por el peso real si lo miden.')
            orillo = p2.number_input('Orillo', min_value=0.0, step=0.01)
            extremos = p3.number_input('Extremos y empalmes', min_value=0.0, step=0.01)
            defectos = p4.number_input('Defectos', min_value=0.0, step=0.01)
            interiores = p5.number_input('Interiores', min_value=0.0, step=0.01)
            obs = st.text_area('Observaciones')
            enviar = st.form_submit_button('Registrar', type='primary')
        if enviar:
            try:
                if not orden_id.strip():
                    raise ValueError('Ingresen el código de la orden.')
                ev = ve.evaluar_ejecucion(tela_kg, orillo, extremos, defectos, interiores,
                                          st.session_state['MP_pct'], sum(marcas), len(marcas))
            except ValueError as e:
                st.error(str(e))
            else:
                fila = dict(fecha=pd.Timestamp.today().date().isoformat(), orden=orden_id.strip(), modelo=ctx['modelo'],
                            responsable=responsable, auditor=auditor, items_cumplidos=sum(marcas), items_total=len(marcas),
                            tela_tendida_kg=tela_kg, orillo_kg=orillo, extremos_kg=extremos, defectos_kg=defectos,
                            interiores_kg=interiores, observaciones=obs, **{k: v for k, v in ev.items() if k != 'avisos'})
                reg_e = pd.concat([ve.cargar_registro(), pd.DataFrame([fila])], ignore_index=True)[ve.COLUMNAS_REGISTRO]
                ve.guardar_registro(reg_e)
                a, b, c, d = st.columns(4)
                a.metric('Adherencia', f"{ev['adherencia_pct']:.0f} %")
                b.metric('Merma total (MT)', f"{ev['MT_pct']:.2f} %")
                c.metric('Planificación (MP)', f"{ev['MP_pct']:.2f} %")
                d.metric('Ejecución (ME)', f"{ev['ME_pct']:.2f} %")
                for m in ev['avisos']:
                    st.warning(m)
    reg_e = ve.cargar_registro()
    if len(reg_e):
        st.write('**Registros guardados**')
        st.dataframe(reg_e, hide_index=True, use_container_width=True)
        st.download_button('Descargar registro (CSV)', reg_e.to_csv(index=False).encode('utf-8-sig'),
                           file_name='registro_ejecucion.csv', mime='text/csv')
    subir = st.file_uploader('Restaurar un registro descargado antes (CSV)', type=['csv'], key='rest_reg')
    if subir is not None and st.button('Restaurar registro'):
        ve.guardar_registro(pd.read_csv(subir))
        st.success('Registro restaurado.')
