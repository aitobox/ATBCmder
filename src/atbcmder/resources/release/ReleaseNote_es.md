CurrentVersion: 4.3.0

Release Note:
===========

## 4.3.0 (2027-01-02)

- **Visor universal ultrarrápido y Markdown grande por partes**: Visor universal y paneles mejorados con arquitectura centrada en la velocidad y soporte para nuevos formatos de archivo (Epic #505, #520), además de renderizado temprano y por partes para archivos Markdown muy grandes (#521)
- **Visor y editor ATBOffice integrado**: Visualización y edición directa de documentos Office mediante el motor integrado ATBOffice (#496, #503), respaldado por pruebas de humo para Office cifrado y verificación previa de dependencias Nuitka
- **SQLite Workbench**: Exploración completa de bases de datos SQLite con edición de celdas protegida (#486, #495)
- **Correcciones en Disk Benchmark y estabilidad de pruebas**: Se muestran todas las filas de resultados en Disk Benchmark (#484, #485) y se restablece correctamente el registro de comandos tras las pruebas de barra de herramientas dinámica (#504)

## 4.2.0 (2026-12-31)

- **Paneles de archivos del tema Stylish**: Renovación integral con marco de pestañas fusionado, chip de unidad, pie compacto con detalles en tiempo real del elemento seleccionado, agrupación de filas, capas de cursor, barras de tamaño proporcionales, estadísticas en caché del panel y alineación mejorada de descripciones emergentes (#468, #475)
- **Sistema de diseño de diálogos y herramientas del sistema Stylish**: Rediseño de los diálogos de Búsqueda, Conexión de red, Opciones y operaciones de archivos (Renombrado múltiple, Copia, Archivo, Propiedades, Sincronización de directorios), además de los paneles de herramientas del sistema y etiquetas HUD de la barra de estado, reduciendo colores codificados de forma rígida
- **Correcciones en Conexión rápida y VFS/SFTP/FTPS**: Se evitan solicitudes repetidas de contraseña en Conexión rápida o cuando existe una clave SSH válida, se aplican correctamente las opciones actuales o no guardadas y las credenciales más recientes, se validan certificados FTPS en archivos sin reutilizar conexiones erróneas y se interpreta correctamente `::` en nombres y hosts IPv6 (#477–#483)
- **Estabilidad de pruebas en Linux**: Corrección de falsos fallos «probe descendant still alive» en las pruebas de `atbsys` en Linux (#476)

## 4.1.0 (2026-12-29)

- Diseño unificado de tarjetas y tamaños de iconos equilibrados en vista de miniaturas: Estandarizada la geometría de las tarjetas para todos los tipos de archivo y vistas previas en la vista de miniaturas, equilibrando las proporciones entre carpetas, iconos semánticos y miniaturas de imagen

## 4.0.3 (2026-12-29)

- Correcciones SMB (prueba de conexión, subcarpetas y tiempo de espera): Reparada la función «Probar conexión» en SMB para que funcione con fiabilidad e informe siempre del resultado (Fixes #463, #465); corregida la apertura de subcarpetas y archivos en recursos SMB montados (Fixes #464, #466) y aplicado el tiempo de espera guardado al conectar (#467)
- Alineación de botones del gestor de conexiones: Alineados los botones inferiores en el diálogo del gestor de conexiones evitando solapamientos con los avisos de estado

## 4.0.2 (2026-12-28)

- Corrección de apilamiento en hojas macOS y diálogos de conflicto: Evitado que las hojas de macOS, avisos de conflicto de archivos y diálogos de confirmación se abran detrás de ventanas modales activas, asegurando que aparezcan siempre en primer plano
- Corrección de condiciones de carrera macOS x86 y tiempos de espera de disco: Mejorada la obtención nativa de métricas de disco en macOS dentro de `atbsys` para evitar timeouts, y resueltas condiciones de carrera asíncronas en workers de transferencia y pruebas CI de macOS x86

## 4.0.1 (2026-12-27)

- Persistencia de anchos fijos de columna por pestaña y detección de arrastre en cabeceras: Conservados entre sesiones los anchos fijos de columna ajustados manualmente en cada pestaña para mantener tu diseño personalizado; corregida la detección del arrastre en las cabeceras de la tabla de archivos para un redimensionado más fluido

## 4.0.0 (2026-12-23)

- Cierre limpio de FSEvents al salir: Evitados los bloqueos al desmontar el observador `FSEvents` y los reinicios redundantes al cerrar pestañas o salir de la aplicación
- Margen derecho en insignia de licencia de la barra principal: Añadido margen derecho adecuado a la insignia de estado de licencia en la barra de herramientas principal para una alineación visual equilibrada

## 3.9.0 (2026-12-23)

- Optimización de memoria en fotos, icono y arranque: Reducido de forma significativa el consumo de memoria al visualizar fotografías, cargar el icono de la aplicación y durante el inicio (#462)
- Corrección de recorte en porcentajes de progreso y botones integrados: Ajustados los márgenes y la distribución de los diálogos para evitar que los porcentajes de la barra de progreso y botones en línea se recorten
- Finalización de archivos comprimidos y estabilidad de prueba de memoria: Evitado que `ArchiveDialog.done` cancele o limpie workers ya completados y resuelto el bloqueo del diálogo de tutorial en `test_startup_memory`

## 3.8.0 (2026-12-22)

- Acabado nativo macOS en diálogos modales: Mejorados los diálogos modales con hojas nativas de macOS (Sheets), barras de título integradas y marcos propios definidos para una integración impecable con el sistema (#461)
- Centrado de barra de título macOS, doble clic e iconos direccionales Retina: Centrado el título de la ventana y el icono de carpeta en la barra de título de macOS, corregido el doble clic en la barra y reparado el renderizado Retina de los iconos direccionales
- Persistencia de la barra lateral y división 50/50 del árbol: Ubicado el árbol de directorios de la barra lateral en la mitad inferior por defecto con división 50/50, conservando el ancho, proporción de división y secciones contraídas entre sesiones
- Estabilidad en pruebas de título de ventana: Espera explícita a la navegación asíncrona del panel en las pruebas de título de ventana para evitar fallos intermitentes

## 3.7.0 (2026-12-21)

- Rediseño visual y de interacción Apple HIG: Reimaginada la jerarquía visual, proporciones de controles, ritmo de espaciado y estilo de superficies siguiendo las Apple Human Interface Guidelines, conservando la disposición familiar de la barra de menús (Epic #447, #459)
- Acabado estilo Transmit y Finder con barra lateral multiplataforma: Incorporado un pulido visual inspirado en Transmit y Finder junto a una nueva barra lateral estilo Finder multiplataforma (Fixes #460); reducido a unos nítidos 28px el tamaño de iconos de la barra superior y sincronizado el título de la ventana con el panel activo y la carpeta actual
- Desambiguación de menús y correcciones i18n de glosario: Resuelta la ambigüedad en `Archivo -> Ver` (`File -> View`) y pulidas las traducciones de menús y diálogos; reparada la corrupción de desplazamientos de bytes UTF-8 en `glossary_data.py`
- Fiabilidad de pruebas en Intel Mac: Resueltos los cinco fallos de pruebas en Intel Mac (`x86_64`) detectados durante la ejecución de 3.6.0 (Fixes #446)

## 3.6.0 (2026-12-18)

- Nombres de paquetes de lanzamiento unificados entre plataformas: Estandarizados todos los nombres de paquetes de macOS y Linux bajo el formato `ATBCmder-<ver>-<os>-<arch>` para descargas más claras y una detección coherente en el actualizador
- Refuerzo del limpiador del sistema y despliegue de documentación: Ampliados los tiempos de espera de `lsof` en el limpiador bajo alta carga y actualizadas las guías; eliminadas las condiciones de carrera en el índice de artefactos y colisiones de nombre en `deploy-pages`
- Aislamiento y estabilidad de las pruebas: Restablecidos los modificadores de teclado Qt bloqueados entre pruebas en `conftest`, asegurada la espera de carga completa de `FileSystemModel` en pruebas VFS de archivos comprimidos y excluido `docs/guide` de los controles de higiene

## 3.5.1 (2026-12-18)

- Empaquetado Linux estandarizado, DEB/RPM ARM64 y repositorios automatizados: Unificada la nomenclatura de paquetes entre plataformas, añadidos paquetes `.deb` y `.rpm` para Linux ARM64, automatizada la publicación de repositorios APT/RPM firmados con GPG y AUR, y alineada la detección en el actualizador integrado
- Sincronización documental para soporte Linux: Actualizada la guía de usuario en descargas, primeros pasos, atajos de teclado, herramientas avanzadas y preguntas frecuentes para paridad completa entre Linux y macOS
- Estabilidad en pruebas del observador: Vaciado de temporizadores de rebote iniciales y eventos secundarios pendientes antes de las comprobaciones de reposo en las pruebas del observador de directorios

## 3.5.0 (2026-12-16)

- Port completo a escritorio Linux y refuerzo de ejecución: Lanzamiento de ATBCmder para escritorios Linux (Wayland y X11) con entorno Ubuntu reforzado, detección de `atbsys` y pruebas de escritorio (Epic #420, Fixes #436, #437); filtrada la lista de unidades de Linux a puntos de montaje relevantes para el usuario
- Paquetes portables Linux de doble arquitectura y guía de uso: Añadida compilación automática de tarballs portables Linux x86_64 y ARM64 con lanzador unificado `bin/atbcmder` (Epic #438, Fixes #445); incorporada guía completa de instalación y uso en Linux junto con captura de pantalla en el README
- Canal principal de actualización GitHub Releases con respaldo CDN: Actualizador integrado migrado a **GitHub Releases** como canal principal con respaldo automático por CDN para entregas multiplataforma fiables
- Documentación de código abierto y doble licencia AGPLv3/Comercial: Completadas las guías de contribución y doble licencia AGPLv3/Comercial, eliminando archivos de configuración sin uso y perfiles de aprovisionamiento rastreados

## 3.4.0 (2026-12-14)

- Preservación de raíz remota WebDAV, transferencias en flujo y `stat`: Preservado el prefijo de raíz remota WebDAV configurado en operaciones de ruta y corregidas las transferencias en streaming, consultas `stat` y resolución en caché de sesión VFS
- Tolerancia a desconexiones FTP en `ABOR`: Captura de `EOFError` cuando el servidor FTP cierra la conexión durante `ABOR` al finalizar el flujo, reiniciando de forma segura la conexión para operaciones posteriores

## 3.3.0 (2026-12-13)

- Persistencia del zoom entre archivos en el visor de imágenes: El visor de imágenes F3 mantiene ahora el nivel de zoom y estado de vista al avanzar o retroceder entre imágenes hasta cerrar la ventana, agilizando la revisión en lote (Fixes #410, #412)
- Estabilidad FTP VFS, aislamiento de conexiones y compatibilidad sin REST: Serializado el acceso a la conexión FTP compartida y asignadas conexiones propias a las copias de archivos para evitar colisiones de comandos (Fixes #417); reconexión automática de paneles FTP cuando el servidor cierra una conexión inactiva (Fixes #415, #416); habilitada la copia en servidores FTP sin soporte de reanudación `REST` (Fixes #411, #414)
- Corrección de guardia scandir en sondeo de recuperación: Permitido que el worker de sondeo en segundo plano escanee directorios bajo la protección `scandir` del hilo GUI (Fixes #413)

## 3.2.0 (2026-12-06)

- Listado nativo `getattrlistbulk` en macOS y observación incremental con FSEvents: Listado de carpetas migrado a `getattrlistbulk` con ordenación por cadena única para acelerar drásticamente directorios grandes, normalizando además marcas de tiempo APFS `tv_nsec` negativas anteriores a 1970 (Fixes #409); observación migrada a `FSEvents` nativo con refresco incremental por entrada y detención de temporizadores obsoletos en vista plana/recarga (Fixes #403, #404)
- Instaladores DMG/PKG más ligeros, arranque veloz y liberación en reposo: Reducido el tamaño de DMG y App Store PKG al migrar WebDAV a `webdavclient3` y eliminar `google-genai` (Fixes #406), fijando `LSMinimumSystemVersion 13.0` para PKG arm64; arranque acelerado mediante carga diferida del worker de copia en flujo y caché de contraste (Fixes #407); liberación de memoria GPU de vídeo, páginas del asignador y ciclos de panel al cerrar el visor (Fixes #408), deteniendo `atbsys` cuando no hay UI de estado visible
- Reproducción de audio con F3 y minibarra, más mejoras en visor/editor: Pulsar `F3` en archivos de audio antepone y reproduce de inmediato manteniendo la minibarra en segundo plano; diferida la restauración de geometría del visor hasta construir la interfaz con protección `changeEvent`; reinicio de `QFileSystemWatcher` cuando `kqueue` retiene rutas obsoletas en macOS y restaurada la entrada Preferencias en el menú Configuración
- Robustecimiento VFS y pruebas basadas en propiedades: Mantenida la verificación `verify_ssl` en WebDAV y habilitado el montaje de archivos encadenados sobre SMB; añadidas pruebas basadas en propiedades para correcciones previas, descubriendo y resolviendo cinco fallos sutiles (Fixes #405)

## 3.1.0 (2026-12-02)

- Renovación en tres fases del visor F3 y editor F4: Completadas las fases 0–2 de modernización de visores universales y editor de texto, elevando notablemente la estabilidad, coherencia visual y completitud funcional (Epics #363, #370, #377, Fixes #385, #399, #402); corregido el copiado accidental de selecciones al portapapeles en el editor F4 (Fixes #360, #362)
- Soporte completo para archivos RAR/RAR5 y paridad total de comandos: Incorporada extracción, empaquetado, navegación VFS e inspección de RAR con compatibilidad `bsdtar` en macOS 12/13 (Epic #339, Fixes #344); eliminados todos los comandos provisionales en Mark/Sort, File/Panel, Window/Tools y Eject, lanzando el **Gestor de Scripts** y **Benchmark de Disco** (Epic #318, Fixes #347–#354), además de asignar `F9` / `Cmd+R` para actualizar (Fixes #338, #356)
- Optimización de memoria/CPU en ejecución y redimensionado fluido: Aplicadas optimizaciones integrales de memoria y CPU que reducen el consumo en reposo (Epic #387, Fixes #388–#398, #401); eliminada la lentitud al redimensionar la ventana principal (#386) y corregidos el bucle vertical en Propiedades y el recorte de rutas largas en diálogos de progreso
- Renovación visual nativa de macOS: icono minimalista e iconos Retina: Rediseño del icono de la aplicación y de la bandeja del sistema en un estilo minimalista de líneas limpias (Fixes #359, #361) y actualización a calidad Retina de los iconos clásicos 24x24 (#345); estandarización de márgenes con tokens de espaciado (#334, #335) y ajuste de roles de menú y conflictos de atajos en macOS (Epics #285, #297, Fixes #329, #332)
- Cimientos de ingeniería: catálogos de 31 idiomas revisados y puerta Pyright: Revisión y corrección de traducciones automáticas literales en los 31 idiomas (Epic #305, Fixes #336, #337); integrada puerta de verificación de tipos `pyright` y límites de tiempo en CI (Epic #311, #343); extraídos los workers de sincronización de `MainWindow` a `core/` y eliminadas capturas silenciosas de excepciones y fugas de señales (Epics #289, #314, #326, #331)

## 3.0.0 (2026-11-26)

- Desbordamiento adaptable en barras de herramientas y mejoras visuales: Implementado un controlador reutilizable de desbordamiento con menú desplegable en la ventana principal, encabezados de `FilePanel` y visores para agrupar botones automáticamente en ventanas estrechas (Fixes #274-#276, #278-#280); añadido menú contextual en cabeceras de columna para configurarlas directamente (Fixes #269, #283), flechas flotantes para navegación por gestos en trackpad (Fixes #267, #282) y `Cmd+Left/Right` para abrir la carpeta o archivo comprimido enfocado en el panel opuesto (Fixes #261, #270); perfeccionado el estilo de `QToolButton`, la alineación de formularios en la nube y la limpieza automática del filtro rápido al cambiar de directorio o actualizar (Fixes #254, #256, #268, #271)
- Rediseño del motor de cola de transferencia y «Añadir a la cola (F2)»: Robustecido el motor `TransferQueue` con ejecución fiable, cancelación inmediata, seguimiento de progreso e historial de tareas (Fixes #258, #263); rediseñado el diálogo de Operaciones en segundo plano con selección estable, acciones por tarea y barras de progreso en vivo (Fixes #259, #264); completado el flujo `F2` con indicador en la ventana principal, alertas de error y cierre seguro (Fixes #260, #266)
- Auditoría integral P0/P1/P2 de todo el código (Lotes 1–10): Completada una auditoría de seguridad, estabilidad y precisión en 10 lotes sobre operaciones de archivos, protocolos VFS, visores universales, editores, herramientas del sistema, temas y diálogos—incluyendo escape seguro en asociaciones, ocultación de secretos LLM XML, protección frente a puntos de unión raíz y archivos especiales FIFO, compatibilidad con `py7zr >= 1.0` en `SevenZipFileSystem`, ruptura de ciclos de señales `QProcess` en `AtbSysBridge` y eliminación de avisos de desconexión Qt
- Depuración del sistema de comandos y paridad i18n en 31 idiomas: Filtrados los comandos provisionales (stub) de los editores UI, unificada la respuesta informativa, conectados los alias de comandos (Fixes #265, #281) y ocultadas temporalmente las opciones no implementadas en preferencias de Lista Rápida de Directorios (Fixes #255, #284); sincronizado `atbcmder.pot` y completadas las traducciones, correcciones de marcadores y compilación `.mo` en los 31 idiomas
- Reorganización de pruebas en 13 dominios, puerta Ruff ampliada y documentación: Reestructurada la suite de pruebas en 13 paquetes de dominio (`tests/core`, `tests/vfs`, `tests/viewer`, etc.) para mejorar el aislamiento y mantenimiento (Refs #253, #262); activada puerta CI ampliada de `ruff` y sincronizadas las guías de usuario, atajos y notas de compilación 2.4–2.9

## 2.9.0 (2026-11-22)

- Tutorial interactivo actualizado y botón de acceso directo a ruta: Actualización del tutorial interactivo con las novedades v2.8+, incluyendo columnas personalizables, bloqueo de pestañas y búsqueda rápida Pinyin (Fixes #250); incorporado botón «Introducir ruta completa e ir» en la barra de ruta del panel para editar y navegar al instante (Fixes #247)
- Bloqueo de pestañas (`Cmd+K`), atajos en menú y ajuste de trackpad: Visualización de atajos de teclado en el menú contextual de pestañas en macOS e incorporación de `Cmd+K` para alternar el bloqueo de pestaña; mayor compatibilidad y ajuste fino de sensibilidad en los gestos de deslizamiento horizontal del trackpad de MacBook (Fixes #185)
- Estado del sistema seguro en Sandbox, detalle del limpiador y entrega a Terminal: Habilitada la monitorización segura Top Processes en Estado del Sistema y corregido el congelamiento de la lista de Aplicaciones en ejecución (Fixes #249); el limpiador del sistema muestra ahora tamaños reales y motivos exactos de los elementos conservados (Fixes #248); la integración con Terminal en macOS App Sandbox emplea apertura de directorio y transferencia segura mediante portapapeles

## 2.8.0 (2026-11-15)

- Visibilidad y orden personalizables de columnas en el panel de archivos: La configuración de «Vistas de archivos (File Views)» permite ahora mostrar, ocultar y reordenar columnas (Tamaño, Modificado, Atributos, Extensión, etc.) para adaptar la interfaz a cada flujo de trabajo y tamaño de pantalla (Fixes #237, #246)
- Protecciones exhaustivas en transferencias, borrados y archivos especiales: Los motores de transferencia respetan estrictamente las respuestas de «Renombrar» y las políticas de conflicto (Fixes #226, #236); las transferencias y borrados en VFS de red nunca siguen enlaces simbólicos hacia eliminaciones (Fixes #227, #238); la copia en flujo y sincronización informan sobre subárboles ilegibles y manejan FIFOs y archivos especiales sin bloqueos (Fixes #200, #228, #242); el borrado permanente de directorios ahora es cancelable y la papelera de Análisis de Disco pasa a segundo plano (Fixes #202, #221); la alternativa de papelera en macOS bloquea inyecciones AppleScript, protege destinos de enlaces y clasifica con precisión errores y elementos omitidos (Fixes #198, #199, #209, #210)
- Ciclo de vida de workers, interacción del panel e integridad al guardar: Corregidos los workers de búsqueda y cálculo de tamaño que no podían cancelarse y los cierres inesperados al reemplazar QThreads en ejecución (Fixes #231, #243); habilitado el renombrado en el sitio en vista plana y resultados de búsqueda evitando que las actualizaciones en segundo plano roben el foco de navegación (Fixes #230, #240); blindaje al guardar en el editor de texto y visor de diferencias para evitar corrupción de archivos (Fixes #232, #241); corrección al aplicar opciones desde comandos directos y al preparar ediciones de Pestañas Favoritas (Fixes #233, #244)
- Endurecimiento del sandbox Lua, verificación FTPS y optimización de rendimiento: Incorporación de tiempo límite real y aislamiento sandbox al motor de scripts Lua (Fixes #207, #225); verificación estricta de certificados FTPS y coincidencia exacta de credenciales guardadas en VFS (Fixes #229, #239); depuración de caché en disco de miniaturas, conteo diferido de filas SQLite y límite de tamaño en vista previa Markdown (Fixes #204, #222), junto con mejoras de desmontaje SMB, detección CSV, calidad JPEG y tiempo de espera de `textutil` (Fixes #234, #245)
- Auditoría manual profunda, control Lint en CI y sincronización documental: Completada la auditoría manual de los módulos centrales (Fixes #208, #235) y corregidos casos límite de precisión (Fixes #201, #203); integración de `ruff` en CI eliminando deuda técnica de lint (Fixes #205, #223); actualización de plantillas `atbcmder.pot`, revisión de traducciones al alemán (Fixes #206, #224) y sincronización completa de guías de usuario y atajos 2.5–2.7

## 2.7.0 (2026-11-09)

- Gestos de deslizamiento en trackpad de MacBook para el historial: Soporte nativo de deslizamiento horizontal con dos dedos en trackpads de MacBook para navegar «Atrás» y «Adelante» en el historial de directorios, con control inteligente de rebote y umbrales para una experiencia nativa fluida en macOS (Fixes #185, #195)
- Bloqueo de pestañas estilo Total Commander y apertura adyacente: Implementación integral de los modos «Bloquear esta pestaña» y «Bloqueada, pero se permite cambiar de directorio», identificados mediante un asterisco `*` en el título (Fixes #180, #189); las pestañas nuevas se abren ahora de forma contigua a la pestaña activa para agilizar el flujo de trabajo multitarea (Fixes #177, #191)
- Búsqueda Pinyin por límites de caracteres y modo exclusivo de filtrado: Importante mejora del motor Pinyin en búsqueda rápida, permitiendo coincidencias de iniciales y pinyin completo en cualquier frontera de carácter (Fixes #182, #194); incorporación de la opción «Mostrar solo archivos/directorios coincidentes» para alternar con soltura entre desplazamiento de cursor y lista filtrada (Fixes #178, #192)
- Expansión del menú Ver y atajo ergonómico para mostrar espacio ocupado: Adición de las acciones «Mostrar todos los archivos» (`Cmd+F10`) y «Mostrar archivos personalizados / extensiones» (`Cmd+F11`) en el menú Ver (Fixes #181, #193); actualización del atajo por defecto de «Calcular espacio ocupado» al ergonómico y libre de conflictos `Alt+Shift+Return` (Fixes #179, #196)
- Mayor seguridad en sandbox de App Store para unidades Cloud y terminal: Optimización de la detección y flujo de permisos Security-Scoped Bookmarks para OneDrive y almacenamiento en la nube bajo sandbox de App Store (Fixes #187, #188); prellenado seguro de comandos en la Terminal sin auto-ejecución para evitar ejecuciones accidentales (Fixes #183, #190); erradicación de ventanas duplicadas de Terminal, corrección de errores en sesiones zsh y restauración del icono de la aplicación en el Dock con `resource/AppIcon.icns` (Fixes #184, #186)

## 2.6.0 (2026-11-08)

- Iconos semánticos de tipos de archivo Lucide y caché singleton compartida: Incorporación de un nuevo y pulido sistema de iconos Lucide que abarca código fuente, documentos, multimedia, datos, configuraciones y archivos comprimidos (Fixes #166, #176); implementación de una caché singleton altamente eficiente que reduce de forma drástica el consumo de CPU y memoria durante desplazamientos rápidos y en carpetas con decenas de miles de elementos
- Modularización profunda del núcleo y modernización arquitectónica: Descomposición integral de módulos monolíticos: división de `fs_model.py` en `fs_entry`, `fs_loaders` y `fs_icons`, separación de `file_panel.py` en vista de tabla, pestañas y barra de pestañas, reestructuración de `main_window.py` en mixins modulares y partición del diálogo de sincronización de directorios (Refs #130, Fixes #165, #175); suprime importaciones circulares y eleva drásticamente la cobertura de pruebas
- Fortalecimiento exhaustivo de operaciones de archivos y prevención de pérdida de datos: Protección integral en `CopyMoveWorker`, `StreamCopyWorker`, `ProcessIOEngine`, `NetworkTransferWorker` y el proceso asistente de privilegios (`elevated_helper`) mediante sobreescritura atómica, movimiento seguro de enlaces simbólicos, comprobación de solapamiento de rutas y control de conflictos de carpetas (Fixes #109-#112, #122, #157, #159-#161, #170, #171); guardado atómico mediante archivo temporal en el editor de texto y validación de enlaces 7z/ZIP antes de descomprimir para evitar escapes de ruta y caídas por sobreescritura de carpetas (Fixes #164, #174)
- Interfaz completamente asíncrona y optimización de rendimiento en escenarios exigentes: Aceleración del arranque del sistema gracias a la carga diferida de dependencias pesadas (Fixes #107); traslado fuera del hilo principal de la ruta de navegación, expansión del árbol, montaje de VFS y generación de miniaturas, erradicando congelaciones de la interfaz (Fixes #124, #126, #127, #150, #151); cancelación inmediata del cálculo de tamaños (`DirSizeCalculator`) (Fixes #158, #168) e interrupción instantánea con la tecla Esc en colas de transferencia y ventanas de progreso (Fixes #163, #173)
- Fidelidad del modelo, conservación de selecciones y seguridad de red y credenciales: Preservación fiel del cursor y elementos seleccionados durante ordenación, filtrado rápido y vista plana gracias al anclaje por identidad de entidad (Fixes #113, #114, #128, #162, #172); blindaje del almacén de credenciales contra sobreescrituras en blanco, mitigación de DoS en PBKDF2 y XSS en respuestas OAuth (Fixes #119-#121, #148), comprobación estricta de claves públicas `known_hosts` en SFTP (Fixes #117, #138) y escape riguroso de comandos en asociaciones de archivos (Fixes #115, #136)

## 2.5.0 (2026-11-05)

- Modernización de la barra de herramientas del editor con iconos e información contextual: Renovación completa de la barra del editor de texto (F4), sustituyendo los botones de texto simple por iconos vectoriales refinados con tooltips explicativos (Fixes #105, #106); se muestran claramente las funciones y atajos de teclado (Guardar, Deshacer, Rehacer, Buscar, Reemplazar, Codificación), mejorando la estética y la agilidad de edición
- Visibilidad de atajos en la navegación de historial y menú contextual de pestañas: Incorporación explícita de los atajos `Alt+Left` y `Alt+Right` en los tooltips de los botones de historial «Atrás» y «Adelante» con traducción completa en 31 idiomas; indicación de atajos de teclado junto a las acciones del menú contextual de pestañas (Nueva pestaña, Cerrar pestaña, Cerrar otras pestañas, Duplicar pestaña) para facilitar la navegación ágil
- Protección en la finalización del intérprete Python y prevención de caídas al salir: Implementación de comprobaciones de seguridad durante el cierre del intérprete (`sys.is_finalizing()`) para evitar la limpieza de hilos QThread o desvinculación de filtros de eventos en la fase de desasignación; erradica por completo los bloqueos `SIGABRT` ocasionales al cerrar la aplicación
- Mayor robustez en la enumeración de procesos de limpieza privilegiada: Optimización del análisis de paquetes de aplicaciones para evitar que paquetes con permisos restringidos provoquen fallos globales o marquen aplicaciones inactivas como desconocidas; ampliación de tiempos de espera en la lectura de procesos y archivos plist para garantizar una limpieza segura en almacenamientos lentos o bajo carga

## 2.4.6 (2026-11-03)

- Adaptación profunda del estado del sistema y la limpieza a la sandbox de App Store: En entornos restringidos, el panel de estado activa automáticamente el modo dual para mostrar aplicaciones en ejecución mediante NSWorkspace con iconos y estado en primer plano (Fixes #102, #104); corrección de limitaciones de recorrido en cachés de navegadores y cálculo exacto de tamaños conocidos en la limpieza (Fixes #101, #103)
- Normalización de etiquetas de color de Finder y localización integral en 31 idiomas: Incorporación de funciones de normalización y traducción (`get_canonical_tag_name` y `localize_tag_name`) para limpiar sufijos de índice internos (`\n<id>`); compilación de traducciones estándar para los 7 colores de macOS (Rojo, Naranja, Amarillo, Verde, Azul, Violeta, Gris) en los 31 idiomas y visualización en tooltips de columnas
- Deselección masiva con Shift+Clic y optimización del diálogo de búsqueda: Soporte para Shift+Clic para deseleccionar rangos de archivos de forma ágil sin perder la selección previa (Fixes #96, #99); enfoque automático en el campo de nombre al abrir la búsqueda (Fixes #94, #98); corrección de cancelaciones accidentales de búsqueda al pulsar Enter (Fixes #95, #97); ajuste de espaciado en pestañas y unidades
- Modernización de flujos de trabajo CI/CD de compilación y pruebas: Actualización de los ejecutores de GitHub Actions en la nube para macOS a la versión `macos-latest`, garantizando compatibilidad con las herramientas más recientes y preservando la matriz de validación en x86_64

## 2.4.5 (2026-10-31)

- Cuadro de autenticación de red inteligente y retención de credenciales de sesión: Incorporación del cuadro de diálogo (`NetworkPasswordDialog`) con alternancia de visibilidad de contraseña y opción de guardado en el Llavero del sistema; implementación de un comprobador de credenciales (`resolve_or_prompt_network_credentials`) que solicita contraseñas al navegar a conexiones SFTP, FTP, SMB o WebDAV no recordadas y permite revertir la navegación con seguridad; corrección de la pérdida de contraseñas temporales al guardar en el gestor de conexiones, reteniéndolas en memoria (`VFSSessionCache`) durante la sesión actual
- Ordenación por columnas al hacer clic en el panel de red VFS y sincronización bidireccional: Implementación completa del método `sort()` en `VfsTableModel`, coincidiendo con las columnas del panel local (Nombre, Extensión, Tamaño, Fecha de modificación, Atributos) y manteniendo las carpetas siempre en la parte superior; activación del clic en encabezados mediante `DividerHeaderView` (`sectionsClickable`) y sincronización en tiempo real de las flechas indicadoras con el menú principal y los atajos
- Auditoría integral de conexiones de red, manejo de errores y ajustes avanzados: Eliminación total de la recursión mutua entre `VFSSessionCache.disconnect` y `VFSManager.remove_from_cache` al desconectar; mejora de la subida continua por WebDAV con cabecera `Content-Length` explícita, cierre seguro de respuestas y eliminación de archivos parciales ante cancelaciones; refuerzo de las comprobaciones de estado y contextos de error en las tareas de descarga, subida, eliminación y montaje de Samba; estandarización de opciones avanzadas (validación SSL/TLS, modo pasivo PASV) en los 31 idiomas admitidos

## 2.4.4 (2026-10-31)

- Protección del ciclo de vida de hilos QThread y prevención de caídas por GC: Implementación de un mecanismo global de seguridad para `QThread` basado en la resurrección de objetos (PEP 442), eliminando por completo los bloqueos fatales `SIGABRT` («QThread: Destroyed while thread is still running») cuando el recolector de basura (GC) destruía hilos activos prematuramente; mejora de las rutinas de cierre en `FileSystemModel` con `safe_qthread_cleanup`
- Atajos globales sin permisos mediante Carbon y normalización de la tecla Option: Migración de los atajos globales en macOS a la API nativa de Carbon `RegisterEventHotKey`, permitiendo su activación inmediata sin necesidad de otorgar permisos de accesibilidad en los Ajustes del Sistema; resolución total de conflictos entre la tecla Option (⌥) y las teclas muertas o caracteres acentuados, con detección de conflictos en preferencias
- Corrección de iconos en alta resolución en el Dock de macOS: Solucionado el problema por el cual el icono de la aplicación aparecía borroso en el Dock de macOS debido al submuestreo de Qt; inyección nativa de iconos de alta fidelidad mediante la interfaz AppKit `NSApplication.setApplicationIconImage_`
- Restauración de compatibilidad con macOS 12 (Monterey) y ajuste de dependencias: Ajuste preciso en los requisitos de PySide6 para restablecer y garantizar la compatibilidad con macOS 12 (Monterey), asegurando un rendimiento estable tanto en sistemas recientes como anteriores

## 2.4.3 (2026-10-30)

- Herramienta avanzada de búsqueda de archivos y carpetas modificados recientemente: Nueva herramienta del sistema «Cambios recientes» impulsada por comandos puente nativos; admite filtros de tiempo (1 hora, 24 horas, 7 días, 30 días) y de tamaño mínimo (>1 MB, >10 MB, >100 MB, >1 GB); aprovecha los metadatos de Spotlight de macOS para acelerar la búsqueda; incluye filtrado instantáneo, apertura en Finder o panel con doble clic y envío masivo a la Papelera
- Renombrado automático seguro al pegar y mayor fiabilidad en almacenamiento en la nube: Añade automáticamente un sufijo numérico (ej. `nombre (1).ext`) ante colisiones de nombres al pegar archivos o carpetas, evitando sobreescrituras accidentales (Fixes #92); restaurada la detección de Google Drive en sistemas de archivos virtuales (Fixes #87, #91); empaquetado completo de dependencias de Dropbox en las compilaciones de macOS (Fixes #90)
- Auditoría integral de los 31 idiomas y estandarización de terminología: Revisión minuciosa de los catálogos PO en los 31 idiomas admitidos, solucionando errores de escape en saltos de línea y corrigiendo traducciones automáticas (Fixes #88, #93); unificación de términos profesionales de gestión de archivos y recompilación de diccionarios binarios `.mo`
- Refinamiento de la experiencia nativa en macOS y estética visual: Orden de botones en cuadros de diálogo de confirmación alineado con las directrices de macOS («Sí/Aceptar» antes de «No/Cancelar»); eliminación de líneas divisorias superfluas en las pestañas para un diseño más limpio; corrección de la borrosidad del icono en el Dock de macOS causada por el submuestreo de Qt y mayor contraste en los divisores de cabecera

## 2.4.2 (2026-10-26)

- Renovación del limpiador del sistema y limpieza selectiva por aplicación: Nuevos modos de agrupación (por aplicación o por categoría) para inspeccionar y eliminar cachés y registros por aplicación (Fixes #85); cálculo preciso del espacio excluyendo elementos desconocidos, comprobación previa de permisos e indicadores visuales de estado (Limpiado 0 B, mensajes de error en tooltips); botones «Mostrar en Finder» y «Abrir en el panel» con soporte para doble clic; dimensiones unificadas con el analizador de espacio en disco
- Puente privilegiado atbsys y seguridad en métricas de almacenamiento: Sincronización de las verificaciones de seguridad de Mole para los planes de limpieza y desinstalación (Fixes #80); garantiza el cumplimiento estricto del plan confirmado, protege datos personales/compartidos y almacena planes en ubicaciones con permisos de escritura en la sandbox de la App Store; mejoras en el cálculo de enlaces físicos, clones APFS, muestreo de CPU y tiempos de espera
- Flujo de empaquetado para macOS y validación multiarquitectura reforzados: Alineación de versiones y metadatos de compilación en todos los módulos; selección fija de cadenas de herramientas Go y Qt compatibles con macOS 12+; corrección de la verificación de cortes Mach-O en equipos x86_64 con el parámetro `-arch all`; protección contra bytes de relleno en el análisis de firmas y cancelación rigurosa del empaquetado ante fallos
- Interacción de paneles, iconos contextuales y refinamiento de traducciones: Corrección del molesto salto del foco y del desplazamiento hacia arriba al eliminar archivos o actualizar la lista (Fixes #81, #82), desplazando suavemente el foco a la fila adyacente y conservando la posición de la barra; incorporación de iconos vectoriales claros para todas las opciones del menú contextual (Fixes #83, #84); optimización de la barra de estado del visor CSV y revisión de terminología en los 31 idiomas

## 2.4.1 (2026-10-24)

- Renovación de la interacción de encabezados y divisores de columna al estilo Finder: Incorporación del componente `DividerHeaderView` para los encabezados de lista de archivos, trazando sutiles divisores verticales semitransparentes centrados entre columnas para una separación limpia sin bordes pesados; rediseño de `HeaderResizeCursorController` con una zona de tolerancia de 8 px y separación nítida entre la ordenación por clic y el redimensionamiento, eliminando parpadeos del cursor y conflictos de gestos
- Optimización de rendimiento y prevención de bloqueos al cancelar en Preferencias: Optimización de la lógica de cierre del diálogo de opciones, revirtiendo el tema global únicamente si se modificó realmente durante la vista previa; evita el recálculo masivo de hojas de estilo y el repintado innecesario de todos los controles de la interfaz al descartar la configuración sin cambios de tema
- Actualización de iconos de alta resolución y corrección del empaquetado en macOS: Actualización de los recursos gráficos del logotipo oficial a mayor nitidez; corrección de un error en los scripts de compilación de DMG / PKG y Nuitka donde `AppIcon.icns` se eliminaba por error durante la limpieza; soporte de detección adaptativa desde `.app/Contents/Resources/` para garantizar la correcta visualización del icono en el Dock y Finder

## 2.4.0 (2026-10-23)

- Renovación de pestañas en diseño de cápsulas tipo tarjeta nativo de macOS: Rediseño completo de las barras de pestañas en cápsulas redondeadas independientes con fondo acanalado y divisores finos, corrigiendo bordes irregulares y cortes; jerarquía visual definida entre panel activo (cápsula azul) e inactivo (gris neutro); incorporación de iconos vectoriales para pestañas bloqueadas, inicio, raíz y búsquedas; altura estandarizada de 28px alineada al píxel con los selectores de unidades (Fixes #78, #79)
- Detección inteligente de codificación en el visor y editor: Nuevo motor de reconocimiento (`encoding_utils`) que integra comprobación de BOM, análisis de chardet y heurísticas de páginas de códigos; erradicación total de caracteres corruptos al abrir documentos en GBK, GB18030, Big5, Shift-JIS y EUC-KR en el visor universal (F3) y el editor (F4)
- Aligeramiento de arquitectura y drástica reducción de tamaño del instalador: Supresión completa de la dependencia pesada `opencv-python-headless` (ahorro superior a 70 MB), migrando el procesamiento de imágenes y la eliminación de marcas de agua a Pillow y CoreImage nativo de Apple; eliminación de bibliotecas accesorias (libtesseract, libx265), reduciendo significativamente el tamaño del DMG/PKG y el consumo de memoria
- Auditoría de seguridad y refuerzo integral del sistema: Se eliminó el riesgo de truncado de archivos al copiar sobre el mismo destino físico; protección estricta de enlaces simbólicos, avisos de solo lectura y sincronización de reemplazo con caracteres multiocteto y Emoji en el editor; mejoras en el escape de rutas con `cd`, resolución de conflictos en renombrado múltiple, cancelación inmediata de sumas de comprobación, extracción 7z más robusta y corrección de caídas por alineación de escaneo de imágenes

## 2.3.9 (2026-10-22)

- Perfeccionamiento del tema predeterminado y modernización visual: Incorporación de tokens semánticos de diseño y pautas de contraste con adaptación fluida a los modos claro y oscuro; restauración de iconos coloridos, estilo clásico azul y armonización visual entre elementos activos, marcados y con resaltado translúcido al pasar el ratón; barra de herramientas completa con desbordamiento nativo y preservación de barras personalizadas; selector de unidades ligeramente ampliado con barras de capacidad verdes; barra de comandos semánticos oculta por defecto, ventanas de marcadores contenidas en los paneles y distintivos de atajos unificados
- Detección inteligente de codificación en archivos y copia en paneles ZIP: Erradicación definitiva de nombres ilegibles en archivos comprimidos con codificaciones distintas de UTF-8 (GBK, GB18030, CP936, etc.) al empaquetar o descomprimir (Fixes #74); detección automática de juegos de caracteres al explorar y extraer archivos ZIP; compatibilidad completa para copiar elementos seleccionados desde paneles virtuales ZIP
- Límite de anchura máxima en sincronización de directorios y estabilidad: Se definió un ancho máximo en el diálogo de sincronización para evitar que la tabla se expanda horizontalmente sin límite en comparaciones masivas (Fixes #76); consolidación del algoritmo de comparación y robustez en plataformas ARM64 y x86_64
- Mayor accesibilidad (a11y) y acceso al terminal en el menú contextual: Asignación de nombres accesibles a todas las acciones de la barra de herramientas y soporte de navegación por teclado; nueva acción «Abrir terminal del sistema» en el menú contextual para iniciar sesiones en el directorio activo; catálogos de 31 idiomas actualizados para los nuevos controles y estados de capacidad

## 2.3.8 (2026-10-20)

- Renovación de la interacción del panel de archivos y jerarquía visual: Rediseño del delegado de renderizado con resaltado translúcido y bordes redondeados para diferenciar con total claridad el desplazamiento del ratón (Hover) de la selección activa de archivos (Fixes #72); supresión del retardo al hacer clic derecho preservando la selección actual (Fixes #60); incorporación de las acciones «Nuevo archivo» (Shift+F4) y «Nueva carpeta» (F7) directamente en el menú contextual con localización completa en 31 idiomas (Fixes #61, #70); restablecimiento automático de selecciones al cambiar de ruta para evitar operaciones involuntarias entre carpetas (Fixes #67)
- Ejecución en el terminal desde la línea de comandos y navegación ágil: Al pulsar Intro sobre un comando en la línea inferior se inicia automáticamente el terminal del sistema (Terminal.app / iTerm2) ejecutándolo en el directorio actual (Fixes #63); la introducción de rutas o del comando `cd` navega fluidamente con escape seguro de espacios y caracteres especiales
- Gestión integral del ciclo de vida de memoria y búferes circulares de telemetría: Aplicación estricta de `WA_DeleteOnClose` y destrucción explícita en el visor universal (F3), editor (F4) y todos los diálogos modales para erradicar fugas de memoria tras usos continuados; uso de `WeakMethod` en notificaciones de i18n, ruptura de referencias cíclicas en DiskTreeNode e introducción de caché LRU para QIcon; implementación de búferes circulares de 120 muestras y reutilización de widgets en el panel de estado del sistema para eliminar fluctuaciones de memoria
- Corrección de guardado en la barra de herramientas y sincronización en sandbox: Solución a un error que provocaba la sobreescritura y pérdida de nuevos botones al configurar la barra de herramientas intermedia (Fixes #62); sincronización de los avisos de acceso total al disco (FDA) en la barra de estado con el menú de configuración

## 2.3.7 (2026-10-16)

- Integridad de ejecución en macOS y refuerzo del cierre de la aplicación: Se añadieron las importaciones faltantes de `os`, `sys` y `traceback` en los módulos de plataforma y registro, erradicando fallos por `NameError` en modo autónomo; optimización de `MainWindow.closeEvent` eliminando desconexiones redundantes de señales para asegurar una terminación limpia sin errores de segmentación `SIGSEGV`
- Simplificación del asistente de acceso total al disco (FDA) y alternativa defensiva: Se oculta automáticamente el botón de preferencias cuando la función nativa de arrastrar para conceder permisos está disponible, actualizando el estado a «Acceso total al disco concedido ✓» al activarse; incorporación de un mecanismo de respaldo que reactiva el botón si la ventana nativa de Cocoa no se muestra, garantizando la concesión fluida de permisos en cualquier situación

## 2.3.6 (2026-10-16)

- Fijación del compilador Nuitka y erradicación de fallos en Apple Silicon (ARM64): Bloqueo de Nuitka en la versión estable 4.2.2 en todos los flujos de CI, subsanando una corrupción crítica de memoria (`SIGSEGV / EXC_BAD_ACCESS`) introducida por Nuitka 4.3 en PySide6/Shiboken; incorporación de aserciones de integridad en `smoke_test.py` para señales/slots de Qt y la lista libre del compilador; sincronización estricta de los scripts de empaquetado con los pipelines de CI
- Blindaje del ciclo de vida de ventanas y bandeja del sistema en macOS 15 Sequoia: Rediseño de la restauración de ventana, activación (`activate_app`) y visibilidad en el Dock para impedir que WindowServer despache eventos `FocusWindowEvent` erróneos en entornos headless o de pruebas; aislamiento y detención segura de los hilos del detector de atajos globales pynput evitando fugas de ganchos `CGEventTap`; limpieza del portapapeles al salir para erradicar fallos en el destructor de `QMimeData`
- Mayor estabilidad en la batería de pruebas y optimización de CI: Supresión de fallos de segmentación intermitentes al finalizar pruebas de pytest para la bandeja y ventana principal; agilización de los flujos de CI omitiendo la compilación completa cuando solo se modifican archivos de documentación

## 2.3.5 (2026-10-15)

- Integración nativa de almacenamiento en la nube Google Drive y Dropbox con OAuth 2.0: Soporte completo para los sistemas de archivos virtuales Google Drive (`gdrive://`) y Dropbox (`dropbox://`); incorporación de perfiles de nube en el Administrador de conexiones con credenciales personalizadas Client ID / Client Secret y autenticación ágil OAuth 2.0 en el navegador; optimización de rutas rápidas para transferencias en streaming, caché de cuota de disco y carga diferida con guardado automático de conexiones
- Gestión de seguridad centralizada en el llavero y exportación/importación cifrada de credenciales: Reorganización del espacio de nombres del llavero de macOS para suprimir solicitudes redundantes al inicio y consolidar la persistencia de licencias y claves; nueva función de importación y exportación de credenciales cifradas con contraseña para migraciones seguras entre equipos, localizada en 31 idiomas
- Refuerzo de estabilidad en Nuitka y mejoras en la compresión Zip en streaming: Corrección de fallos esporádicos al iniciar binarios generados con Nuitka y ampliación de las pruebas de humo automatizadas en CI; optimización del motor de streaming Zip del archivador y prevención del vaciado de paneles durante la invalidación de caché de nube
- Solución de condiciones de carrera en el ordenamiento y guía detallada de configuración en la nube: Corrección de problemas de concurrencia en las pruebas de ordenamiento natural y de carpetas (Fixes #58); ampliación del capítulo 6 del manual de usuario con tutoriales paso a paso para configurar las API de Google Drive y Dropbox y recomendaciones de seguridad

## 2.3.4 (2026-10-13)

- Renovación del asistente de permisos de sandbox y flujo de autorización unificado: Se restauró e integró la autorización del directorio de inicio (`~`) y de las unidades externas (`/Volumes`) en un flujo de trabajo simplificado con un solo botón («Conceder permisos»); nuevo mecanismo de promoción inteligente de rutas que eleva automáticamente las solicitudes de subcarpetas a la raíz del usuario o del volumen y persiste los marcadores con ámbito de seguridad, eliminando por completo los avisos reiterados de permisos en el sandbox de macOS
- Traducción nativa de botones de diálogo estándar y refuerzo multilingüe en 31 idiomas: Implementación del traductor `_GettextQtTranslator` para interceptar y traducir dinámicamente mediante gettext los botones estándar de Qt (Sí, No, Aceptar, Cancelar, Guardar, Descartar, Aplicar, Cerrar, Abrir, Restablecer), eliminando los aceleradores de teclado (`&`); incorporación de recarga dinámica de idioma (`retranslate_ui`) en las páginas de preferencias (barra de herramientas, atajos, pestañas favoritas, actualización automática), el administrador de conexiones y el visor de colas; actualización y compilación de los catálogos `.po`/`.mo` para los 31 idiomas con pruebas automatizadas

## 2.3.3 (2026-10-10)

- Renovación del compresor, archivado independiente y progreso en streaming: Opción «Crear un archivo comprimido independiente para cada elemento seleccionado» para empaquetar por lotes; seguimiento fluido del progreso en streaming para archivos grandes (≥1 MB) en Zip, Tar y 7z; resolución de colisiones segura para subprocesos (Sobrescribir, Omitir, Autorrenombrar, Cancelar), tolerancia a fallos y gestión fiable de enlaces simbólicos, con traducción en 31 idiomas
- Restauración desde la bandeja del sistema y atajo global de macOS blindado: Restauración exacta de posición, tamaño y estado maximizado de la ventana al reactivarse desde la bandeja; el menú contextual no activa indebidamente la ventana principal; optimización del atajo global de apertura/ocultación en macOS con normalización de la tecla Option y caché en el hilo principal para erradicar aserciones en macOS Sequoia; opción dinámica de minimizar a la bandeja en Preferencias
- Selector de unidades y ventanas de información de volumen mejoradas: Muestra etiquetas de volumen nativas e iconos de disco de hardware en la barra de unidades; cuadros emergentes detallados con punto de montaje, sistema de archivos, espacio libre y capacidad total
- Integridad de compilación con Nuitka y pruebas de humo automatizadas: Inclusión de `--include-package=atbcmder` en todos los scripts de compilación para suprimir errores `ModuleNotFoundError` con diálogos de carga diferida; nuevo modo `--smoke-test` headless integrado en la generación de DMG, PKG de App Store e integración continua para garantizar paquetes infalibles
- Estreno de la página web oficial multilingüe: Publicación del portal web oficial con enrutamiento inteligente de idiomas (español, inglés, chino, japonés, coreano) para mostrar la potencia del gestor de doble panel y la experiencia nativa en macOS

## 2.3.2 (2026-10-07)

- Optimización avanzada de memoria en tiempo de ejecución de PySide6 y compactación de memoria en macOS: Implementación de carga diferida mediante proxys (`_make_lazy_dialog`) y exportaciones PEP 562 para reducir drásticamente el consumo de memoria residente; encapsulación de llamadas a Cocoa/PyObjC en `objc.autorelease_pool()` para erradicar la fuga gradual de memoria durante el sondeo de etiquetas de Finder; integración del mecanismo nativo Darwin `malloc_zone_pressure_relief` para compactar el montón y devolver memoria al sistema en reposo o al cerrar ventanas; limitación de hilos del generador de miniaturas a 4 y optimización de caché de iconos
- Restauración del cursor parpadeante y foco automático en el visor F3 y editor F4: Corrección de la pérdida de foco al abrir el visor y editor, situando automáticamente el foco en el búfer de texto para permitir la edición o navegación inmediata con el teclado; recuperación del cursor parpadeante de 1px visible, desacoplamiento de las opciones de cursor entre visor y editor, y atajo F6 (`cm_ShowCaret`) para alternar la visibilidad del cursor en el visor universal
- Refuerzo del ciclo de vida de recursos y actualización de documentación: Incorporación del atributo `WA_DeleteOnClose` en el visor universal para garantizar la destrucción total del componente al cerrarse; actualización del manual de usuario y capturas ilustrativas

## 2.3.1 (2026-10-06)

- Optimización de la guía de permisos de sandbox y reposicionamiento inteligente de ventana: Al solicitar acceso total al disco (FDA) y abrir Ajustes del Sistema, el diálogo se redimensiona y se desplaza automáticamente hacia la izquierda de la pantalla, situándose en paralelo con la ventana de macOS sin solapamientos
- Guía paso a paso clara y recordatorio de reinicio: Mensajes rediseñados con instrucciones numeradas del 1 al 4 (localizar o añadir ATBCmder, activar el interruptor, cerrar y reiniciar la aplicación) recordando con claridad que los permisos surten efecto tras el reinicio
- Sincronización del glosario y catálogos de traducción en 31 idiomas: Actualización exhaustiva del glosario de términos y recompilación de los catálogos `.po` y `.mo` para los 31 idiomas admitidos, ofreciendo una experiencia de bienvenida impecable en todo el mundo

## 2.3.0 (2026-10-05)

- Etiquetas de color nativas de macOS Finder y sincronización en vivo: Integración profunda con las API de macOS Foundation (`NSURLTagNamesKey`) y `NSWorkspace` para mostrar etiquetas de puntos de color en los paneles de archivos; compatible con ordenación según la jerarquía de Finder, sondeo del área visual cada 2 segundos para sincronización en tiempo real, columna configurable en Preferencias y localización completa de los nombres de colores
- Renovación profunda de la sincronización de directorios (`cm_SyncDirs`): Rediseño estructural del panel eliminando bloqueos de interfaz e incorporando un diálogo específico de errores (`SyncErrorsDialog`); incluye intercambio de carpetas, eliminación bidireccional (`OP_DELETE_BOTH`), sintaxis de exclusión mediante pleca `|`, estadísticas de selección en directo, exportación a CSV, submenús de selección, «Mostrar en Finder» y persistencia de geometría de ventana y columnas
- Tarjetas de información interactivas con efecto cristal esmerilado Apple HIG: Arquitectura centralizada de tooltips con diseño de cristal translúcido al 80 % adaptado a los modos claro y oscuro de macOS; cobertura unificada en barra principal, divisor, barra de navegación, teclas de función Fx y diálogos con distintivos de atajos nativos de macOS suprimiendo ventanas emergentes redundantes
- Total conformidad con atajos nativos de macOS y eliminación de conflictos: Símbolos y descripciones de atajos adaptados fielmente a los estándares de macOS con estricta sincronización entre menús y barras de herramientas; resolución de conflictos históricos 1 a 1 y deduplicación automática en opciones, registro de comandos y almacenamiento XML
- Cobertura de traducción del 100 % en 31 idiomas y ampliación de demostraciones: Se alcanzó el 100 % de cobertura lingüística y revisión exacta de formas plurales en los 31 idiomas; el visor universal de archivos (F3) incorpora el botón «Abrir en modo texto» y se despliega el nombre completo al pasar el ratón sobre archivos truncados; ampliación de scripts de demostración con filtro rápido, multirrenombrado, VFS de archivos comprimidos, sincronización y vista de árbol

## 2.2.0 (2026-10-03)

- Ergonomía en la barra de herramientas principal y degradados Apple HIG: Iconos ampliados a 38px y altura de barra optimizada a 42px para evitar deformaciones y facilitar el clic en pantallas Retina; nuevos iconos con degradados de color Apple HIG y mayor contraste; escala equilibrada entre la barra principal y central
- Conexión total de preferencias y corrección del editor de código: Conexión exhaustiva de configuraciones previas (zoom de fuentes, opciones por defecto del compresor, sangría automática, ancho de línea del visor); corrección permanente del tamaño de tabulación (`tab_size`) y sangría en `CodeEditorWidget`
- Gestión de memoria y optimización avanzada del rendimiento: Renovación de la memoria caché de iconos y metadatos con inicialización diferida de componentes pesados; ciclo de vida reforzado con referencias débiles para erradicar fugas de memoria en sesiones prolongadas
- Prevención de bloqueos en diálogos y estabilidad de foco en árbol: Se corrigieron bloqueos intermitentes al cerrar `ArchiveDialog` y `SplitLinkDialog`; se mantiene de forma continua el foco del teclado en la pestaña activa al cambiar o navegar en el modo de árbol (Tree View)
- Optimización de empaquetado Nuitka y prevención de errores de inicio: Mejora sustancial en los scripts de empaquetado DMG, reduciendo el consumo de memoria durante la compilación y el peso final de la app; corrección de parámetros para asegurar un arranque infalible

## 2.1.0 (2026-10-02)

- Rediseño Apple HIG de la barra de unidades y pestañas: Renovación completa de la barra de unidades y botones de navegación con controles sin bordes al estilo Apple; la barra de ruta y pestañas se actualizaron con superficies tonales Apple HIG, logrando una estética nativa y pulida en macOS
- Steppers modernos HIG, notas en cápsula y paginación: Los campos numéricos (QSpinBox / QDoubleSpinBox) adoptan selectores paso a paso integrados de macOS HIG; se incorporaron notas flotantes en cápsula translúcida posicionadas bajo los iconos; adaptación de iconos y paginación a estándares HIG
- Barra de herramientas vertical y mejoras en miniaturas: Se agregó un icono exclusivo para «Igualar destino a origen (`cm_TargetEqualSource`)» en la barra central; se corrigió el orden de superposición de las marcas de selección en miniaturas; se solucionó el desbordamiento de botones de zoom en el visor de imágenes
- Revisión integral y armonización terminológica en los 31 idiomas: Auditoría minuciosa de textos, menús y cuadros de diálogo en todos los 31 idiomas admitidos, corrigiendo inconsistencias para una experiencia plenamente nativa
- Optimización de herramientas de desarrollo e infraestructura CI/CD: Estandarización de flujos de traducción (`atb-python-i18n`), perfeccionamiento de la resolución de credenciales auxiliares y fortalecimiento del aislamiento de pruebas en la integración continua

## 2.0.0 (2026-09-28)

- 🎉 Hito arquitectónico mayor de ATBCmder 2.0: Marca la madurez definitiva de la moderna arquitectura del administrador de archivos de doble panel, fusionando un flujo de trabajo clásico centrado en el teclado con el rendimiento y diseño nativo de macOS
- Localización global completa en los 31 idiomas: Traducción nativa exhaustiva del proceso de permisos y del panel flotante Drag-to-Grant en todos los 31 idiomas admitidos; recompilación de catálogos binarios .mo e incorporación de pruebas de regresión multilingües
- Concesión revolucionaria de acceso total al disco «Drag-to-Grant»: Panel Cocoa NonactivatingPanel que permite arrastrar el icono directamente a Ajustes del Sistema sin alterar el foco; el asistente se acopla junto a los ajustes ofreciendo «Salir y volver a abrir», sin temporizadores forzados
- Perfeccionamiento del flujo de doble panel e interacción: El doble clic en el divisor o barra central iguala al instante los paneles a un ratio equilibrado de 50:50; la barra de herramientas principal integra la cápsula de monitorización del sistema con cierre rápido y menú contextual
- Editor de texto moderno y potente suite del sistema ATBSys: El editor integrado incorpora compatibilidad total con teclas Inicio/Fin en macOS y Smart Home; integración fluida con el demonio Go `atbsys` para limpieza de datos en 64 bits y desinstalación profunda de aplicaciones

## 1.9.9 (2026-09-27)

- Concesión de acceso total al disco mediante arrastrar y soltar (Drag-to-Grant): Innovador panel flotante basado en Cocoa NonactivatingPanel que permite arrastrar el icono directamente a Ajustes del Sistema sin perder el foco; el diálogo de guía se alinea automáticamente junto a Ajustes del Sistema y ofrece «Salir y volver a abrir» tras conceder el permiso, eliminando los reinicios forzados por temporizador
- Nivelación rápida 5:5 de paneles dobles y mejoras en la barra central: Un doble clic en la barra intermedia o en el divisor restablece al instante los paneles en una proporción exacta de 50:50 con información sobre herramientas localizada; se eliminaron fugas de suscripciones de idioma y bloqueos del cursor del ratón
- Ergonomía del teclado en el editor (Home/End e inicio inteligente): El editor integrado ahora admite plenamente las teclas Inicio y Fin en macOS con función «Smart Home» (alterna entre el primer carácter sin espacios y el inicio absoluto de la línea)
- Control de la cápsula de estado del sistema y menú contextual: La cápsula de estado del sistema está visible por defecto en la barra de herramientas principal con un botón de cierre rápido (×); se añadió un menú contextual de clic derecho para alternar fácilmente los componentes de la barra
- Paridad de ordenación mixta de carpetas y renderizado de fuentes optimizado: El modo de ordenación mixta (`sort_folder_mode = mixed`) intercala de forma continua archivos y carpetas en todas las columnas; se eliminaron pseudo-fuentes para reducir la carga de CoreText y se perfeccionó la interacción del tutorial

## 1.9.8 (2026-09-24)

- Precisión de 64 bits (>2 GB) en herramientas del sistema y mejoras del desinstalador: Se corrigió el desbordamiento de señales de enteros de 32 bits y la pérdida de precisión de 64 bits al informar tamaños de limpieza superiores a 2 GB; se añadió la visualización y ordenación por fecha de instalación en el desinstalador de aplicaciones
- Cumplimiento del sandbox de Mac App Store y propagación del directorio personal real: Transmisión del directorio de inicio real del usuario (`real_home`) al puente `atbsys` para una detección precisa de archivos residuales bajo App Sandbox; refuerzo de la elevación de permisos, ejecución de terminal y scripts conforme a las directrices de revisión de App Store
- Controles de diseño en preferencias y correcciones en favoritos de directorios (Hotlist): Se añadieron controles de visibilidad de diseño en Preferencias generales y se desactivó por defecto la cápsula de estado del sistema en la barra de herramientas principal para una interfaz más limpia; se corrigieron los menús desplegables vacíos y la retraducción dinámica en las opciones de Hotlist
- Unificación terminológica y selector de idioma mejorado: Se estandarizó la traducción al chino de «Directory Hotlist» como «路径收藏夹» y se mejoró el selector de idioma en Preferencias mostrando tanto el nombre nativo como el nombre traducido
- Preservación de ACL del llavero de macOS y fiabilidad de copia por flujo: Se conservaron las listas de control de acceso (ACL) existentes en el Llavero de macOS y se eliminaron las escrituras redundantes al iniciar para evitar solicitudes repetidas de autorización; se garantizó la emisión determinista de `operation_completed` antes de finalizar el hilo en `StreamCopyWorker`

## 1.9.7 (2026-09-23)

- Aplicación inmediata de preferencias en tiempo de ejecución (Hot Reload): Todas las configuraciones en 7 páginas principales (Operaciones de archivos, Editor, Visor, Búsqueda rápida y filtro, Pestañas, Iconos y Ordenación) ahora surten efecto al instante sin reiniciar la aplicación; se agregó el modo de ordenación de carpetas (Carpetas primero, Archivos primero, Mezclado)
- Seguridad y paridad en la sincronización de directorios: Auditoría integral de la sincronización de directorios (Sync Dirs) alineada con la semántica clásica de doble panel; comprobaciones de estado bidireccionales reforzadas para evitar riesgos de sincronización asimétrica
- Información sobre herramientas inteligente para nombres truncados con precisión CJK: Las notas flotantes ahora se muestran exclusivamente cuando el nombre se recorta con puntos suspensivos por falta de espacio; cálculo exacto del ancho de caracteres CJK para evitar errores de detección
- Perfeccionamiento del flujo de trabajo de doble panel: La compresión y extracción mediante clic derecho establece por defecto el panel opuesto como destino con foco en el botón Iniciar; optimización del diálogo de confirmación de eliminación; restitución del cursor de mano en la barra de herramientas central
- Directorio de inicio real y acceso total al disco (FDA) en el sandbox de MAS: Implementación del mecanismo `real_home` para resolver con precisión la carpeta de usuario y los favoritos bajo App Sandbox; corrección de la detección de Acceso total al disco (FDA) con cierre automático tras autorización; métricas de CPU adaptadas con Mach host statistics

## 1.9.6 (2026-09-21)

- Modo de cambio de tamaño personalizado en el editor de imágenes: Se añadió el modo «Tamaño personalizado (Custom Size)» al diálogo de redimensionamiento, permitiendo ingresar directamente los píxeles de ancho y alto con bloqueo de relación de aspecto opcional para un escalado exacto
- Refuerzo de seguridad en el sandbox y cumplimiento para Mac App Store: Cumplimiento riguroso de las directrices de revisión de Apple 2.4.5(v) y 2.5.2; se eliminaron las solicitudes de autorización del directorio raíz en modo sandbox y se deshabilitaron la interfaz y la lógica de terminación de procesos (SIGKILL/SIGTERM) en la versión de App Store
- Desbordamiento adaptativo en la barra de herramientas y estabilidad de Diff Viewer: Se incorporó la gestión automática del desbordamiento en la barra de herramientas principal para agrupar botones excedentes en un menú desplegable en pantallas reducidas; se solucionó un bloqueo intermitente en el visor de diferencias en macOS x86
- Localización del menú «Herramientas» en los 30 idiomas: Traducción completa y pulida del menú superior «Herramientas (Tools)» y sus opciones en los 30 idiomas disponibles
- Rendimiento de la interfaz y robustez en CI/CD: Eliminación de referencias residuales en el panel de texto para acelerar drásticamente el cambio de temas; actualización de los flujos de trabajo de CI para admitir ejecutores ARM64 parametrizados y reintentos automáticos en la transferencia de artefactos

## 1.9.5 (2026-09-19)

- Herencia de App Sandbox para ejecutables auxiliares en Mac App Store: Se incorporaron permisos dedicados (`com.apple.security.app-sandbox` y `com.apple.security.inherit`) para todos los ejecutables auxiliares (como el binario de herramientas del sistema `atbsys`) en `Contents/MacOS/`, garantizando que los procesos secundarios hereden las políticas de seguridad del contenedor principal y cumplan plenamente las directrices de revisión de Mac App Store
- Firma de código con Hardened Runtime para ejecutables en DMG: Activación de Hardened Runtime (`--options runtime`) junto con sus permisos correspondientes en todos los ejecutables Mach-O auxiliares para distribuciones DMG, asegurando el cumplimiento riguroso de los estándares de firma Developer ID y notarización de Apple
- Depuración de estructura del paquete y pruebas de integración: Eliminación automática de directorios de binarios redundantes (`Contents/Resources/bin`) para optimizar el bundle; se agregaron pruebas de integración automatizadas para validar los permisos de sandbox, Hardened Runtime y la integridad de los scripts de empaquetado

## 1.9.4 (2026-09-19)

- Suite de herramientas y mantenimiento del sistema ATBSys: Integración nativa completa de herramientas de mantenimiento del sistema, incluyendo una cápsula de estado en la barra de herramientas principal (monitoreo en tiempo real de CPU, memoria, disco y velocidad de red con menú contextual de pausa/intervalo/ocultar y selector en preferencias), panel integral de estado del sistema (métricas de recursos y gestión de procesos con finalización/forzado de cierre mediante clic derecho), analizador de espacio en disco (visualización jerárquica Treemap, ordenación interactiva por columnas, acciones de mostrar en Finder/enviar a la papelera y exportación de informes a CSV/TXT), limpiador seguro en dos etapas (análisis y limpieza de cachés de usuario, registros, archivos residuales, categorías Homebrew, CocoaPods, Docker y protección por lista blanca `~/.config/mole/whitelist`), y desinstalador profundo de aplicaciones con detección de residuos
- Motor nativo en Go de alto rendimiento y registros de auditoría: Impulsado por el binario independiente y ligero `atbsys` escrito en Go nativo, con comunicación asíncrona no bloqueante mediante QProcess; empaquetado como Universal Binary con integración total en el flujo de empaquetado y CI/CD; todas las operaciones de limpieza y desinstalación se registran de forma estructurada en registros de auditoría en el directorio de registros de ATBCmder
- Tutorial interactivo ampliado a 27 pasos: El plan de incorporación para principiantes se amplía con lecciones prácticas dedicadas a las utilidades del sistema; se rediseña el motor de resaltado de la barra de menús nativa de macOS para garantizar una alineación precisa e independiente del idioma seleccionado
- Localización exhaustiva a 30 idiomas y documentación oficial: Traducción completa de todas las utilidades ATBSys, menús de la cápsula, ajustes y tutorial en los 30 idiomas admitidos; guía de usuario en inglés ampliada con el Capítulo 7 («Chapter 7 System Tools & Maintenance»)
- Detalles de interfaz y robustez de empaquetado: Ensanchamiento de la cápsula de estado y de las etiquetas de velocidad de red para evitar el truncamiento de texto durante transferencias de alta velocidad; perfeccionamiento del diseño acoplado a la derecha y de la desvinculación de atajos; verificación de seguridad reforzada en la inyección de dylibs de arquitectura simple y universales en ejecutores macOS 12 x86_64

## 1.9.3 (2026-09-17)

- Vista previa de archivos .ini en el visor universal: Soporte nativo para previsualizar archivos de configuración `.ini` como texto plano en el Visor Universal (F3) y en la Vista Rápida (`Ctrl+Q` / `⌘Q`), facilitando la inspección directa sin abrir editores externos
- Empaquetado para App Store y firmado de bibliotecas dinámicas: Compilación e inyección automatizada de `libATBLicenseKit.dylib` en `Contents/Frameworks/` para compilaciones de Mac App Store y DMG; incorporación de firmado de código y notarización para bibliotecas dinámicas, mejora en la detección de rutas en tiempo de ejecución y fusión segura de binarios universales
- Estabilidad del tutorial interactivo: Se corrigieron los tiempos de espera y bloqueos en los pasos de navegación del hotlist de favoritos, se restablecieron correctamente los estados de transición pendientes y se desconectaron señales obsoletas para evitar fugas de eventos

## 1.9.2 (2026-09-17)

- Sistema de licencias y prueba StoreKit 2: Sistema nativo de compra y licencias de Mac App Store basado en Swift StoreKit 2, con seguimiento de prueba por días naturales, validación de recibos sin conexión y restauración de compras; insignia en la barra de herramientas, diálogo de pago y compatibilidad universal desde macOS 12+ (Apple Silicon e Intel)
- Ejecución de comandos Shell integrada: La barra de comandos inferior permite ejecutar comandos de shell directamente en el terminal del sistema (Terminal / iTerm2); autocompletado con Tab y navegación directa de paneles con `cd`
- Renovación de sincronización de carpetas y Diff por palabras: Sincronización (`cm_SyncDirs`) rediseñada en vista clásica de 7 columnas con integración de Diff por doble clic y prevención de pérdida de datos; el visor de diferencias añade resaltado por palabras/caracteres y navegación rápida
- Alineación con el almacenamiento de macOS y robustecimiento de VFS: Visualización de capacidad y espacio libre sincronizada con el panel "Almacenamiento" de macOS; VFS de red (SFTP/FTP/Samba/WebDAV) optimizado con comprobaciones de conexión, reconexión automática y FTPS; icono de bandeja minimalista monocromático

## 1.9.1 (2026-09-14)

- Nueva etapa de búsqueda rápida en el tutorial interactivo: El plan de aprendizaje se amplía a 25 pasos con entrenamiento práctico de búsqueda y filtrado rápido (`⌘S` / `Ctrl+S`); nuevo acceso en el menú Comandos y limpieza fluida de la interfaz superpuesta
- Robustecimiento del flujo de compilación CI: Restauración de la dependencia `ebooklib` para asegurar la visualización completa de EPUB; mejora de la limpieza del espacio de trabajo para evitar conflictos de permisos

## 1.9.0 (2026-09-13)

- Sistema de tutorial interactivo para principiantes: Nuevo recorrido de aprendizaje de 24 pasos con diálogo de bienvenida en el primer inicio (accesible desde "Ayuda → Tutorial interactivo"); incluye máscara de foco resaltado, tarjetas flotantes adaptativas y visualización dual de menú y atajos nativos
- Actualización de seguridad de red SFTP: Sustitución de la aceptación automática de claves por una estricta política TOFU (confianza en el primer uso); confirmación interactiva de huella SHA-256 para prevenir ataques MITM y guardado seguro en `known_hosts`
- Atajos de teclado nativos y navegación macOS: Corrección de conflictos en `Command+Arriba` (directorio superior) y `Command+Shift+F1` (vista en miniatura) con estandarización de símbolos macOS (⌘, ⌥, ⌃, ⇧)
- Rendimiento del núcleo y automatización de versiones: Optimización del emparejamiento de plantillas semánticas y autocompletado; rediseño de GitHub Actions con protecciones contra fallos del sandbox de AppKit

## 1.8.0 (2026-09-11)

- Asociaciones de archivos inteligentes y apps externas: Nuevo sistema de asociaciones (`extassoc.xml`) para configurar acciones, editores y visores externos por extensión; alternancia inteligente con macOS LaunchServices y diálogo "Abrir con"
- Transferencia de archivos grandes y protección contra desbordamiento de 64 bits: Eliminación de desbordamientos de enteros de 32 bits en señales de progreso para garantizar transferencias fluidas de archivos superiores a 2 GB
- Jerarquía unificada de salida con tecla ESC en visor: Control escalonado de la tecla ESC (barra de búsqueda → filtro → pantalla completa → cerrar ventana) para evitar conflictos de atajos
- Localización dinámica en tiempo real: La barra de teclas de función inferior (F3–F8) se actualiza de inmediato al cambiar el idioma en las preferencias sin necesidad de reiniciar

## 1.7.0 (2026-09-06)

- Visor universal y previsualización de Office: Soporte nativo para hojas de Excel (con carga virtual), documentos de Word (con paginación e imágenes) y presentaciones de PowerPoint (vista de diapositivas); soporte para SQLite, Markdown (con índice), Jupyter Notebooks, fuentes, archivos comprimidos y audio; desplazamiento continuo para archivos de texto gigantes
- Comparador visual de archivos (Diff): Herramienta integrada de comparación bidireccional con resaltado a nivel de caracteres, combinación de bloques, edición en directo y preservación de codificación
- Sistema de búsqueda avanzado: Búsqueda difusa por subcadenas y soporte regex por defecto; nueva pestaña "Enviar a lista (Feed to ListBox)"; renderizado fluido por lotes para evitar bloqueos con listas masivas
- Operaciones de archivos y mejoras de UI: Corrección de confirmaciones duplicadas en movimientos entre discos y bloqueos de cola; fecha de creación en propiedades; barra de herramientas vertical activa por defecto

## 1.6.2 (2026-09-03)

- Selección por marco y mejoras de interacción: Soporte para selección múltiple arrastrando el ratón (Rubberband) en vistas de tabla y miniaturas, y deselección haciendo clic en espacios vacíos
- Atajo de teclado global de ventana: Se añadió un atajo global configurable para mostrar/ocultar la ventana; corrección del registro de combinaciones de 4 teclas
- Corrección de restauración de Dock y bandeja en macOS: Se solucionó el fallo por el que hacer clic en el Dock tras minimizar a la bandeja no restauraba correctamente la ventana
- Mejoras de estabilidad y robustez: Corrección de posibles cuelgues en el ciclo de vida de hilos y objetos, fortalecimiento del VFS y estabilización de la suite de pruebas

## 1.6.1 (2026-08-27)

- Renovación completa de UI/UX para macOS: Basado en Apple HIG con paletas clara/oscura optimizadas, contraste de paneles estilo Finder, tooltips nativos y animaciones fluidas
- Motor de iconos vectoriales y widgets modernos: Generador de iconos vectoriales estilo SF Symbols; rediseño de barras de unidades, migas de pan y selectores desplegables
- Mejoras de interacción y diseño: Multirrenombrado rediseñado en 2 columnas con detección de colisiones de nombres en tiempo real; zoom dinámico con `Cmd + rueda` en vista de miniaturas; vistas de estado vacío unificadas

## 1.6.0 (2026-08-27)

- Canalización de doble distribución: Flujos de compilación automatizados diferenciados para la versión independiente (DMG) y la versión de Mac App Store (MAS)
- Cumplimiento de directrices de App Store: Ocultación automática de la opción de actualización externa en compilaciones de MAS para cumplir con las normas de Apple, manteniéndola en versiones DMG
- Parcheador binario `itms-services`: Herramienta de escaneo y parcheo binario para eliminar cadenas de protocolos privados en artefactos Qt/PySide6, garantizando la validación en App Store Connect

## 1.5.6 (2026-08-22)

- Modos de vista independientes por pestaña: Cada pestaña mantiene su propia configuración de vista (vista plana / árbol), sincronizando el menú y restaurando el estado exacto en las sesiones
- Apertura inteligente de archivos y respaldo del sistema: Detector multicapa de tipos de archivos (magic bytes / MIME / extensión) para abrir formatos compatibles en el visor integrado y delegar el resto en apps del sistema

## 1.5.5 (2026-08-21)

- Optimización de la política de actualizaciones: Se desactivó por defecto la comprobación automática al inicio; ahora se puede verificar manualmente desde `Ayuda` -> `Buscar actualizaciones...`, mejorando la velocidad de inicio

## 1.5.4 (2026-08-21)

- Optimización de foco y selección: Se corrigió el borde de foco residual en paneles inactivos al alternar entre ellos; se mejoró el restablecimiento de selección tras mover archivos para evitar operaciones accidentales

## 1.5.3 (2026-08-19)

- Optimización del submenú en cascada de migas de pan: Alineación vertical precisa de los submenús con la fila resaltada, eliminando saltos de diseño y mejorando la navegación en carpetas profundas

## 1.5.2 (2026-08-19)

- Corrección de inicio y notas de versión: Se corrigió un problema por el cual el cuadro de diálogo de notas de versión aparecía en cada inicio de la app; se mejoró el manejo de valores predeterminados en `Config.get` para mostrarlo solo en el primer inicio o actualización

## 1.5.1 (2026-08-19)

- Notas de versión multilingües: Soporte para 7 nuevos idiomas principales (zh_TW, ja, ko, de, fr, ru, es) con detección dinámica y resolución jerárquica de 5 niveles
- Firma de código y empaquetado macOS: Optimización de scripts de empaquetado y reintentos de marca de tiempo en binarios Mach-O para evitar errores de firma

## 1.5.0 (2026-08-17)

- Administrador global de sesiones (Session Manager): persistencia de sesiones a nivel de aplicación que restaura sin problemas todas las pestañas de los paneles izquierdo/derecho, rutas, modos de visualización (Flat/Tree), proporciones de paneles y posiciones de ventanas multimonitor al reiniciar
- Importación y exportación de configuración: exportación e importación en 1 clic en formato ZIP para todas las configuraciones y datos de la aplicación, facilitando la migración entre dispositivos
- Mejoras del editor de imágenes: añadido redimensionamiento de imágenes personalizado con bloqueo de relación de aspecto y resoluciones preestablecidas rápidas

## 1.4.9 (2026-08-17)

- Editor de imágenes avanzado: recorte de imágenes, rotación fina, ajustes de filtros y un módulo de retoque y eliminación de marcas de agua con IA (Inpainting) basado en OpenCV
- Visor de imágenes mejorado: soporte completo para GIF animados, zoom, desplazamiento panorámico, rotación, visualización de metadatos EXIF y modo presentación
- Integración de búsqueda con Spotlight: integración profunda de Spotlight nativo de macOS para búsquedas instantáneas de archivos y mejor navegación del foco en los resultados

## 1.4.8 (2026-08-16)

- Internacionalización integral (i18n): auditoría y traducción completas de la interfaz, el visor F3 y el editor F4, mejorando significativamente la localización de los reproductores multimedia y componentes de vista previa
- Optimizaciones del visor F3: mejora en el manejo de enlaces externos y búsqueda circular en el lector EPUB ligero (SimpleEpubPanel); barra de herramientas de PDF simplificada al eliminar botones de rotación redundantes

## 1.4.7 (2026-08-16)

- Mejoras del reproductor multimedia: mejoras notables en la interfaz, experiencia de usuario y estabilidad de los reproductores de audio y video integrados
- Refactorización del sistema de compilación: renombramiento de la variable de entorno `BUILD_EPUB` a `BUILD_WEBENGINE` para reflejar con precisión el comportamiento de empaquetado
- Corrección de dependencias: garantía de que `ebooklib` se incluya siempre en compilaciones DMG ligeras para el lector EPUB de respaldo

## 1.4.6 (2026-08-16)

- Lector EPUB ligero (SimpleEpubPanel): añadido lector EPUB de respaldo sin dependencias de WebEngine con navegación por capítulos y búsqueda, además del parámetro CLI `--epub-reader` para elegir el motor de lectura
- Menús de migas de pan en cascada (BreadcrumbFolderMenu): rediseño del menú desplegable de ruta a una columna desplazable con submenús en cascada infinitos, solucionando solapamientos y bloqueos de foco del ratón

## 1.4.5 (2026-08-15)

- Visor de código avanzado (F3): resaltado de sintaxis (Pygments), seguimiento de archivos en tiempo real (Tail), búsqueda con expresiones regulares y visualización de números de línea
- Editor de código avanzado (F4): conversión dinámica de codificación/saltos de línea, guardado atómico seguro, indentación inteligente y buscar/reemplazar
- Arrastrar y soltar externo global: arrastrar y soltar archivos sin problemas, incluidos contenidos anidados en archivos comprimidos, directamente al escritorio de macOS o a editores de terceros (ej. VSCode)

## 1.4.4 (2026-08-15)

- Mejoras de legibilidad: aumento del tamaño de fuente en menús, botones, información sobre herramientas y cuadro de diálogo de configuración para una mejor lectura
- Corrección de cursores de cambio de tamaño: restaurados los cursores del ratón en bordes de ventanas, divisores y encabezados de columnas
- Correcciones de la interfaz de macOS: resuelto el fondo de selección negro en menús desplegables y desbordamientos de títulos en cuadros de grupo

## 1.4.3 (2026-08-14)

- Nueva interfaz nativa de macOS (Tema Aqua Blue): introducido como nuevo tema predeterminado, con navegación interactiva de migas de pan, medidor de almacenamiento estilo Mac (desbordamiento de TB corregido) y resaltado de selección redondeado
- Pulido de interfaz: diseño refinado del botón de cierre de pestañas, corrección de solapamiento en la línea de comandos y unificación de barras de herramientas, divisores y bordes de paneles
- i18n y actualizaciones: auditoría completa de la cobertura de traducciones; soporte del protocolo de compartición AList/OpenList en el módulo de actualización automática

## 1.4.2 (2026-08-13)

- Filtro semántico de IA mejorado: soporte para extensiones comunes adicionales, formas en plural e integración completa con i18n
- Experiencia de búsqueda semántica: cursor de espera sustituido por QProgressBar y optimización de la tecla Intro para autocompletar y ejecutar
- Análisis semántico central: mejora en la inferencia de tipos de destino y filtrado de palabras clave para búsquedas más precisas en lenguaje natural

## 1.4.1 (2026-08-13)

- Revisión y refactorización exhaustiva del código (Lotes A-D)
- Mejoras de seguridad: corrección de posibles vulnerabilidades de salto de directorio (Path Traversal)
- Concurrencia y rendimiento: mayor seguridad de hilos en segundo plano y eficiencia de ejecución
- Arquitectura: mayor estabilidad y gestión de recursos en componentes centrales

## 1.4.0 (2026-08-12)

- Correcciones profundas en VFS de red: soporte multidescodificación, controladores de protocolos, montaje de archivos comprimidos anidados y resolución de conflictos de transferencia
- Módulo de actualización mejorado: correcciones de verificación SSL, validación de descargas DMG e integración con la interfaz
- Registro de versiones en UI: visualización del historial completo de versiones durante las actualizaciones automáticas

## 1.3.9 (2026-08-12)

- Añadido lector de libros electrónicos EPUB integrado (vista rápida F3)
- Implementado mecanismo de detección y aviso de actualizaciones automáticas
- Corregido bloqueo del worker VFS durante la resolución de conflictos de archivos

## 1.3.8 (2026-08-08)

- Perfeccionamiento de la vista de árbol (Tree View)
- Refactorización de la integración de red basada en fsspec
- Manejo mejorado de caracteres no válidos en nombres de archivo

## 1.3.7 (2026-08-06)

- Arquitectura VFS de red: renovación de sistemas de archivos de red (FTP/WebDAV/SMB) usando `fsspec`, `VfsTableModel` asíncrono, transmisión por flujo con `StreamCopyWorker`, operaciones remotas y visualización/edición remota F3/F4
- Bandeja del sistema y atajos globales: minimizar en la bandeja, atajo global (`Option+Cmd+H`), alternar icono del Dock de macOS e integración de iconos plantilla nativos
- Configuración de LLM: introducción del singleton `default_llm.xml` y panel de opciones para el filtro semántico de IA
- Mejoras de navegación: soporte de teclas de navegación PageUp / PageDown / Home / End / Fn en paneles de archivos y menús de favoritos
- Internacionalización: traducción de mensajes de error de VFS, panel de vista rápida y menús de la bandeja del sistema

## 1.3.6 (2026-08-04)

- Mejoras en VFS de red: detección automática de codificación FTP (UTF-8/GBK), actualización dinámica, reintentos y reinicio de socket; solución de tiempos de espera y respuestas desincronizadas
- Correcciones de WebDAV y SMB: corrección de ruta raíz, propagación de errores, fiabilidad de conexión y visualización de iconos y títulos de pestañas VFS
- Navegación de miniaturas: navegación fluida en cuadrícula 2D con teclas de flecha en la vista de miniaturas
- i18n y calidad de código: corrección de traducciones de «Cerrar pestaña» en zh_CN/zh_TW y auditoría de optimización de la base de código

## 1.3.5 (2026-08-03)

- Panel de vista rápida: función de vista rápida (`cm_QuickView`, `Cmd+Q`/`Ctrl+Q`) compatible con múltiples formatos, visualización de propiedades de respaldo, alternancia simétrica e i18n completa
- Componentes de vista rápida: integración de `QuickViewContainer` y `QuickViewPropertiesWidget` en el panel de archivos
- Correcciones de interfaz: alineación de encabezados de pestañas y ajuste de espaciado en opciones con tema claro

## 1.3.4 (2026-08-02)

- Interfaz del panel de archivos: selección múltiple con Shift+PageUp / Shift+PageDown
- Operaciones de archivos: corrección de defectos al copiar con F5 y mover con F6 archivos y directorios
- Scripts de compilación: asignación exacta de identidades de certificados, marcas de tiempo en la firma de código y manejo adecuado del estado de notarización de macOS

## 1.3.3 (2026-08-01)

- Motor de transferencia: cálculo preciso de velocidad de transferencia en tiempo real y tiempo estimado restante (ETA) en ProcessTransferWorker
- Permisos y Sandbox: separación de comprobaciones de sandbox de macOS del flujo de detección de acceso total al disco
- Scripts de compilación: actualización de la configuración de compilación para DMG firmados 1.3.3

## 1.3.2 (2026-08-01)

- Proceso secundario de transferencia: corrección de congelamiento/fallo de inicio del subproceso de transferencia en modo independiente Nuitka y App Store
- Habilidades de agentes: añadida verificación de integridad de i18n en la habilidad de auditoría de revisión de código

## 1.3.1 (2026-08-01)

- Sandbox de macOS: corrección de falso positivo de «Acceso total al disco concedido» causado por `os.access`
- Tareas concurrentes: eliminación de interferencias de estado en operaciones concurrentes en segundo plano
- i18n: añadida traducción de la casilla de verificación de operaciones por lotes en el diálogo de eliminación permanente
- Habilidades de agentes: añadida y actualizada la habilidad de auditoría de revisión y optimización de código

## 1.3.0 (2026-08-01)

- Motor de transferencia aislado por proceso: implementación de ProcessTransferWorker y ProcessIOEngine para desacoplar operaciones de E/S del hilo de la interfaz
- Rendimiento y capacidad de respuesta: limitación de IPC a 10 Hz, búfer adaptativo y optimización `F_NOCACHE` de macOS para evitar bloqueos en la interfaz
- Auditoría y robustez del código: refactorización en 4 fases incluyendo bloqueos mutex de concurrencia, mejoras de seguridad y limpieza arquitectónica
- Correcciones de UI: corrección del error de eliminación C++ en Shiboken, modo de diseño horizontal y señales de progreso

## 1.2.0 (2026-07-30)

- Implementación del grupo global de procesos de E/S (IoWorkerPool) para aislar operaciones de archivos bloqueantes y evitar bloqueos en la interfaz
- Versionado de configuración: lectura/escritura de app_version en el nodo raíz XML y registro de migraciones automáticas
- Arrastrar y soltar / Portapapeles: integración nativa con macOS Finder, carpetas con resorte y máquina de estados del portapapeles
- Expansión de rutas: utilidad compartida `expand_path` compatible con `~`, `$VAR`, `%VAR%` y `%COMMANDER_PATH%`
- Lista de favoritos: singleton independiente HotlistConfig y configuración predeterminada de favoritos

## 1.1.0 (2026-07-29)

- Corrección del orden de las entradas en el registro de cambios para garantizar un orden cronológico inverso bajo el encabezado Release Note
- Corrección del script de gestión de versiones para sincronizar el nodo System/LastVersion en default_config.xml
- Atajos de teclado: añadidos Meta+Tab y Meta+Shift+Tab por defecto para navegar entre pestañas
- Pestañas favoritas: migración automática y limpieza de datos antiguos de pestañas favoritas desde la configuración principal
- Visor de archivos: optimización del rendimiento de carga y del uso de memoria para archivos grandes

## 1.0.1 (2026-07-22)

> Corrección del fallo de previsualización de archivos de texto con F3 en entornos sandbox de App Store

## 1.0.0 (2026-07-18)

> Implementación inicial de la adaptación a Python de TotalCommander.
