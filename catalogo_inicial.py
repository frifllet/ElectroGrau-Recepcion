"""Referencias iniciales para configurar el catálogo durante la puesta en marcha."""

# Los servicios marcados en estudio se crean inactivos. Todos los importes empiezan sin determinar.
INICIAL = (
    ("DIA", "Diagnosis avanzada del automóvil", "vehículo", (
        ("Lectura de averías y datos en vivo", "DTC, escáner, autodiagnosis"),
        ("Diagnosis avanzada de avería intermitente", "fallo esporádico, pruebas dinámicas"),
        ("Comprobación posterior a la reparación", "verificación, prueba final"),
    )),
    ("CAN", "Electricidad y redes CAN BUS", "vehículo", (
        ("Diagnosis de comunicación CAN y LIN", "red multiplexada, topología"),
        ("Comprobación de alimentación y masas", "voltaje, continuidad, caída de tensión"),
        ("Localización de consumo parásito", "batería, descarga, reposo"),
    )),
    ("ECU", "Centralitas de motor ECU", "módulo", (
        ("Diagnosis de centralita de motor", "ECM, PCM, UCE"),
        ("Reparación electrónica de ECU", "reparación, unidad de motor"),
        ("Clonación de ECU para sustitución", "copia, centralita donante", "En estudio"),
    )),
    ("TCU", "Centralitas de cambio TCU", "módulo", (
        ("Comprobación de centralita de transmisión", "TCM, caja automática"),
        ("Reparación electrónica de TCU", "transmisión, mecatrónica", "En estudio"),
        ("Adaptación de TCU de sustitución", "aprendizaje, cambio automático", "En estudio"),
    )),
    ("SRS", "Airbag y SRS", "módulo", (
        ("Diagnosis de avería del sistema SRS", "airbag, pretensor, testigo"),
        ("Comprobación de comunicación del módulo SRS", "alimentación, diagnóstico"),
        ("Configuración de módulo SRS de sustitución", "codificación, airbag", "En estudio"),
    )),
    ("ABS", "ABS y ESP", "módulo", (
        ("Diagnosis de ABS y control de estabilidad", "ESP, DSC, frenos"),
        ("Comprobación electrónica de módulo ABS", "sensor, comunicación, centralita"),
        ("Codificación de módulo ABS de sustitución", "adaptación, calibración", "En estudio"),
    )),
    ("BCM", "Módulos BCM y BSI", "módulo", (
        ("Diagnosis de módulo de carrocería", "BCM, BSI, confort"),
        ("Reparación electrónica de BCM o BSI", "carrocería, relés"),
        ("Adaptación de módulo de carrocería", "configuración, sustitución", "En estudio"),
    )),
    ("BMW", "Módulos BMW CAS, FEM, BDC y FRM", "módulo", (
        ("Diagnosis de módulos BMW CAS, FEM y BDC", "arranque, carrocería, acceso"),
        ("Comprobación y reparación de módulo FRM", "luces, elevalunas, footwell"),
        ("Adaptación de módulo BMW de sustitución", "CAS, FEM, BDC, codificación", "En estudio"),
    )),
    ("INS", "Cuadros de instrumentos", "módulo", (
        ("Diagnosis de cuadro de instrumentos", "instrumentación, velocímetro"),
        ("Reparación electrónica de cuadro", "pantalla, iluminación, indicador"),
        ("Configuración de cuadro de sustitución", "cuadro, adaptación", "En estudio"),
    )),
    ("LLV", "Llaves e inmovilizador", "vehículo", (
        ("Diagnosis de llave e inmovilizador", "transpondedor, arranque, IMMO"),
        ("Comprobación de mando y receptor", "telecomando, cierre centralizado"),
        ("Adaptación autorizada de llave de sustitución", "llave, sincronización", "En estudio"),
    )),
    ("PRG", "Programación y codificación", "módulo", (
        ("Codificación de unidad de sustitución", "configuración, equipamiento"),
        ("Actualización de software de centralita", "firmware, programación", "En estudio"),
        ("Inicialización y aprendizaje de módulo", "adaptación, valores aprendidos", "En estudio"),
    )),
    ("PCB", "Reparación electrónica de placas", "módulo", (
        ("Inspección y medición de placa", "PCB, componentes, comprobación"),
        ("Reparación de pistas y soldaduras", "microsoldadura, conexión"),
        ("Sustitución de componentes electrónicos", "componentes, placa, circuito"),
    )),
    ("BNK", "Pruebas y diagnosis en banco", "módulo", (
        ("Comprobación de comunicación en banco", "bench, CAN, respuesta"),
        ("Medición de consumo en banco", "alimentación, corriente"),
        ("Prueba funcional antes y después", "verificación, banco, informe"),
    )),
    ("MEM", "Lecturas y copias de seguridad de memorias", "módulo", (
        ("Lectura de memoria EEPROM", "volcado, fichero, lectura"),
        ("Copia de seguridad de memoria FLASH", "backup, firmware, respaldo"),
        ("Verificación de lectura y copia", "integridad, comparación, checksum"),
    )),
    ("MO", "Mano de obra especializada", "hora", (
        ("Hora de diagnosis especializada", "mano de obra, tiempo técnico"),
        ("Hora de reparación electrónica", "microsoldadura, laboratorio"),
        ("Hora de desmontaje y montaje", "instalación, intervención"),
    )),
    ("EXT", "Servicios externos", "unidad", (
        ("Diagnosis especializada externa", "colaborador, subcontratación", "En estudio"),
        ("Reparación electrónica externa", "proveedor, reparación", "En estudio"),
        ("Transporte de módulo a colaborador", "envío, logística", "En estudio"),
    )),
    ("OTR", "Otros servicios", "unidad", (
        ("Elaboración de informe técnico", "informe, diagnosis, resultados"),
        ("Comprobación técnica previa a presupuesto", "evaluación, inspección"),
        ("Servicio técnico especial bajo consulta", "consulta, a medida", "En estudio"),
    )),
)
