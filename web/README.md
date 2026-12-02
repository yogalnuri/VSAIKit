# Panel web

Aplicación Next.js para AI Delivery Control Plane. Requiere Node.js 20.9 o
superior y el backend FastAPI en ejecución.

```powershell
cd web
npm ci
Copy-Item .env.example .env.local
npm run dev
```

El servidor de desarrollo solo escucha en localhost. Visita
`http://localhost:3000/login`. El botón demo completa las credenciales
del usuario de desarrollo sin enviarlas hasta pulsar **Entrar**. Las secciones
permiten configurar modelos, versiones de prompts, servidores MCP y agentes;
subir documentos Markdown/TXT y probar la búsqueda semántica; iniciar tickets
en el playground, revisar eventos y aprobar o rechazar pasos; y consultar el
historial y sus métricas.

`NEXT_PUBLIC_API_URL` indica el origen del backend, no incluye `/api/v1`, y se
lee en el servidor Next.js. El valor predeterminado es
`http://127.0.0.1:8000`. Se permite HTTP solo para loopback; para otros hosts
debe usarse HTTPS. Reinicia Next.js tras cambiarlo. El navegador no envía el
JWT directamente a FastAPI: Next.js lo guarda en una cookie de sesión
`HttpOnly`, `SameSite=Strict` y, en producción, `Secure`, y verifica cada
solicitud de página protegida con `/api/v1/auth/me`. El proxy del panel añade el
token en el servidor, solo admite las rutas necesarias y exige el mismo origen
para las operaciones que modifican datos, al igual que el inicio y cierre de sesión.

Probar un modelo realiza una petición real al proveedor y puede consumir cuota.
El descubrimiento MCP conecta con el servidor, ejecuta el comando configurado
para `stdio` y reemplaza la lista de herramientas habilitadas; usa únicamente
servidores de confianza. Las variables MCP se muestran enmascaradas en el editor,
pero el backend las conserva y proporciona a los usuarios autenticados.

El playground muestra los parches como diff de solo lectura y renderiza un
subconjunto seguro de diagramas Mermaid de flujo; si un diagrama no es compatible,
su fuente permanece visible. La latencia por modelo solo incluye llamadas nuevas
con métricas registradas, no ejecuciones antiguas.

Al cerrar sesión se elimina la cookie, pero el JWT no se revoca en el backend y
es válido hasta su vencimiento. Usa HTTPS en producción y configura el proxy
para conservar el host y esquema públicos. La cuenta demo y el backend actual
no son adecuados para producción.

Para comprobar la aplicación:

```powershell
npm run lint
npm run build
npm test
```

Las pruebas usan un backend simulado local y requieren una compilación previa.
