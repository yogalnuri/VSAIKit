# Panel web

Aplicación Next.js para AI Delivery Control Plane. Desde la raíz del repositorio,
`docker compose up --build -d` inicia el panel, el backend y PostgreSQL.
El panel está disponible en `http://127.0.0.1:3000/login`; configura `WEB_PORT`
en el `.env` de la raíz si el puerto está ocupado. Dentro de Compose, el servidor
Next.js usa `BACKEND_INTERNAL_URL=http://backend:8000` para comunicarse con el
backend por la red de Docker. El contenedor web escucha solo en localhost en el
host. Esta configuración es para desarrollo y no cifra el tráfico entre contenedores.

Para ejecutarlo fuera de Docker, usa Node.js 22.12 o superior y el backend
FastAPI en ejecución:

```powershell
cd web
npm ci
Copy-Item .env.example .env.local
npm run dev
```

El servidor de desarrollo solo escucha en localhost. Visita
`http://localhost:3000/login`. El botón demo completa las credenciales
del usuario de desarrollo sin enviarlas hasta pulsar **Entrar**. Las secciones
permiten configurar modelos, versiones de prompts, servidores MCP y agentes,
y subir documentos Markdown/TXT y probar la búsqueda semántica. Las ejecuciones
y aprobaciones se realizan desde la PWA móvil o la extensión de VS Code.

Al guardar desde Proyectos, Agentes, Skills o Prompts, si la publicación se
rechaza por una validación, el panel intenta conservar los cambios como
borrador y muestra el motivo que impide publicarlos. La versión publicada
anterior sigue activa. Los borradores permiten configuraciones incompletas
(por ejemplo, jerarquías de agentes pendientes), pero requieren los datos
mínimos del formulario, un formato de datos válido y los permisos necesarios.
Los fallos de conexión, permisos o conflictos de versión no activan este
guardado automático; si el borrador tampoco puede guardarse, se indica
explícitamente sin anunciar que se ha conservado.

`NEXT_PUBLIC_API_URL` indica el origen del backend, no incluye `/api/v1`, y se
lee en el servidor Next.js. El valor predeterminado es
`http://127.0.0.1:8000`. Se permite HTTP solo para loopback; para otros hosts
debe usarse HTTPS. `BACKEND_INTERNAL_URL` tiene prioridad si está configurada;
solo permite HTTP no local hacia el servicio Compose llamado `backend`. Reinicia
Next.js tras cambiar estas variables. El navegador no envía el
JWT directamente a FastAPI: Next.js lo guarda en una cookie de sesión
`HttpOnly`, `SameSite=Strict` y, en producción, `Secure`, y verifica cada
solicitud de página protegida con `/api/v1/auth/me`. El proxy del panel añade el
token en el servidor, solo admite las rutas necesarias y exige el mismo origen
para las operaciones que modifican datos, al igual que el inicio y cierre de sesión.

El inicio solicita primero el usuario. En la identidad experimental puede
solicitar un código de activación o establecer la contraseña del primer
administrador. Esos pasos todavía no están conectados al backend activo, que
mantiene la cuenta demo. La contraseña nueva requiere al menos seis caracteres,
incluyendo mayúscula, minúscula, número y carácter especial; el límite es de
72 bytes UTF-8. La configuración inicial sin código está deshabilitada por
defecto y no debe exponerse en red.

El panel no permite probar modelos ni acceder a ejecuciones mediante su proxy.
Solicita un token de alcance `configuration`, que el backend rechaza para
consultar, iniciar o aprobar ejecuciones y probar modelos. Ese alcance no identifica de
forma segura al cliente: cualquiera con credenciales válidas puede solicitar
directamente un token de ejecución. Los tokens anteriores sin alcance siguen
permitiendo ejecutar hasta su vencimiento para no interrumpir otros clientes.

El descubrimiento MCP conecta con el servidor, ejecuta el comando configurado
para `stdio` y reemplaza la lista de herramientas habilitadas; usa únicamente
servidores de confianza. Las variables MCP se muestran enmascaradas en el editor,
pero el backend las conserva y proporciona a los usuarios autenticados.

Al cerrar sesión se elimina la cookie, pero el JWT no se revoca en el backend y
es válido hasta su vencimiento. Usa HTTPS en producción y configura el proxy
para conservar el host y esquema públicos. La cuenta demo y el backend actual
no son adecuados para producción.

Para comprobar la aplicación:

```powershell
npm run check:boundaries
npm run lint
npm run build
npm test
```

Las pruebas usan un backend simulado local y requieren una compilación previa.

## Arquitectura

`src/domain` define los modelos y `src/application` los contratos y casos de uso,
sin dependencias de transporte. Los adaptadores HTTP están en `src/infrastructure`.
`src/composition/application-provider.tsx` construye los servicios y los proporciona
mediante el contexto tipado de `src/components/services-context.tsx`; el layout raíz
instala el proveedor. Las rutas Next.js de `src/app/api` son adaptadores de transporte
en el servidor. `npm run check:boundaries` comprueba las dependencias entre capas y
que los componentes no accedan directamente a la red.
