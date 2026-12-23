package com.cover100.buddy

import java.net.URI
import java.util.Locale

object BuddyUrlConfig {
    const val DEFAULT_URL = "http://buddy.local"
    const val FALLBACK_IP_URL = "http://192.168.50.126"
    const val PREFS_NAME = "buddy_prefs"
    const val KEY_SERVER_URL = "server_url"

    /**
     * Normalizes user-entered hostnames, IP addresses, or full URLs into a clean http/https URL.
     * Returns null if the input is blank, uses a disallowed scheme, or lacks a valid host.
     */
    fun normalizeUrl(raw: String?): String? {
        val trimmed = raw?.trim().orEmpty()
        if (trimmed.isEmpty() || trimmed.any { it.isWhitespace() }) return null

        val candidate = if (trimmed.contains("://")) {
            trimmed
        } else if (trimmed.contains(":") && !looksLikeHostPort(trimmed)) {
            // Reject non-http schemes like javascript:, file:, data:, intent:
            return null
        } else {
            "http://$trimmed"
        }

        val uri = try {
            URI(candidate)
        } catch (_: Exception) {
            return null
        }

        val scheme = uri.scheme?.lowercase(Locale.ROOT) ?: return null
        if (scheme != "http" && scheme != "https") return null

        val host = uri.host?.takeIf { it.isNotBlank() } ?: return null
        if (host.startsWith(".") || host.endsWith(".")) return null

        val port = uri.port
        if (port < -1 || port > 65535) return null

        val portSuffix = if (port == -1 || (scheme == "http" && port == 80) || (scheme == "https" && port == 443)) {
            ""
        } else {
            ":$port"
        }

        val path = uri.rawPath.orEmpty().let { if (it == "/") "" else it }
        val query = uri.rawQuery?.let { "?$it" }.orEmpty()
        return "$scheme://$host$portSuffix$path$query"
    }

    private fun looksLikeHostPort(value: String): Boolean {
        val idx = value.lastIndexOf(':')
        if (idx <= 0 || idx == value.length - 1) return false
        val afterColon = value.substring(idx + 1)
        val portPart = afterColon.substringBefore('/')
        return portPart.isNotEmpty() && portPart.all { it.isDigit() }
    }

    fun isMdnsUrl(url: String?): Boolean {
        val normalized = normalizeUrl(url) ?: return false
        val host = try {
            URI(normalized).host?.lowercase(Locale.ROOT)
        } catch (_: Exception) {
            null
        } ?: return false
        return host.endsWith(".local")
    }

    fun buildUrlFromHostPort(host: String, port: Int): String {
        val cleanHost = host.trim().trimEnd('.')
        return if (port <= 0 || port == 80) {
            "http://$cleanHost"
        } else {
            "http://$cleanHost:$port"
        }
    }

    fun chooseFallbackUrl(currentUrl: String, discoveredUrl: String?): String {
        val normalizedCurrent = normalizeUrl(currentUrl) ?: DEFAULT_URL
        val normalizedDiscovered = normalizeUrl(discoveredUrl)
        if (normalizedDiscovered != null && !normalizedDiscovered.equals(normalizedCurrent, ignoreCase = true)) {
            return normalizedDiscovered
        }
        return FALLBACK_IP_URL
    }
}
