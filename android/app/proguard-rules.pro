# Chaquopy Python runtime & Android bridge
-keep class com.chaquo.python.** { *; }
-keep class com.chaquo.python.android.** { *; }
-keep public class com.chaquo.python.PyException { *; }

# Keep JNI native declarations
-keepclasseswithmembernames class * {
    native <methods>;
}

# Google Tink & Keystore
-keep class com.google.crypto.tink.** { *; }
-dontwarn com.google.errorprone.annotations.**
-dontwarn javax.annotation.**

# TradeBot0 bridge classes
-keep class com.tradebot0.android.bridge.** { *; }
-keep class com.tradebot0.android.security.** { *; }
