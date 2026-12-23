package com.cover100.buddy

import java.net.URI
import java.util.Locale

object FormAssetConfig {
    const val APP_HOST = "appassets.androidplatform.net"
    const val ASSETS_PREFIX = "/assets/"
    const val INDEX_URL = "https://$APP_HOST${ASSETS_PREFIX}index.html"

    fun isAppAssetUrl(rawUrl: String?): Boolean {
        val trimmed = rawUrl?.trim().orEmpty()
        if (trimmed.isEmpty()) return false
        return try {
            val uri = URI(trimmed)
            uri.scheme?.lowercase(Locale.ROOT) == "https" &&
                uri.host?.lowercase(Locale.ROOT) == APP_HOST
        } catch (_: Exception) {
            false
        }
    }
}
