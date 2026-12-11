package org.davemercer.sensecapweather.models

/**
 * The four-level scale that colours the UV Index and Air Quality badges — a port of
 * ios/SenseCAP_Weather/Models/Severity.swift. GOOD is green, WARNING yellow, SERIOUS orange,
 * CRITICAL red (see ui/SeverityBadge.kt).
 */
enum class Severity { GOOD, WARNING, SERIOUS, CRITICAL }
