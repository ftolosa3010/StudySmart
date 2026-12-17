# StudySmart

**Aplicación inteligente para la gestión y planificación del estudio.**

Aplicación web local (Python + Streamlit + SQLite) para que estudiantes organicen
asignaturas, tareas, trabajos, exámenes y sesiones de estudio. Su módulo inteligente
analiza las tareas registradas y ofrece recomendaciones explicables: qué tarea conviene
priorizar, cuánto tiempo reservar y qué entregas pueden estar en riesgo de retrasarse.

> La lógica inteligente se basa en reglas y puntuaciones calculadas localmente.
> **No se ha entrenado ningún modelo de aprendizaje automático** y no se usan APIs de pago.

## Funcionalidades

- **Acceso con registro e inicio de sesión.** Cada estudiante ve solo sus propios datos.
  Las contraseñas se guardan como hash PBKDF2-HMAC-SHA256 con sal aleatoria.
- **Dashboard** con tarjetas de resumen, próximas entregas ordenadas por fecha, porcentaje
  de tareas completadas, recomendaciones destacadas y accesos rápidos.
- **Asignaturas:** crear, editar, consultar y eliminar (con confirmación).
- **Tareas, trabajos y exámenes:** crear, editar, completar, reabrir y eliminar. Filtros por
  asignatura, estado, tipo y proximidad de la fecha límite; orden por fecha, prioridad,
  asignatura, tipo o estado. Las tareas vencidas se resaltan y no desaparecen del listado.
- **Calendario** con vista mensual y semanal. Al seleccionar un evento se muestran sus
  detalles; los exámenes y las entregas se distinguen mediante iconos.
- **Sesiones de estudio:** registro manual (asignatura, fecha, duración, tarea relacionada y notas).
- **Estadísticas personales:** horas de estudio por semana, tiempo por asignatura, tareas
  completadas frente a pendientes, porcentaje completadas a tiempo y evolución semanal del
  cumplimiento. Si no hay datos suficientes, se indica qué falta en lugar de inventar valores.
- **Recomendaciones:** tarea prioritaria con explicación, orden de prioridad con el desglose
  de cada factor, avisos de riesgo de retraso (con opción de ajustar tiempo estimado o estado),
  avisos de carga y plan de estudio sugerido que se puede aceptar o ignorar.

## Instalación

Requiere **Python 3.11 o superior** (probado con Python 3.13).

