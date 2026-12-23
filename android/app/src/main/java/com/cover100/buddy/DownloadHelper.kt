package com.cover100.buddy

import android.content.ContentValues
import android.content.Context
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import java.io.File
import java.net.URI
import java.net.URLDecoder
import java.nio.charset.StandardCharsets
import java.util.Base64
import java.util.Locale

data class ParsedDataUrl(
    val mimeType: String,
    val isBase64: Boolean,
    val payload: String
)

object DownloadHelper {
    private val FILENAME_STAR_REGEX = Regex("""filename\*\s*=\s*(?:UTF-8''|utf-8'')([^;\r\n]+)""")
    private val FILENAME_REGEX = Regex("""filename\s*=\s*"?([^";\r\n]+)"?""", RegexOption.IGNORE_CASE)

    fun isBlobUrl(url: String?): Boolean =
        url?.trim()?.lowercase(Locale.ROOT)?.startsWith("blob:") == true

    fun isDataUrl(url: String?): Boolean =
        url?.trim()?.lowercase(Locale.ROOT)?.startsWith("data:") == true

    fun parseDataUrl(url: String): ParsedDataUrl? {
        if (!isDataUrl(url)) return null
        val commaIndex = url.indexOf(',')
        if (commaIndex < 5) return null

        val header = url.substring(5, commaIndex)
        val payload = url.substring(commaIndex + 1)
        val parts = header.split(';').filter { it.isNotBlank() }
        val isBase64 = parts.any { it.equals("base64", ignoreCase = true) }
        val mime = parts.firstOrNull { !it.equals("base64", ignoreCase = true) && !it.contains('=') }
            ?.lowercase(Locale.ROOT)
            ?.ifBlank { "application/octet-stream" }
            ?: "application/octet-stream"

        return ParsedDataUrl(mimeType = mime, isBase64 = isBase64, payload = payload)
    }

    fun decodeDataUrlBytes(parsed: ParsedDataUrl): ByteArray? {
        return try {
            if (parsed.isBase64) {
                Base64.getDecoder().decode(parsed.payload.replace(Regex("\\s+"), ""))
            } else {
                URLDecoder.decode(parsed.payload, StandardCharsets.UTF_8.name())
                    .toByteArray(StandardCharsets.UTF_8)
            }
        } catch (_: Exception) {
            null
        }
    }

    fun decodeBase64Payload(base64OrDataUrl: String): ByteArray? {
        val trimmed = base64OrDataUrl.trim()
        if (trimmed.isEmpty()) return null
        val parsed = parseDataUrl(trimmed)
        if (parsed != null) return decodeDataUrlBytes(parsed)
        return try {
            Base64.getDecoder().decode(trimmed.replace(Regex("\\s+"), ""))
        } catch (_: Exception) {
            null
        }
    }

    fun inferFilenameFromHeaders(
        url: String,
        contentDisposition: String?,
        mimeType: String?
    ): String {
        if (!contentDisposition.isNullOrBlank()) {
            FILENAME_STAR_REGEX.find(contentDisposition)?.groupValues?.getOrNull(1)?.let { encoded ->
                val decoded = try {
                    URLDecoder.decode(encoded.trim(), StandardCharsets.UTF_8.name())
                } catch (_: Exception) {
                    encoded.trim()
                }
                if (decoded.isNotBlank()) return sanitizeFilename(decoded, mimeType)
            }
            FILENAME_REGEX.find(contentDisposition)?.groupValues?.getOrNull(1)?.let { rawName ->
                if (rawName.isNotBlank()) return sanitizeFilename(rawName, mimeType)
            }
        }

        if (!isBlobUrl(url) && !isDataUrl(url)) {
            val pathName = try {
                URI(url).path?.substringAfterLast('/')
            } catch (_: Exception) {
                null
            }
            if (!pathName.isNullOrBlank() && pathName.contains('.')) {
                return sanitizeFilename(pathName, mimeType)
            }
        }

        return sanitizeFilename(null, mimeType)
    }

    fun sanitizeFilename(raw: String?, mimeType: String?): String {
        val base = raw
            ?.substringAfterLast('/')
            ?.substringAfterLast('\\')
            ?.replace(Regex("""[<>:"/\\|?*\u0000-\u001F]"""), "_")
            ?.trim()
            ?.trimStart('.')
            .orEmpty()

        val ext = extensionForMime(mimeType)
        if (base.isEmpty()) {
            return "form-export.$ext"
        }
        return if (base.contains('.')) base else "$base.$ext"
    }

    fun inferMimeType(filename: String, providedMime: String?): String {
        val clean = providedMime?.substringBefore(';')?.trim()?.lowercase(Locale.ROOT).orEmpty()
        if (clean.isNotEmpty() && clean != "application/octet-stream") return clean
        return when (filename.substringAfterLast('.', "").lowercase(Locale.ROOT)) {
            "json" -> "application/json"
            "csv" -> "text/csv"
            "txt" -> "text/plain"
            "bin" -> "application/octet-stream"
            else -> "application/octet-stream"
        }
    }

    private fun extensionForMime(mimeType: String?): String {
        return when (mimeType?.substringBefore(';')?.trim()?.lowercase(Locale.ROOT)) {
            "application/json", "text/json" -> "json"
            "text/csv", "application/csv" -> "csv"
            "text/plain" -> "txt"
            else -> "bin"
        }
    }

    /**
     * Writes bytes to the user's Downloads folder using MediaStore.Downloads on API 29+
     * and Environment.DIRECTORY_DOWNLOADS on API 26–28. Returns the saved filename on success.
     */
    fun saveBytesToDownloads(
        context: Context,
        bytes: ByteArray,
        rawFileName: String?,
        providedMimeType: String?
    ): String? {
        val fileName = sanitizeFilename(rawFileName, providedMimeType)
        val mimeType = inferMimeType(fileName, providedMimeType)

        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val resolver = context.contentResolver
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, fileName)
                put(MediaStore.Downloads.MIME_TYPE, mimeType)
                put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
                put(MediaStore.Downloads.IS_PENDING, 1)
            }
            val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: return null
            try {
                resolver.openOutputStream(uri)?.use { out ->
                    out.write(bytes)
                    out.flush()
                } ?: return null
                values.clear()
                values.put(MediaStore.Downloads.IS_PENDING, 0)
                resolver.update(uri, values, null, null)
                fileName
            } catch (_: Exception) {
                resolver.delete(uri, null, null)
                null
            }
        } else {
            @Suppress("DEPRECATION")
            val dir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
            if (!dir.exists() && !dir.mkdirs()) return null
            var target = File(dir, fileName)
            var counter = 1
            val stem = fileName.substringBeforeLast('.', fileName)
            val ext = fileName.substringAfterLast('.', "")
            while (target.exists() && counter < 1000) {
                val candidate = if (ext.isEmpty()) "$stem ($counter)" else "$stem ($counter).$ext"
                target = File(dir, candidate)
                counter++
            }
            try {
                target.writeBytes(bytes)
                target.name
            } catch (_: Exception) {
                null
            }
        }
    }
}
