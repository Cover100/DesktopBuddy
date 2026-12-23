package com.cover100.buddy

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.charset.StandardCharsets
import java.util.Base64

class DownloadHelperTest {

    @Test
    fun detectsBlobAndDataUrls() {
        assertTrue(DownloadHelper.isBlobUrl("blob:https://appassets.androidplatform.net/1234"))
        assertFalse(DownloadHelper.isBlobUrl("https://appassets.androidplatform.net/assets/index.html"))
        assertTrue(DownloadHelper.isDataUrl("data:application/json;base64,e30="))
        assertFalse(DownloadHelper.isDataUrl("blob:123"))
    }

    @Test
    fun parsesBase64AndPlainDataUrls() {
        val raw = """{"schema":1,"app":"Form"}"""
        val b64 = Base64.getEncoder().encodeToString(raw.toByteArray(StandardCharsets.UTF_8))
        val parsed = DownloadHelper.parseDataUrl("data:application/json;base64,$b64")
        assertNotNull(parsed)
        assertEquals("application/json", parsed!!.mimeType)
        assertTrue(parsed.isBase64)
        assertArrayEquals(raw.toByteArray(StandardCharsets.UTF_8), DownloadHelper.decodeDataUrlBytes(parsed))

        val plain = DownloadHelper.parseDataUrl("data:text/csv,date%2Cweight%0A2026-12-24%2C78")
        assertNotNull(plain)
        assertEquals("text/csv", plain!!.mimeType)
        assertFalse(plain.isBase64)
        assertEquals(
            "date,weight\n2026-12-24,78",
            String(DownloadHelper.decodeDataUrlBytes(plain)!!, StandardCharsets.UTF_8)
        )
    }

    @Test
    fun malformedBase64ReturnsNull() {
        assertNull(DownloadHelper.decodeBase64Payload(""))
        assertNull(DownloadHelper.decodeBase64Payload("!!!not-valid-base64!!!"))
    }

    @Test
    fun sanitizesFilenamesAndBackslashes() {
        assertEquals("form-export.json", DownloadHelper.sanitizeFilename(null, "application/json"))
        assertEquals("form-export.csv", DownloadHelper.sanitizeFilename("", "text/csv"))
        assertEquals(
            "form-backup-20261224.json",
            DownloadHelper.sanitizeFilename("C:\\Users\\Cody\\form-backup-20261224.json", "application/json")
        )
        assertEquals(
            "plan_2026.json",
            DownloadHelper.sanitizeFilename("../plan:2026", "application/json")
        )
    }

    @Test
    fun infersMimeTypeFromExtension() {
        assertEquals("application/json", DownloadHelper.inferMimeType("form-backup.json", "application/octet-stream"))
        assertEquals("text/csv", DownloadHelper.inferMimeType("form-sessions.csv", null))
    }
}
