# AI Delivery Mobile

Cliente móvil Next.js del plan de AI Delivery Control Plane. Ofrece inicio de
sesión, seguimiento SSE, aprobaciones, búsqueda de knowledge y selección de
modelo por agente. Los cambios de modelo afectan a la configuración compartida.

```powershell
cd mobile-web
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Abre `http://localhost:3000`. La variable `NEXT_PUBLIC_API_URL` se lee en el
servidor Next.js y debe terminar en `/api/v1`. Solo se permite HTTP para
localhost; para otros hosts utiliza HTTPS. El JWT permanece en una cookie
HttpOnly y las solicitudes pasan por un proxy restringido del servidor.
En producción, usa HTTPS también para el cliente y configura el proxy inverso
para conservar de forma segura el host y esquema públicos.

La PWA utiliza Serwist. Se cachean recursos públicos, no las respuestas de la
API ni datos privados; sin conexión se muestra una página de aviso. En Android,
usa la opción «Instalar aplicación» del navegador; en iOS Safari, comparte y
elige «Añadir a pantalla de inicio». La instalación requiere HTTPS o localhost.

En Nueva incidencia se puede elegir clasificación automática o forzar
incidencia, requerimiento o consulta. La configuración avanzada permite elegir
un modelo para toda esa ejecución y restringir los servidores MCP activos
autorizados para el agente Knowledge. Estas opciones no modifican la
configuración compartida; el selector en Ajustes sí la modifica.

Si se interrumpe el stream, el backend continúa trabajando y el cliente vuelve
a observar los eventos guardados desde el último cursor. También recupera el
seguimiento de una ejecución en curso después de recargar la página. Nunca se
repiten automáticamente peticiones que creen o aprueben ejecuciones; si se
corta la creación antes de recibir su identificador, consulta Actividad antes
de reintentar. El apagado ordenado del backend cancela los trabajos en curso y
los marca como fallidos; un cierre abrupto puede dejarlos en estado `running`
y no se reejecutan automáticamente. La cuenta demo es solo para desarrollo y
cerrar sesión no revoca el JWT.

## Preparación de despliegue en Vercel

El despliegue aún no se ha realizado. Antes de publicar, protege el backend:
el usuario demo y las capacidades actuales de configuración y ejecución MCP
no son aptas para producción ni para usuarios no confiables.

1. Despliega un backend FastAPI accesible mediante HTTPS, con credenciales
   seguras y persistencia de PostgreSQL, y configura los proveedores necesarios.
2. Crea un proyecto en Vercel conectado al repositorio, selecciona `mobile-web`
   como directorio raíz y configura `NEXT_PUBLIC_API_URL` en el entorno del
   servidor con la URL HTTPS del backend terminada en `/api/v1`.
3. La PWA usa un proxy Next.js del mismo origen: el navegador no llama
   directamente al backend, por lo que no necesita CORS para este flujo. Si
   otros clientes llaman directamente al backend, añade únicamente sus
   orígenes permitidos al `CORSMiddleware`; actualmente están fijados en código.
4. Comprueba los límites de duración y streaming de la plataforma, publica
   mediante HTTPS y verifica inicio de sesión, SSE, aprobación, instalación y
   funcionamiento sin conexión en un teléfono. Verifica también la duración
   máxima de las solicitudes SSE y la reconexión en la plataforma elegida.

No hay URL pública ni capturas del despliegue real hasta completar ese paso.
El README raíz incluye capturas locales con datos sintéticos.

Verificación local: `npm run lint`, `npm run build` y `npm test` (requiere
build). En Chrome se han comprobado el manifiesto, el service worker y la
instalabilidad, además de un flujo HITL con emulación Android y servicios
sintéticos. Esto no sustituye la instalación en un dispositivo o emulador
Android/iOS ni la prueba contra un despliegue público.
