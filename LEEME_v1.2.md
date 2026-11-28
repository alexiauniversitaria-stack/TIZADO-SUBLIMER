# DSS de tizado · SUBLIMER · versión 1.2

Agrega a la interfaz tres módulos: **VSM**, **Trabajo estandarizado** y **Registro de ejecución**.
El motor de cálculo (`tizado.py`) **no cambia**: conserven su versión 1.1.

## Qué archivos subir a GitHub (reemplazar o agregar)
| Archivo | Acción |
|---|---|
| `app.py` | Reemplazar el actual |
| `vsm_estandar.py` | Agregar (nuevo), junto a `app.py` |
| `requirements.txt` | Reemplazar (agrega `openpyxl`, para leer el Excel de órdenes) |
| `config/vsm_procesos.csv` | Agregar dentro de la carpeta `config` |

No toquen `tizado.py`, ni `config/telas.csv`, `config/modelos.csv`, `config/parametros.csv`, ni la carpeta `moldes`.

## Pestañas nuevas
- **🗺️ VSM:** suban el Excel de órdenes (hoja «Hoja1» y, si existe, «Merma por causa»). Muestra la merma actual, el Pareto, la merma por tallas y por modelo, y el mapa con las cajas de datos. Si calculan una orden con «Comparar ambas», muestra también el estado futuro proyectado.
- **📋 Trabajo estandarizado:** después de calcular una orden, genera la hoja de trabajo estandarizado (HTE). Se descarga en HTML para imprimir (abrir en el navegador → Imprimir → Guardar como PDF). Aquí también se guardan las plantillas en la biblioteca de tizados.
- **📝 Registro de ejecución:** lista de verificación y pesaje de retazos (orillo, extremos y empalmes, defectos e interiores). Calcula la adherencia y la merma total, inherente, de planificación y de ejecución.

## Completar los tiempos del VSM
Editar `config/vsm_procesos.csv` en GitHub (ícono del lápiz) con los tiempos medidos en planta: tiempo de ciclo (min), preparación (min), espera (h), operarios e inventario. Las celdas vacías aparecen como «sin dato».

## Importante
En Streamlit Community Cloud, el registro y la biblioteca se **borran cuando la app se reinicia**. Después de registrar, usen **Descargar registro (CSV)**. Para continuar otro día, súbanlo con **Restaurar registro**.
