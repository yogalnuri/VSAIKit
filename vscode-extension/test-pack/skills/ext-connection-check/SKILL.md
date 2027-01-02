---
name: "ext-connection-check"
description: "Comprueba la conexión de la extensión de VS Code de Argos con el modelo de IA configurado: respuesta básica, latencia y manejo de errores."
license: "MIT"
compatibility: ""
allowed-tools: ""
---

# Comprobación de conexión con IA

## Cuándo activar esta Skill
Utiliza este procedimiento cuando el usuario solicite:
- Probar la conexión con el modelo de IA desde la extensión.
- Validar proveedor, modelo o credenciales configuradas.

## Procedimiento
1. Envía el mensaje exacto: `PING-ARGOS-1`. Espera una respuesta que contenga `PONG`.
2. Mide el tiempo aproximado hasta la primera respuesta: menos de 5 s (PASS), entre 5 y 15 s (PASS con aviso), más de 15 s (FAIL).
3. Pide una operación de control: "Responde solo con la suma 17 + 25". La respuesta correcta es `42`.
4. Pide un formato: "Devuelve un JSON con las claves `modelo` y `ok`, sin texto adicional". Comprueba que el JSON es válido.
5. Si alguna petición falla, registra el mensaje de error literal (sin credenciales) y marca FAIL.

## Resultado esperado
| Prueba | Criterio |
|---|---|
| Ping | Contiene `PONG` |
| Latencia | Menos de 15 s |
| Cálculo | Responde `42` |
| JSON | Parseable, con `modelo` y `ok` |

## Exclusiones
- No cambies el modelo ni el proveedor configurados.
- No muestres API keys ni tokens.
