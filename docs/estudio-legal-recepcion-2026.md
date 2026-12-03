# ElectroGrau · Estudio preliminar legal para recepción en tablet
Fecha: 03/12/2026 · borrador de trabajo · no es dictamen ni aprobación de conformidad

## 1. Referencias verificadas

- RD 1457/1986, art. 14: derecho a presupuesto escrito, condiciones de validez, aceptación y resguardo de depósito de vehículos: https://www.boe.es/buscar/act.php?id=BOE-A-1986-18896
- Código de buenas prácticas para automoción de la Región de Murcia, consensuado con gremios regionales y Consumo: https://consumo.carm.es/wp-content/uploads/2023/01/CODIGO-BUENAS-PRACTICAS-AUTOMOCION.pdf
- AEPD, derecho de información y tratamiento por capas: https://www.aepd.es/derechos-y-deberes/conoce-tus-derechos/derecho-de-informacion
- AEPD, diferencia entre informar y consentimiento: https://www.aepd.es/preguntas-frecuentes/2-tus-obligaciones-como-responsable-del-tratamiento/6-el-deber-de-informacion
- AEPD, Facilita RGPD (asistente, no garantía automática): https://www.aepd.es/guias-y-herramientas/herramientas
- Reglamento eIDAS, artículos 25 y 26: https://eur-lex.europa.eu/eli/reg/2014/910/2024-10-18
- Ley 6/2020 servicios electrónicos de confianza: https://www.boe.es/buscar/act.php?id=BOE-A-2020-14046
- RD 866/2010, reformas de vehículos: https://www.boe.es/eli/es/rd/2010/07/02/866/con
- Flujo existente de software de talleres: https://tallergp.com/ y https://visitrek.es/funciones/presupuestos-con-firma/

## 2. Tres documentos/decisiones que no deben confundirse

1. **Entrada / depósito y solicitud del cliente.** Deja constancia de qué se entrega, su estado, quién lo entrega y para qué. El resguardo definitivo debe incluir información legal obligatoria: identidad y NIF del taller, domicilio, datos cliente y vehículo, kilometraje, objeto del depósito, previsión de entrega, fecha y firma del taller, entre otros. Comprobar tratamiento de piezas entregadas sin vehículo completo con asesoría y normas autonómicas.
2. **Presupuesto.** El usuario tiene derecho a presupuesto escrito; no se presume la aceptación de precio aún desconocido. Para precio cerrado desde recepción, mostrar servicio, desglose, importe total e impuestos, vigencia y aceptación expresa. La demo únicamente registra importe total: **falta desglose y documentación completa**.
3. **Autorización de trabajos.** Aceptación del presupuesto o, cuando legalmente proceda, renuncia fehaciente al presupuesto con alcance preciso. Las nuevas averías con coste adicional requieren nueva conformidad expresa. Nunca usar un único checkbox «acepto todo» para sustituir estos documentos.

## 3. Protección de datos

- Presentar 1.ª capa comprensible al recoger datos, con 2.ª capa completa accesible; registrar versión y entrega de información. **No existe exigencia general de desplazarse al final de un texto para habilitar la aceptación**.
- Separar la información RGPD de consentimientos opcionales (p. ej., marketing); la gestión del servicio suele descansar en medidas precontractuales/contrato, sujeto a verificación.
- Antes de operar: completar identidad y contactos del responsable, finalidades y bases, destinatarios y proveedores (gestoría, almacenamiento, firma, mensajería), plazos, derechos, transferencias, medidas de seguridad, registro de actividades y contratos de encargado cuando proceda.
- El cumplimiento no se obtiene simplemente añadiendo una casilla. Valorar con gestoría/asesoría Facilita RGPD o Facilita EMPRENDE; las herramientas son orientativas.
- Minimizar datos de firma. La demo guarda únicamente imagen del dibujo, no presión, velocidad ni aceleración de trazos. No incorporar biometría dinámica sin análisis jurídico/técnico específico.

## 4. Firma electrónica

eIDAS reconoce admisibilidad de firmas electrónicas, pero una simple imagen de firma capturada con canvas no equivale automáticamente a una firma electrónica cualificada ni acredita por sí sola la identidad. El prototipo calcula una huella SHA-256 del documento y la firma de prueba, sin tercero de confianza, autenticación robusta, sellado de tiempo cualificado ni prueba de integridad fuera del propio equipo. No debe emplearse como solución legal definitiva.

**Antes de abrir:** seleccionar el nivel de firma adecuado al riesgo y al documento; revisar si conviene integrador de firma con evidencia verificable; confirmar representación del firmante, identificación y conservación/entrega de copia.

## 5. Casos prácticos

**Diagnosis con precio por determinar:** recepción + depósito, presupuesto pendiente; autorización delimitada para diagnóstico solo si se acuerda, presupuesto posterior y aceptación independiente antes de reparar. No usar la firma inicial para autorizar cualquier coste.

**Clonación con precio cerrado:** recepción + descripción del trabajo + presupuesto desglosado y condiciones + aceptación específica del precio, siempre que sea posible fijarlo desde el principio. En el prototipo solo consta importe total, no es un presupuesto legal completo.

**Stage 1 / modificaciones de potencia:** acuerdo económico y alcance técnico separado; estudiar previamente homologación, ITV, emisiones, seguros y legalidad de la intervención. El RD 866/2010 regula reformas del vehículo. No reducirlo a una casilla de exención de responsabilidad.

## 6. Pendientes concretos de implementación

1. Identidad fiscal, dirección y firma del taller, fecha prevista, kilometraje y estado exterior/elemento recibido, accesorios y documentación de resguardo.
2. Presupuesto con líneas, IVA, mano de obra, piezas, vigencia, fecha y firma; nueva aceptación posterior y suplementos.
3. Entrega de copia verificable al cliente, archivo y versión original sin modificación, conservación documental y política de retención.
4. Autenticación, roles y separación efectiva entre «vista de firma cliente» y «vista privada»; HTTPS iPad, CSRF, cifrado/copia de seguridad, control de adjuntos.
5. Facturación y cobro separados del cierre técnico; consentimiento especial para actuaciones reguladas (reprogramación, modificaciones).
6. Revisión expresa con asesoría de normativa aplicable al taller de Archena y a recepción de módulos sueltos para talleres B2B.

**Estado:** V0.12 sirve para observar el flujo con datos ficticios. El resguardo imprime aviso «PROTOTIPO — NO VÁLIDO COMO RESGUARDO OFICIAL». No utilizar para operaciones reales.
