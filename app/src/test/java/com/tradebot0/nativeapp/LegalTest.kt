package com.tradebot0.nativeapp

import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

/** What the repository shows about privacy, terms and licences is what the app shows. */
class LegalTest {
    private fun text(path: String) = File("..", path).readText().replace("\r\n", "\n").trim()

    @Test fun theTextsOfTheRepositoryAreThoseOfTheApp() {
        for ((shown, own) in mapOf("PRIVACY" to "PRIVACY", "TERMS" to "TERMS", "THIRD_PARTY_LICENSES" to "LICENSES"))
            assertEquals("copy app/src/main/assets/legal/$own.md to $shown.md", text("app/src/main/assets/legal/$own.md"), text("$shown.md"))
    }

    @Test fun everyLanguageHasTheSameParts() {
        for (name in listOf("PRIVACY", "TERMS")) {
            fun parts(file: String) = text("app/src/main/assets/legal/$file.md").lines().count { it.startsWith("## ") }
            for (language in listOf("zh-Hant", "zh-Hans")) assertEquals("$name in $language", parts(name), parts("$name.$language"))
        }
    }
}
