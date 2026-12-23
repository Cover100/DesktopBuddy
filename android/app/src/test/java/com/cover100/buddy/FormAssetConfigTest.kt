package com.cover100.buddy

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FormAssetConfigTest {

    @Test
    fun indexUrlUsesHttpsAppAssetsOrigin() {
        assertEquals("https://appassets.androidplatform.net/assets/index.html", FormAssetConfig.INDEX_URL)
        assertTrue(FormAssetConfig.isAppAssetUrl(FormAssetConfig.INDEX_URL))
    }

    @Test
    fun rejectsExternalAndDangerousUrls() {
        assertFalse(FormAssetConfig.isAppAssetUrl("http://appassets.androidplatform.net/assets/index.html"))
        assertFalse(FormAssetConfig.isAppAssetUrl("http://buddy.local/"))
        assertFalse(FormAssetConfig.isAppAssetUrl("https://example.com/"))
        assertFalse(FormAssetConfig.isAppAssetUrl("javascript:alert(1)"))
        assertFalse(FormAssetConfig.isAppAssetUrl("file:///etc/passwd"))
        assertFalse(FormAssetConfig.isAppAssetUrl(""))
        assertFalse(FormAssetConfig.isAppAssetUrl(null))
    }
}