```bash
cd studysmart
python3 -m venv .venv
source .venv/bin/activate          # En Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Uso

```bash
streamlit run app.py
```

Abre <http://localhost:8501> en el navegador. En la pantalla de acceso, entra en
**«Crear cuenta»** para registrarte; marca «Cargar datos de demostración» si quieres
empezar con datos de ejemplo. Después, inicia sesión con tu usuario y contraseña.

La base de datos se crea sola en `data/studysmart.db` y los datos se conservan al cerrar
y volver a abrir la aplicación.

### Datos de demostración

Además de la casilla al crear la cuenta, puedes preparar una cuenta de ejemplo desde el
terminal (solo se carga si la cuenta está vacía):

```bash
python demo_data.py                 # usuario: demo · contraseña: demo1234
```

Incluye cuatro asignaturas (Matemáticas, Historia, Inglés y Programación), las cuatro
tareas del documento de especificación, un examen próximo, cuatro tareas ya completadas y
trece sesiones de estudio. Todas las fechas son relativas al día en que se cargan.

## Pruebas

```bash
pip install -r requirements-dev.txt
pytest
```

Las 68 pruebas cubren la lógica de prioridad y riesgo, la base de datos, la autenticación
y los flujos completos de la aplicación (registro, asignaturas, tareas, calendario,
sesiones, plan de estudio y persistencia) mediante `streamlit.testing`.

## Estructura del proyecto

```
studysmart/
├── app.py                    # Entrada principal: acceso y navegación
├── auth.py                   # Registro, inicio de sesión y sesión activa
├── database.py               # Conexión, esquema y consultas SQLite
├── ai_recommender.py         # Prioridades, recomendaciones, riesgo y plan
├── analytics.py              # Estadísticas individuales
├── ui.py                     # Estilos, etiquetas y mensajes compartidos
├── demo_data.py              # Datos ficticios de demostración
├── pages/
│   ├── 1_Dashboard.py
│   ├── 2_Asignaturas.py
│   ├── 3_Tareas.py
│   ├── 4_Calendario.py
│   ├── 5_Sesiones_de_estudio.py
│   ├── 6_Estadisticas.py
│   └── 7_Recomendaciones.py
├── tests/                    # Pruebas automáticas
├── data/                     # Base de datos (se genera al ejecutar)
├── assets/                   # Recursos visuales opcionales
├── .streamlit/config.toml    # Colores y opciones de la interfaz
├── requirements.txt
└── README.md
```

## Base de datos

SQLite, con claves foráneas activas y consultas parametrizadas. Todas las consultas
filtran por usuario.

| Tabla | Campos principales |
|---|---|
| `users` | id, username, password_hash, daily_available_minutes, created_at |
| `subjects` | id, user_id, name, color, description, created_at |
| `tasks` | id, user_id, subject_id, title, description, task_type, due_date, difficulty, estimated_minutes, priority_override, status, created_at, completed_at |
| `study_sessions` | id, user_id, subject_id, task_id, session_date, duration_minutes, notes, created_at |
| `study_plan_items` | id, user_id, plan_date, subject_id, task_id, minutes, status, created_at |

La variable de entorno `STUDYSMART_DB` permite usar otra ruta de base de datos (las
pruebas la utilizan para trabajar con archivos temporales).

## Lógica inteligente

Todos los pesos, umbrales y ventanas están en `AI_CONFIG`, al principio de
`ai_recommender.py`. La aplicación muestra estas mismas reglas en la página
«Recomendaciones».

### Prioridad

Solo se calcula para tareas pendientes o en progreso:

```
prioridad = 0,50 × urgencia + 0,30 × dificultad + 0,20 × esfuerzo
```

- **Urgencia:** 1,00 si la entrega es hoy o ya ha pasado; baja de forma lineal hasta 0,00
  cuando faltan 14 días o más.
- **Dificultad:** baja = 0,00; media = 0,50; alta = 1,00.
- **Esfuerzo:** tiempo estimado dividido entre 240 minutos (máximo 1,00).
- **Etiqueta:** alta a partir de 0,70; media a partir de 0,40; por debajo, baja.
- **Atrasadas:** una tarea vencida y no completada recibe prioridad alta, se marca como
  atrasada y se coloca la primera.

**Orden de recomendación:** tareas atrasadas primero; después, de mayor a menor puntuación;
en caso de empate, por fecha límite más próxima.

### Riesgo de retraso

Es una estimación orientativa basada en reglas, no una predicción.

| Condición | Resultado |
|---|---|
| Fecha límite superada y tarea sin completar | Atrasada, riesgo alto |
| Tiempo disponible menor que el tiempo que falta | Riesgo alto |
| Tiempo disponible menor que 1,5 veces el tiempo que falta | Riesgo medio |
| Resto de casos | Riesgo bajo |

- **Tiempo disponible** = (días hasta la entrega + 1) × minutos disponibles al día, menos
  los minutos de las tareas más prioritarias que vencen antes.
- **Tiempo que falta** = tiempo estimado menos los minutos ya registrados en sesiones
  vinculadas a la tarea.

### Aviso de carga

Se muestra cuando hay 3 o más entregas en los próximos 7 días o cuando el trabajo de esa
semana supera el tiempo disponible.

### Plan de estudio sugerido

Reparte el tiempo que falta de cada tarea, por orden de prioridad, en los próximos días
(7 por defecto, configurable entre 3 y 14), sin superar los minutos disponibles al día y
sin pasar de la fecha de entrega. El estudiante puede aceptar o ignorar cada bloque.
Aceptar un bloque lo guarda en su plan; no modifica las tareas ni reserva horas en el
calendario.

## Decisiones de diseño

Estas decisiones no estaban especificadas en el documento o se tomaron para resolver
ambigüedades. Todas son fáciles de cambiar.

1. **Login.** Se implementa registro e inicio de sesión con la tabla `users`. Cada usuario
   solo accede a sus datos.
2. **Prioridad revisable.** La prioridad se calcula automáticamente, pero en cada tarea se
   puede ajustar a mano. Si se ajusta, la recomendación usa esa etiqueta y su puntuación
   equivalente (baja 0,20; media 0,50; alta 0,85).
3. **Tiempo disponible al día.** Es un ajuste por usuario (120 minutos por defecto), en el
   panel lateral. De él dependen el riesgo y el plan.
4. **Tiempo que falta.** El riesgo y el plan descuentan los minutos ya estudiados en
   sesiones vinculadas a la tarea; la fórmula de prioridad usa el tiempo estimado.
5. **Página «Recomendaciones».** Se añade una séptima pantalla para el módulo inteligente
   (tarea prioritaria, riesgo, carga y plan), y el dashboard muestra un resumen.
6. **Plan de estudio.** Los bloques aceptados o ignorados se guardan en `study_plan_items`.
7. **Borrados.** Eliminar una asignatura borra sus tareas y sesiones (con confirmación que
   indica cuántas). Eliminar una tarea conserva sus sesiones, que dejan de estar vinculadas.
8. **Sesiones.** No se permiten fechas futuras.
9. **Navegación.** Se usa `st.navigation`; en la pantalla de acceso no se muestra ningún menú.
10. **Sin scikit-learn.** Las reglas cubren el alcance; no se añade ninguna dependencia de ML.

## Alcance y limitaciones

- No incluye Big Data ni procesamiento distribuido: las estadísticas son individuales.
- No hay aplicación móvil nativa, integración con plataformas educativas, sincronización
  con calendarios externos, chatbot generativo, funciones sociales ni pagos.
- La estimación de riesgo es orientativa y no asigna probabilidades.
- Pensada para uso local. Antes de publicarla en internet habría que añadir medidas de
  seguridad adicionales (HTTPS, límite de intentos de acceso, recuperación de contraseña).

## Criterios de aceptación

| Criterio | Dónde se comprueba |
|---|---|
| Crear una asignatura y verla en el listado | Página «Asignaturas» |
| Crear una tarea con fecha, dificultad y tiempo estimado | Página «Tareas» |
| Editar, completar y eliminar una tarea | Página «Tareas» |
| El dashboard muestra pendientes y próximas fechas | Página «Dashboard» |
| El calendario refleja las fechas registradas | Página «Calendario» |
| La prioridad cambia al modificar fecha, dificultad o tiempo | Prueba `test_priority_changes_with_date_difficulty_and_effort` |
| La recomendación indica qué tarea y por qué | Página «Recomendaciones» y prueba `test_demo_next_task_matches_document_example` |
| Se identifican tareas atrasadas o con riesgo | Página «Recomendaciones» y pruebas de riesgo |
| Registrar una sesión actualiza las estadísticas | Páginas «Sesiones de estudio» y «Estadísticas» |
| Los datos se conservan al reiniciar | SQLite y prueba `test_data_survives_a_restart` |
