package com.cover100.buddy

import java.io.File
import java.io.FileOutputStream
import java.nio.charset.StandardCharsets
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/**
 * Atomic on-device JSON persistence for the standalone Form app.
 * Writes to a temporary file with fsync before atomically replacing the primary file,
 * keeping a .bak copy for crash/corruption recovery.
 */
class FormStore(private val baseDir: File) {
    private val lock = Any()
    private val primaryFile = File(baseDir, STATE_FILE_NAME)
    private val backupFile = File(baseDir, "$STATE_FILE_NAME.bak")
    private val tempFile = File(baseDir, "$STATE_FILE_NAME.tmp")

    fun readState(): String = synchronized(lock) {
        readValidJson(primaryFile)
            ?: readValidJson(backupFile)?.also { recovered ->
                writeStateLocked(recovered)
            }
            ?: ""
    }

    fun writeState(json: String): Boolean = synchronized(lock) {
        val trimmed = json.trim()
        if (!looksLikeJsonObject(trimmed)) return false
        writeStateLocked(trimmed)
    }

    private fun writeStateLocked(json: String): Boolean {
        return try {
            if (!baseDir.exists() && !baseDir.mkdirs()) return false
            val bytes = json.toByteArray(StandardCharsets.UTF_8)

            FileOutputStream(tempFile).use { fos ->
                fos.write(bytes)
                fos.flush()
                fos.fd.sync()
            }

            if (primaryFile.isFile && primaryFile.length() > 1) {
                try {
                    Files.copy(
                        primaryFile.toPath(),
                        backupFile.toPath(),
                        StandardCopyOption.REPLACE_EXISTING
                    )
                } catch (_: Exception) {
                    // Best-effort backup; do not block primary atomic replace
                }
            }

            moveAtomic(tempFile, primaryFile)
            true
        } catch (_: Exception) {
            tempFile.delete()
            false
        }
    }

    private fun readValidJson(file: File): String? {
        if (!file.isFile || file.length() <= 1L) return null
        return try {
            val content = file.readText(StandardCharsets.UTF_8).trim()
            if (looksLikeJsonObject(content)) content else null
        } catch (_: Exception) {
            null
        }
    }

    private fun moveAtomic(src: File, dst: File) {
        try {
            Files.move(
                src.toPath(),
                dst.toPath(),
                StandardCopyOption.REPLACE_EXISTING,
                StandardCopyOption.ATOMIC_MOVE
            )
        } catch (_: Exception) {
            Files.move(
                src.toPath(),
                dst.toPath(),
                StandardCopyOption.REPLACE_EXISTING
            )
        }
    }

    private fun looksLikeJsonObject(s: String): Boolean =
        s.length >= 2 && s.startsWith("{") && s.endsWith("}")

    companion object {
        const val STATE_FILE_NAME = "form_state.json"
    }
}
