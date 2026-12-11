package org.davemercer.sensecapweather.ui

/**
 * One piece of third-party software or data the Android app uses, for the About → Licences page.
 * Kept in step with android/README.md's "Third-party software" table.
 * @property name the component.
 * @property copyright its copyright line.
 * @property license the licence's name.
 * @property licenseAsset the licence text under assets/licenses/, or null for data/service terms.
 * @property url the project's home page.
 */
data class ThirdPartyComponent(val name: String, val copyright: String, val license: String, val licenseAsset: String?, val url: String)

/** Everything the Android app bundles or draws from, in display order. */
val THIRD_PARTY: List<ThirdPartyComponent> = listOf(
    ThirdPartyComponent("Android Jetpack (AndroidX: Activity, Core, Lifecycle, Glance, WorkManager)", "Copyright The Android Open Source Project", "Apache License 2.0", "apache-2.0.txt", "https://developer.android.com/jetpack/androidx"),
    ThirdPartyComponent("Jetpack Compose and Material 3", "Copyright The Android Open Source Project", "Apache License 2.0", "apache-2.0.txt", "https://developer.android.com/compose"),
    ThirdPartyComponent("Material Symbols / Material Icons", "Copyright Google LLC", "Apache License 2.0", "apache-2.0.txt", "https://fonts.google.com/icons"),
    ThirdPartyComponent("Kotlin standard library, kotlinx.coroutines, kotlinx.serialization", "Copyright JetBrains s.r.o. and Kotlin Programming Language contributors", "Apache License 2.0", "apache-2.0.txt", "https://kotlinlang.org"),
    ThirdPartyComponent("OkHttp and Okio", "Copyright Square, Inc.", "Apache License 2.0", "apache-2.0.txt", "https://square.github.io/okhttp/"),
    ThirdPartyComponent("osmdroid", "Copyright osmdroid contributors", "Apache License 2.0", "apache-2.0.txt", "https://github.com/osmdroid/osmdroid"),
    ThirdPartyComponent("ESP Provisioning (esp-idf-provisioning-android)", "Copyright Espressif Systems (Shanghai) Co. Ltd.", "Apache License 2.0", "apache-2.0.txt", "https://github.com/espressif/esp-idf-provisioning-android"),
    ThirdPartyComponent("Protocol Buffers (protobuf-javalite)", "Copyright Google Inc.", "BSD 3-Clause License", "protobuf-bsd-3-clause.txt", "https://github.com/protocolbuffers/protobuf"),
    ThirdPartyComponent("Tink (tink-android)", "Copyright Google LLC", "Apache License 2.0", "apache-2.0.txt", "https://github.com/tink-crypto/tink-java"),
    ThirdPartyComponent("Gson", "Copyright Google LLC", "Apache License 2.0", "apache-2.0.txt", "https://github.com/google/gson"),
    ThirdPartyComponent("Annotation libraries (JSR 305, Error Prone annotations, JSpecify, Guava ListenableFuture)", "Copyright their respective authors", "Apache License 2.0", "apache-2.0.txt", "https://github.com/google/guava"),
    ThirdPartyComponent("EventBus", "Copyright Markus Junginger, greenrobot", "Apache License 2.0", "apache-2.0.txt", "https://github.com/greenrobot/EventBus"),
    ThirdPartyComponent("Map data: OpenStreetMap", "© OpenStreetMap contributors", "Open Data Commons Open Database License (ODbL)", null, "https://www.openstreetmap.org/copyright"),
    ThirdPartyComponent("Radar imagery: RainViewer", "© RainViewer", "RainViewer API terms (attribution required)", null, "https://www.rainviewer.com/api.html"),
    ThirdPartyComponent("Forecasts and air quality: Open-Meteo", "© Open-Meteo.com", "CC BY 4.0 (data)", null, "https://open-meteo.com/"),
    ThirdPartyComponent("Forecasts and alerts: U.S. National Weather Service", "Public domain (U.S. Government work)", "Public domain", null, "https://www.weather.gov/documentation/services-web-api"),
)
