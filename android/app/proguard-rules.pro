# R8 keep rules for the release APK.

# kotlinx.serialization: keep generated serializers and companion lookups.
-keepattributes *Annotation*, InnerClasses, Signature
-keepclassmembers @kotlinx.serialization.Serializable class ** {
    *** Companion;
    kotlinx.serialization.KSerializer serializer(...);
}
-keepclasseswithmembers class **$$serializer { *; }

# EventBus finds @Subscribe methods by reflection (ESP provisioning connection events).
-keepclassmembers class * {
    @org.greenrobot.eventbus.Subscribe <methods>;
}
-keep enum org.greenrobot.eventbus.ThreadMode { *; }

# ESP provisioning SDK and its protobuf-lite messages (fields read reflectively).
-keep class com.espressif.** { *; }
-keep class espressif.** { *; }
-keep class * extends com.google.protobuf.GeneratedMessageLite { *; }

# Tink (used by the ESP SDK's security layer).
-keep class com.google.crypto.tink.** { *; }
-dontwarn com.google.crypto.tink.**
-dontwarn com.google.errorprone.annotations.**
-dontwarn javax.annotation.**

# osmdroid
-dontwarn org.osmdroid.**

# OkHttp
-dontwarn okhttp3.internal.platform.**
-dontwarn org.conscrypt.**
-dontwarn org.bouncycastle.**
-dontwarn org.openjsse.**

# The ESP SDK's QR-scanner dependencies are excluded in build.gradle.kts; its scanQRCode()
# code still names them, so tell R8 they're knowingly absent.
-dontwarn com.google.mlkit.**
-dontwarn com.google.android.gms.**
-dontwarn com.google.firebase.**
-dontwarn com.budiyev.android.codescanner.**
-dontwarn com.google.zxing.**
-dontwarn androidx.camera.**
