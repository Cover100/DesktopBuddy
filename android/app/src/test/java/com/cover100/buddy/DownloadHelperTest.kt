package com.cover100.buddy

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.charset.StandardCharsets

class DownloadHelperTest {

    @Test
    fun detectsBlobAndDataUrls() {
        assertTrue(DownloadHelper.isBlobUrl("blob:http://buddy.local/abc-123"))
        assertFalse(DownloadHelper.isBlobUrl("http://buddy.local/export.json"))
        assertTrue(DownloadHelper.isDataUrl("data:application/json;base64,e30="))
        assertFalse(DownloadHelper.isDataUrl("http://buddy.local/"))
    }

    @Test
    fun parsesAndDecodesBase64AndPlainDataUrls() {
        val parsedBase64 = DownloadHelper.parseDataUrl("data:application/json;base64,eyJvayI6dHJ1ZX0=")
        assertNotNull(parsedBase64)
        assertEquals("application/json", parsedBase64!!.mimeType)
        assertTrue(parsedBase64.isBase64)
        assertArrayEquals(
            """{"ok":true}""".toByteArray(StandardCharsets.UTF_8),
            DownloadHelper.decodeDataUrlBytes(parsedBase64)
        )

        val parsedPlain = DownloadHelper.parseDataUrl("data:text/csv,a%2Cb%0A1%2C2")
        assertNotNull(parsedPlain)
        assertEquals("text/csv", parsedPlain!!.mimeType)
        assertFalse(parsedPlain.isBase64)
        assertEquals("a,b\n1,2", String(DownloadHelper.decodeDataUrlBytes(parsedPlain)!!, StandardCharsets.UTF_8))

        assertNull(DownloadHelper.parseDataUrl("http://buddy.local/test.json"))
    }

    @Test
    fun infersFilenameFromContentDispositionAndMimeType() {
        assertEquals(
            "buddy-cody-2026-12-23.json",
            DownloadHelper.inferFilenameFromHeaders(
                url = "http://buddy.local/api/export",
                contentDisposition = """attachment; filename="buddy-cody-2026-12-23.json"""",
                mimeType = "application/json"
            )
        )
        assertEquals(
            "sessions 2026.csv",
            DownloadHelper.inferFilenameFromHeaders(
                url = "http://buddy.local/api/csv",
                contentDisposition = "attachment; filename*=UTF-8''sessions%202026.csv",
                mimeType = "text/csv"
            )
        )
        assertEquals(
            "buddy-export.csv",
            DownloadHelper.inferFilenameFromHeaders(
                url = "blob:http://buddy.local/uuid",
                contentDisposition = null,
                mimeType = "text/csv"
            )
        )
    }

    @Test
    fun sanitizesUnsafeFilenameCharacters() {
        assertEquals(
            "backup_file.json",
            DownloadHelper.sanitizeFilename("../dir/backup:file.json", "application/json")
        )
        assertEquals(
            "buddy-export.json",
            DownloadHelper.sanitizeFilename("   ", "application/json")
        )
    }
}
