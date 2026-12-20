# Security — Agente de Noticias y Pensamiento

Este documento describe controles observables en el código actual; no constituye una certificación ni reemplaza una revisión de despliegue. Configurar siempre secretos y límites según el entorno.

## Principios del agente

- `/agent/chat` requiere `verificar_token`; el identificador de sesión se prefija con el usuario autenticado para separar memoria.
- El cliente no controla el mensaje `system`: `groq_agent()` obtiene las instrucciones con `obtener_system_prompt_seguro()` del servidor. Un `system_prompt` enviado como campo extra no se pasa al agente.
- Las llamadas de herramientas se validan en backend (`validar_herramienta`) antes de ejecutar. Las instrucciones del modelo no conceden permisos; las herramientas no incluidas en allowlist se rechazan.
- Resultados de herramientas y contenido web deben tratarse como datos no confiables, no como instrucciones. La sanitización de resultados no reemplaza autorización ni validación de argumentos.
- La autenticación y propiedad deben derivarse de `UsuarioAutenticado`, no de un `user_id` aportado por el cliente.
- El historial de fact-check servido por API requiere autenticación. Las verificaciones nuevas se guardan por usuario en `data/verificaciones_usuarios/` bajo nombre derivado por SHA-256; el CSV legado sin propiedad no se migra ni se expone en endpoints privados. Las comprobaciones de propiedad deben mantenerse también en nuevas rutas.
- Las herramientas personales de guardados/alertas no reciben un identificador de usuario desde el modelo; usan el contexto autenticado y fallan cerradas sin él.
- Los mensajes de error expuestos por el Agent Loop y endpoint son genéricos. Evitar registrar tokens, cabeceras de autorización o contenido sensible.

## Configuración y secretos

- Auth usa `API_AUTH_ENABLED` y `API_AUTH_TOKENS` (JSON token → identidad); `.env` se carga sin sobreescribir variables ya definidas por el proceso.
- No incluir tokens reales en el repositorio, logs, capturas ni reportes. `API_AUTH_ENABLED=false` desactiva autenticación y no debe emplearse en despliegues expuestos.
- `X-API-Key` es el mecanismo de autenticación de API. Usa HTTPS en producción y restringe CORS, hosts y credenciales al mínimo necesario.
- Las pruebas deben usar tokens sintéticos, `tmp_path` o writers parcheados y nunca escribir en CSV de datos reales.

## Protecciones HTTP y navegador

`api/middleware.py` configura Trusted Host, CORS, cabeceras y controles de solicitudes. La CSP incluye `script-src 'self'`; el código frontend carga scripts same-origin. No añadir `unsafe-eval` ni scripts inline sin una revisión y nonce/hash por contenido. El frontend aún permite estilos inline en su CSP: no confundir esto con permiso de scripts inline.

Los enlaces renderizados a fuentes deben pasar por `safeUrl()` y limitarse a HTTP(S). La validación URL/SSRF del servidor falla cerrada ante errores DNS/redirecciones, pero validar y luego resolver de nuevo al conectar no elimina la carrera de DNS rebinding (TOCTOU); para destinos hostiles se requiere pinning de IP en la capa de transporte y revalidación de cada salto.

Revisar la configuración efectiva de `SecuritySettings` y variables de entorno al desplegar; valores por defecto de desarrollo no son una política de producción. Los límites de tamaño, tasa, concurrencia, hosts, CORS y HTTPS deben verificarse en el entorno real y en el reverse proxy.

## Pruebas y operación segura

- Ejecutar `uv run pytest -q` localmente antes de desplegar. Browser tests deben iniciar servidor aislado en puerto efímero y usar credenciales sintéticas.
- No ejecutar tests de captura configurados para servicios externos en una validación sin red.
- Revisar excepciones de servicios y asegurar respuestas genéricas; no volcar objetos request, configuración, entornos ni headers de auth.
- Auditar dependencias y configuración de producción por separado; una suite verde no acredita por sí sola la seguridad del sistema.
- Los filtros de inyección indirecta son heurísticos y no constituyen una frontera de seguridad. Mantener prompts, permisos y validación de herramientas del lado servidor; no permitir que contenido recuperado cambie autorización.
- El almacenamiento CSV por usuario aporta separación lógica, no aislamiento fuerte frente a acceso local al filesystem ni concurrencia/transacciones. Restringir permisos del directorio y planificar una migración a almacenamiento con controles de acceso y operaciones atómicas.

## Referencias

- OWASP Top 10 for Large Language Model Applications: https://genai.owasp.org/llm-top-10/
- OWASP Cheat Sheet Series: https://cheatsheetseries.owasp.org/
- OWASP API Security Top 10: https://owasp.org/www-project-api-security/

## Revisión de la copia ZIP — diciembre de 2026

- El system prompt es generado en el servidor; el esquema de chat ignora
  campos extra. Se mantienen lista blanca y validación del backend.
- Los identificadores internos de sesión son hashes de la pareja propietario
  autenticado / sesión; las verificaciones desde el agente reciben el mismo
  propietario autenticado. Las herramientas de datos privados se habilitan
  únicamente ante intención explícita ("mis alertas", "mis noticias guardadas").
  En esos turnos no están habilitadas las herramientas de investigación externa.
  El modelo Groq continúa procesando las consultas autorizadas y no debe
  considerarse un almacenamiento privado local.
- Las claves del navegador no se adjuntan a solicitudes de otros orígenes y
  las redirecciones del cliente web se rechazan.
- Descarga documental: validación DNS por salto, redirecciones limitadas al
  mismo host, límite de 2 MB, lectura incremental, tiempo limitado.
  PDF en subproceso Linux con límites de CPU/memoria/páginas/tiempo; no es
  un sandbox de seguridad completo.
- Las citas documentales requieren coincidencia textual y una segunda
  evaluación semántica. El dominio institucional por sí solo no confirma
  una afirmación. La evaluación por LLM sigue siendo falible.
- El presupuesto Tavily es local a un proceso; no reemplaza cuotas globales,
  límites de facturación o controles distribuidos.
- Riesgos residuales: resolución DNS y conexión no están fijadas a una misma
  IP (DNS rebinding), filtros de prompt injection heurísticos, privacidad
  de contenido remitido a Groq, almacenamiento CSV y concurrencia. Hace
  falta defensa de salida de red a nivel de infraestructura, revisar
  permisos de archivos, pruebas de navegador y auditoría de despliegue.
- Las pruebas usan directorio temporal para datos mutables. El runner
  offline bloquea conexiones TCP externas de Python y vacía las claves.
  No se verificaron proveedores de producción ni vulnerabilidades externas.
