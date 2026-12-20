# El Observador IA — actualización del prototipo

Base: archivo GitHub del commit e916f4959d205fbe14f4ebedae39928a7b561032.
Se conserva la arquitectura FastAPI, Groq, Tavily, el diseño gráfico y los módulos.
No se hicieron commits, push ni peticiones reales a Groq/Tavily.

## Qué cambió

- Investigación histórica universal con alcance HISTORY, búsqueda general sin
  filtro de publicaciones recientes, subconsultas diferenciadas, variantes
  bilingües y recuperación acotada de originales HTML/PDF. Se informa el estado
  de los proveedores. Las referencias académicas se solicitan al buscador;
  no hay conectores individuales para cada archivo o universidad.
- El verificador exige evidencia directa validada y consenso entre dos
  evaluaciones semánticas para aceptar una cita como respaldo o contradicción.
  Los documentos de contexto no determinan una clasificación. No se inventan
  respuestas para los casos Pedro Sánchez, Maduro o Granko Arteaga.
  Las URL sin afirmaciones extraíbles devuelven NO_VERIFICADA.
- Filtros de noticias: la interfaz usa /news/search para país, región, categoría
  y periodo; el motor aplica el periodo y comunica cobertura limitada.
  Las fechas registradas son fechas de publicación, no fechas del acontecimiento.
- Seguridad: identidad derivada de autenticación; sesiones separadas; herramientas
  privadas separadas de búsquedas externas; validación JSON; ocho ejecuciones
  como máximo por turno; descarga limitada; errores sanitizados.
- Pruebas: almacenamiento mutable temporal, token efímero para browser, runner
  sin conexiones externas de Python; nuevos casos de regresión. Se conserva
  la lectura del corpus filosófico real sin modificarlo.

## Resultados reproducibles aquí

Python 3.12.16 (el manifiesto original exige >=3.15; no se modificaron
pyproject.toml ni uv.lock). Dependencias disponibles del entorno, no equivalentes
a una instalación reproducida del lock. Node 24.24: comprobación de sintaxis
JavaScript aprobada. Python compileall aprobado.

Suite completa: 450 aprobadas, 26 fallidas (dependen del corpus filosófico
no incluido en el ZIP), 11 omitidas (Chromium no ejecutable), 3 advertencias.
Suite focalizada de seguridad, autenticación, investigación, fact-check y
propiedad: 243 aprobadas. Advertencias de Pydantic/pytest y AsyncMock.

No se validó el resultado real de las 3 afirmaciones ni se certificó seguridad
de producción. Pendiente comprobar Groq/Tavily con claves renovadas, recuperar
el corpus, ejecutar navegador real y validar PDF con documentos reales.
Consultar SECURITY.md para riesgos residuales. Dos evaluaciones con el mismo
modelo no son corroboración independiente de los hechos.

## Instalar sobre el repositorio de Codespaces

1. Hacer copia de seguridad local y confirmar que los cambios anteriores están
   guardados en Git. No publicar .env, data/ ni los ZIP.
2. Subir este ZIP al directorio del repositorio. Contiene los archivos de
   proyecto directamente en la raíz y excluye .git, .env, data, .venv y cachés.
3. En una terminal detener Uvicorn y ejecutar:

       cd /workspaces/python-helloJGBG
       unzip -o El-Observador-IA-actualizado.zip
       uv sync --extra dev
       uv run python run_tests_offline.py -q

   Mantener intactos .env y data/philosophy.csv. El archivo .env.example es solo
   una plantilla sin claves. Revocar y renovar cualquier clave o token expuesto
   anteriormente antes de ejecutar la aplicación.

4. Iniciar el servidor:

       uv run uvicorn api.app:app --host 0.0.0.0 --port 8000 --reload

5. Abrir el puerto 8000 (preferiblemente privado), recargar Ctrl+F5 y guardar
   el token propio X-API-Key en Configuración. No colocar allí la clave Groq
   ni Tavily. Las dos residen en el servidor.
6. Verificar historia de Venezuela, historia islámica y los filtros de noticias.
   Comprobar verificaciones contrastando los documentos manualmente. Si la
   cobertura no es suficiente, NO_VERIFICADA es la salida correcta.
7. Revisar git status y diff antes de guardar cambios. No hacer push
   automáticamente. No utilizar esta versión como servicio público hasta
   completar comprobaciones reales y de seguridad.
