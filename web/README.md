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
son marcadores de posición: los CRUD, el playground y las métricas corresponden
a las tareas 3.2 y 3.3.

`NEXT_PUBLIC_API_URL` indica el origen del backend, no incluye `/api/v1`, y se
lee en el servidor Next.js. El valor predeterminado es
`http://127.0.0.1:8000`. Se permite HTTP solo para loopback; para otros hosts
debe usarse HTTPS. Reinicia Next.js tras cambiarlo. El navegador no envía el
JWT directamente a FastAPI: Next.js lo guarda en una cookie de sesión
`HttpOnly`, `SameSite=Strict` y, en producción, `Secure`, y verifica cada
solicitud de página protegida con `/api/v1/auth/me`. Las operaciones de inicio
y cierre de sesión exigen un origen idéntico al de la aplicación.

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
